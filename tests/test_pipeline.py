import shutil
import subprocess

import pytest

from clipcast import pipeline
from clipcast.config import Config
from clipcast.sources import SourceVideo
from tests.test_core import make_segments


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_clip_queue_and_dry_run_post(tmp_path, monkeypatch):
    src = tmp_path / "talk.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24:duration=60",
         "-f", "lavfi", "-i", "sine=duration=60", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
        check=True,
    )
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: make_segments(12))
    cfg = Config(workdir=tmp_path / "data")
    cfg.clip.count, cfg.clip.min_seconds, cfg.clip.max_seconds = 2, 10, 20
    cfg.clip.width, cfg.clip.height = 360, 640
    cfg.ai.api_key, cfg.ai.base_url = None, "https://example.invalid/v1"
    cfg.post.platforms = ["tiktok", "youtube"]

    clips = pipeline.clip_video(SourceVideo(src, "Talk", str(src), "talk"), cfg)
    assert len(clips) == 2 and all(c.path.exists() for c in clips)
    assert set(clips[0].captions) == {"tiktok", "youtube", "instagram", "x"}
    assert pipeline.queue_clips(clips, cfg) == 4
    lines = pipeline.post_due(cfg, dry_run=True)
    assert len(lines) == 2 and all(line.startswith("[dry-run]") for line in lines)


def test_post_due_marks_crashing_poster_failed(tmp_path, monkeypatch):
    from clipcast.queue import PostQueue

    cfg = Config(workdir=tmp_path / "data")
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"x")
    PostQueue(cfg.db_path).add(clip, "tiktok", "hi", 60)

    class Boom:
        def post(self, video, caption):
            raise ConnectionError("network down")

    monkeypatch.setattr(pipeline, "get_poster", lambda *a, **k: Boom())
    lines = pipeline.post_due(cfg)
    assert lines and lines[0].startswith("[failed] tiktok: ConnectionError")
    assert PostQueue(cfg.db_path).due() == []  # pushed back for a later retry, not hammered every loop


def test_unknown_platforms_are_skipped():
    from clipcast.posters import active_platforms

    assert active_platforms(["youtube", "youtub", "x"]) == (["youtube"], ["x"])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_hook_sound_keeps_voice_volume(tmp_path):
    from clipcast.models import Highlight
    from clipcast.render import render_clip

    src, sfx = tmp_path / "talk.mp4", tmp_path / "hit.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=24:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", str(src)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                    "-t", "3", str(sfx)], check=True)  # silent "sound effect": voice level should not change

    def peak(path, start, dur):
        res = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(start), "-t", str(dur), "-i", str(path),
                              "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
        return float(res.stderr.split("max_volume:")[1].split("dB")[0])

    cfg = Config()
    cfg.clip.width, cfg.clip.height, cfg.clip.hook_title, cfg.clip.hook_sfx = 180, 320, False, str(sfx)
    out = render_clip(src, Highlight(0, 4, 1, "x"), [], tmp_path / "out", cfg.clip)
    assert abs(peak(out, 0.2, 1) - peak(src, 0.2, 1)) < 2  # was about 6 dB quieter while the sound played
