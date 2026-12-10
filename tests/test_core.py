import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from clipcast.config import AISettings, ClipSettings, load_config
from clipcast.highlights import build_windows, find_highlights, heuristic_score, pick_non_overlapping
from clipcast.llm import extract_json
from clipcast.models import Highlight, Segment, Word
from clipcast.posters import REGISTRY, PosterError, get_poster
from clipcast.posters.tiktok import plan_chunks
from clipcast.queue import PostQueue
from clipcast.social import LIMITS, fallback_caption, fit, write_captions
from clipcast.subtitles import build_ass, words_in_range

NO_AI = AISettings(api_key=None, base_url="https://example.invalid/v1")


def make_segments(n=20, seg_len=5.0):
    segs = []
    for i in range(n):
        start = i * seg_len
        text = "wow this is insane let's go!" if i in (8, 9) else "and then we talked about the plan"
        words = text.split()
        step = seg_len / len(words)
        segs.append(Segment(text, start, start + seg_len,
                            [Word(w, start + j * step, start + (j + 1) * step) for j, w in enumerate(words)]))
    return segs


def test_windows_respect_bounds():
    wins = build_windows(make_segments(), 15, 30)
    assert wins
    assert all(15 <= w.duration <= 30 for w in wins)


def test_heuristic_prefers_hype():
    calm = Highlight(0, 30, 0, "and then we talked about the plan " * 10)
    hype = Highlight(0, 30, 0, "wow this is insane let's go! no way bro " * 10)
    assert heuristic_score(hype) > heuristic_score(calm)


def test_pick_non_overlapping():
    c = [Highlight(0, 20, 0.9, "a"), Highlight(10, 30, 0.8, "b"), Highlight(30, 50, 0.7, "c")]
    out = pick_non_overlapping(c, 3)
    assert [h.text for h in out] == ["a", "c"]


def test_find_highlights_without_ai_finds_hype_moment():
    out = find_highlights(make_segments(), ClipSettings(count=1, min_seconds=10, max_seconds=20), NO_AI)
    assert len(out) == 1
    assert out[0].start <= 45 and out[0].end >= 40  # overlaps the hype segments (40-50s)


def test_extract_json_handles_fences():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! here: {"clips": []} hope it helps') == {"clips": []}


def test_ass_has_events_and_highlight():
    segs = make_segments(4)
    words = words_in_range(segs, 5, 15)
    assert words and words[0].start >= -0.05
    ass = build_ass(words, 1080, 1920)
    assert "PlayResX: 1080" in ass
    assert ass.count("Dialogue:") == len(words)
    assert r"\c&H00E5FF&" in ass


def test_captions_fit_limits():
    h = Highlight(0, 30, 1, "This is a very long sentence. " * 50, title="A" * 300)
    for p in LIMITS:
        assert len(fallback_caption(h, p, ["clips", "podcast"])) <= LIMITS[p]
    caps = write_captions(h, ["youtube", "x", "unknown"], NO_AI, ["clips"])
    assert set(caps) == {"youtube", "x"}
    assert "#shorts" in caps["youtube"]
    assert fit("hello world", 5).endswith("…")


def test_queue_spacing_and_retry(tmp_path):
    q = PostQueue(tmp_path / "q.db")
    q.add(Path("a.mp4"), "tiktok", "cap a", interval_minutes=60)
    q.add(Path("b.mp4"), "tiktok", "cap b", interval_minutes=60)
    q.add(Path("a.mp4"), "youtube", "cap a", interval_minutes=60)
    due = q.due()
    assert {j.platform for j in due} == {"tiktok", "youtube"}
    assert len(q.due(time.time() + 3 * 3600)) == 2  # still one per platform per run
    job = due[0]
    q.mark_failed(job, "boom", retry_minutes=0)
    q.mark_posted(due[1], "http://x")
    s = q.summary()
    assert sum(sum(v.values()) for v in s.values()) == 3


def test_registry_and_missing_env(monkeypatch):
    assert set(REGISTRY) == {"youtube", "tiktok", "x", "instagram"}  # x is registered but blocked
    for k in ("TIKTOK_ACCESS_TOKEN", "IG_USER_ID", "IG_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(PosterError):
        get_poster("tiktok").check()
    with pytest.raises(PosterError):
        get_poster("myspace")


def test_tiktok_chunk_plan():
    assert plan_chunks(5_000_000) == (5_000_000, 1)
    size, total = plan_chunks(105 * 1024 * 1024)
    assert size == 10 * 1024 * 1024 and total == 10


def test_config_env_override(tmp_path, monkeypatch):
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(f"workdir: {tmp_path / 'data'}\nclip:\n  count: 7\npost:\n  platforms: [x]\n")
    monkeypatch.setenv("CLIPCAST_PLATFORMS", "youtube,tiktok")
    cfg = load_config(cfg_file)
    assert cfg.clip.count == 7
    assert cfg.post.platforms == ["youtube", "tiktok"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
@pytest.mark.parametrize("layout", ["blur", "crop"])
def test_render_real_clip(tmp_path, layout):
    from clipcast.render import render_clip

    src = tmp_path / "src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=12",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
         "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
        check=True,
    )
    segs = make_segments(3, 4.0)
    h = Highlight(2, 10, 1, "test", title="Test clip")
    out = render_clip(src, h, segs, tmp_path / "out", ClipSettings(width=540, height=960, layout=layout))
    assert out.exists()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
         "-of", "json", str(out)], capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (540, 960)
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    assert abs(float(info["format"]["duration"]) - 8) < 0.5


def test_llm_pick_survives_odd_scores_and_trims_on_sentence_end(monkeypatch):
    from clipcast import highlights

    segs = [Segment(f"sentence {i}.", i * 10.0, i * 10.0 + 9.5) for i in range(10)]
    reply = {"clips": [
        {"start": 0, "end": 95, "score": "8/10", "title": "too long"},
        {"start": "x", "end": 20},
    ]}
    monkeypatch.setattr(highlights, "chat_json", lambda *a, **k: reply)
    clip = ClipSettings(count=2, min_seconds=15, max_seconds=59)
    picks = highlights._llm_pick(segs, clip, AISettings(api_key="k"))
    assert len(picks) == 1
    p = picks[0]
    assert p.score == 8.0
    assert p.end == 49.5  # last sentence end within 59s, not a cut at 59.0
    assert p.end - p.start <= clip.max_seconds


def test_downloaded_path_uses_real_file(tmp_path):
    from clipcast.sources.youtube import downloaded_path

    webm = tmp_path / "abc.webm"
    webm.write_bytes(b"x")
    info = {"requested_downloads": [{"filepath": str(webm)}]}
    assert downloaded_path(info, webm) == webm
    assert downloaded_path({}, webm) == webm  # no .mp4 on disk, keep the real file
    mp4 = tmp_path / "abc.mp4"
    mp4.write_bytes(b"x")
    assert downloaded_path({}, webm) == mp4


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_render_hook_sound_on_silent_video(tmp_path):
    from clipcast.render import has_audio, render_clip

    src = tmp_path / "silent.mp4"
    sfx = tmp_path / "whoosh.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=640x360:rate=30:duration=6", "-c:v", "libx264", str(src)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=880:duration=1", str(sfx)], check=True)
    assert not has_audio(src)
    h = Highlight(1, 5, 1, "test")
    settings = ClipSettings(width=270, height=480, layout="crop", hook_title=False, hook_sfx=str(sfx))
    out = render_clip(src, h, [], tmp_path / "out", settings)
    assert out.exists() and has_audio(out)


def test_config_reads_utf8_with_bom(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_bytes("﻿CLIPCAST_TEST_TAG=café\n".encode())
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_bytes("﻿post:\n  hashtags: [café, naïve]\n".encode())
    monkeypatch.delenv("CLIPCAST_TEST_TAG", raising=False)
    cfg = load_config(cfg_file)
    assert cfg.post.hashtags == ["café", "naïve"]
    import os
    assert os.environ["CLIPCAST_TEST_TAG"] == "café"
    monkeypatch.delenv("CLIPCAST_TEST_TAG")
