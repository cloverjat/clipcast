"""Cut, reframe to vertical and burn captions with FFmpeg."""
from __future__ import annotations

import functools
import re
import shutil
import subprocess
from pathlib import Path

from .config import ClipSettings
from .models import Highlight, Segment
from .subtitles import build_ass, words_in_range


def require_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise SystemExit("FFmpeg not found. Install it from https://ffmpeg.org and make sure it's on your PATH.")
    return path


def has_audio(path: Path) -> bool:
    """True if the file has an audio stream. Assumes yes when ffprobe isn't around."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True
    res = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=False,
    )
    return bool(res.stdout.strip())


@functools.cache
def amix_has_normalize() -> bool:
    """Newer FFmpeg lets amix keep each input at full volume. Older builds don't have the option."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    res = subprocess.run([ffmpeg, "-hide_banner", "-h", "filter=amix"], capture_output=True, text=True, check=False)
    return "normalize" in res.stdout


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "clip"


def video_filter(settings: ClipSettings, ass_name: str | None) -> str:
    w, h = settings.width, settings.height
    if settings.layout == "crop":
        chain = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    elif settings.layout == "zoom":  # center crop with a slow push-in, keeps the shot moving
        chain = (
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"zoompan=z='min(1+0.0007*on,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={w}x{h}:fps=30,setsar=1"
        )
    else:  # blur: whole frame visible, blurred copy fills the background
        chain = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:5[bgb];"
            f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fgs];"
            f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1"
        )
    if ass_name:
        chain += f",ass={ass_name}"
    return chain + "[v]"


def render_clip(
    source: Path,
    highlight: Highlight,
    segments: list[Segment],
    out_dir: Path,
    settings: ClipSettings,
    index: int = 1,
) -> Path:
    ffmpeg = require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{index:02d}-{slugify(highlight.title or highlight.text)}"
    out_path = out_dir / f"{name}.mp4"

    ass_name = None
    words = words_in_range(segments, highlight.start, highlight.end)
    title = highlight.title if settings.hook_title else ""
    if words or title:
        ass_name = f"{name}.ass"
        (out_dir / ass_name).write_text(
            build_ass(words, settings.width, settings.height, settings.caption_style, settings.words_per_line,
                      title=title, duration=highlight.duration),
            encoding="utf-8",
        )

    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{highlight.start:.3f}", "-t", f"{highlight.duration:.3f}",
        "-i", str(source.resolve()),
    ]
    vf = video_filter(settings, ass_name)
    if settings.hook_sfx and Path(settings.hook_sfx).exists():
        cmd += ["-i", str(Path(settings.hook_sfx).resolve())]
        if has_audio(source):
            norm = ":normalize=0" if amix_has_normalize() else ""
            vf += f";[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=0{norm}[a]"
        else:  # silent source: amix would fail on the missing [0:a], so use the sound alone, padded to clip length
            vf += f";[1:a]apad=whole_dur={highlight.duration:.3f}[a]"
        audio_map = "[a]"
    else:
        audio_map = "0:a?"
    cmd += [
        "-filter_complex", vf,
        "-map", "[v]", "-map", audio_map,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        out_path.name,
    ]
    # Run inside out_dir so the .ass path has no drive letters/colons (FFmpeg filter escaping on Windows)
    subprocess.run(cmd, check=True, cwd=out_dir)
    return out_path
