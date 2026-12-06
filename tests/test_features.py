import argparse
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from clipcast import cli, pipeline
from clipcast.config import AISettings, ClipSettings, Config
from clipcast.highlights import find_highlights, heuristic_score, transcript_chunks
from clipcast.models import Highlight
from clipcast.posters import PosterError, active_platforms, get_poster
from clipcast.queue import PostQueue
from clipcast.subtitles import build_ass
from tests.test_core import make_segments

NO_AI = AISettings(api_key=None, base_url="https://example.invalid/v1")


def test_x_is_blocked_but_code_kept(monkeypatch):
    for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"):
        monkeypatch.setenv(k, "set")
    with pytest.raises(PosterError, match="paid API"):
        get_poster("x").check()
    assert active_platforms(["youtube", "x", "tiktok"]) == (["youtube", "tiktok"], ["x"])


def test_parse_interval():
    assert cli.parse_interval("15") == 15
    assert cli.parse_interval("15m") == 15
    assert cli.parse_interval("2h") == 120
    assert cli.parse_interval("1h30m") == 90
    assert cli.parse_interval("0") == 1
    with pytest.raises(argparse.ArgumentTypeError):
        cli.parse_interval("soon")


def test_angle_changes_scoring():
    funny = Highlight(0, 30, 0, "haha bro that joke was so funny lol I was dead laughing")
    lesson = Highlight(0, 30, 0, "here's how it works, the key lesson most people miss is this tip")
    assert heuristic_score(funny, "funny") > heuristic_score(lesson, "funny")
    assert heuristic_score(lesson, "insight") > heuristic_score(funny, "insight")


def test_heuristic_picks_get_titles():
    out = find_highlights(make_segments(), ClipSettings(count=2, min_seconds=10, max_seconds=20), NO_AI)
    assert out and all(h.title for h in out)


def test_long_transcripts_are_chunked():
    chunks = transcript_chunks(make_segments(400), max_chars=2000)
    assert len(chunks) > 5 and all(len(c) <= 2100 for c in chunks)


def test_hook_title_in_ass():
    ass = build_ass([], 1080, 1920, title="He said what?!", duration=20)
    assert "Style: Title" in ass and "HE SAID WHAT?!" in ass


def test_queue_spacing_survives_posted_jobs(tmp_path):
    q = PostQueue(tmp_path / "q.db")
    q.add(Path("a.mp4"), "tiktok", "a", interval_minutes=60)
    q.mark_posted(q.due()[0], "url")
    q.add(Path("b.mp4"), "tiktok", "b", interval_minutes=60)  # e.g. next live chunk
    assert q.due() == []  # must wait the hour, not post right away
    assert q.next_due_at() > time.time() + 3500


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_go_with_local_file(tmp_path, monkeypatch, capsys):
    src = tmp_path / "vod.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24:duration=40",
         "-f", "lavfi", "-i", "sine=duration=40", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
        check=True,
    )
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: make_segments(8))
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(
        f"workdir: {tmp_path / 'data'}\nclip: {{min_seconds: 10, max_seconds: 15, width: 360, height: 640}}\n"
        "ai: {base_url: 'https://example.invalid/v1'}\n"
    )
    monkeypatch.delenv("CLIPCAST_AI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    rc = cli.main(["-c", str(cfg_file), "go", str(src), "-n", "2", "--angle", "hype", "--layout", "zoom",
                   "--every", "1h", "--to", "x"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "auto-posting is off" in out and "All done" in out
    clips = list((tmp_path / "data" / "clips").rglob("*.mp4"))
    assert len(clips) == 2
    import json
    meta = json.loads(clips[0].with_suffix(".json").read_text())
    assert set(meta["captions"]) == {"youtube", "tiktok", "instagram", "x"}


def test_config_defaults_are_free():
    cfg = Config()
    assert cfg.ai.api_key is None
    assert cfg.post.platforms == []


def test_platform_detection_and_live_urls():
    from clipcast.sources import live_url, platform_of

    assert platform_of("https://www.youtube.com/@abc") == "youtube"
    assert platform_of("https://youtu.be/xyz") == "youtube"
    assert platform_of("https://www.twitch.tv/kaicenat") == "twitch"
    assert platform_of("https://kick.com/adinross") == "kick"
    assert platform_of("https://example.com/v") == "other"
    assert platform_of("https://notyoutube.com/x") == "other"
    assert live_url("https://youtube.com/@abc") == "https://youtube.com/@abc/live"
    assert live_url("https://youtube.com/watch?v=123") == "https://youtube.com/watch?v=123"
    assert live_url("https://www.twitch.tv/kaicenat/") == "https://www.twitch.tv/kaicenat"
    assert live_url("https://kick.com/adinross") == "https://kick.com/adinross"
