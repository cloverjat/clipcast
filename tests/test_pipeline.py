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
