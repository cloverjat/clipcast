"""Download videos/VODs and record live streams from YouTube, Twitch and Kick, via yt-dlp."""
from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass
class SourceVideo:
    path: Path
    title: str
    url: str
    video_id: str


def _ytdlp():
    try:
        import yt_dlp
    except ImportError as exc:
        raise SystemExit("yt-dlp is not installed. Run: pip install yt-dlp") from exc
    return yt_dlp


def download(url: str, out_dir: Path, max_height: int = 1080) -> SourceVideo:
    """Download a video (or a finished VOD). Re-uses the file if already downloaded."""
    if Path(url).exists():  # local file path also works
        p = Path(url)
        return SourceVideo(p, p.stem, str(p), p.stem)

    yt_dlp = _ytdlp()
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/b[height<={max_height}]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "quiet": True,
        "noprogress": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = downloaded_path(info, Path(ydl.prepare_filename(info)))
    return SourceVideo(path, info.get("title", path.stem), url, info.get("id", path.stem))


def downloaded_path(info: dict, guessed: Path) -> Path:
    """Where yt-dlp actually saved the file. When the fallback format isn't merged the
    file can be .webm or .mkv, so don't assume .mp4."""
    for d in info.get("requested_downloads") or []:
        fp = d.get("filepath")
        if fp and Path(fp).exists():
            return Path(fp)
    mp4 = guessed.with_suffix(".mp4")
    return mp4 if mp4.exists() or not guessed.exists() else guessed


def platform_of(url: str) -> str:
    """Which site a link is from: youtube, twitch, kick or other."""
    host = urlparse(url if "//" in url else "https://" + url).netloc.lower()
    for name, domains in (("youtube", ("youtube.com", "youtu.be")), ("twitch", ("twitch.tv",)), ("kick", ("kick.com",))):
        if any(host == d or host.endswith("." + d) for d in domains):
            return name
    return "other"


def live_url(channel_url: str) -> str:
    """The URL to check for a live stream. YouTube channels need /live added;
    Twitch and Kick channel links already point at the live stream."""
    url = channel_url.rstrip("/")
    if platform_of(url) == "youtube" and not url.endswith("/live") and "watch?v=" not in url:
        url += "/live"
    return url


def live_status(channel_url: str) -> dict | None:
    """Return stream info if the channel is live right now, else None.

    Works for YouTube (channel or /live URL), Twitch (twitch.tv/name) and Kick (kick.com/name).
    """
    yt_dlp = _ytdlp()
    url = live_url(channel_url)
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noprogress": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        return None
    return info if info and info.get("is_live") else None


def probe(url: str) -> dict:
    """Look up a URL without downloading. Has is_live=True for streams that are live now."""
    yt_dlp = _ytdlp()
    with yt_dlp.YoutubeDL({"quiet": True, "noprogress": True}) as ydl:
        return ydl.extract_info(url, download=False) or {}


def record_live(
    url: str,
    out_dir: Path,
    chunk_minutes: int,
    stop: Callable[[], bool] = lambda: False,
) -> Iterator[SourceVideo]:
    """Record a live stream in chunks until it ends. Yields each finished chunk right away,
    so clips can be made and posted while the stream is still going."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("FFmpeg not found.")
    out_dir.mkdir(parents=True, exist_ok=True)
    info = live_status(url)
    if not info:
        return
    stream_url = info.get("url") or _best_url(info)
    title = info.get("title", "live")
    vid = info.get("id", "live")
    n = 0
    while not stop():
        n += 1
        chunk = out_dir / f"{vid}-part{n:03d}.mp4"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", stream_url, "-t", str(chunk_minutes * 60), "-c", "copy", str(chunk),
        ]
        subprocess.run(cmd, check=False)
        if chunk.exists() and chunk.stat().st_size > 100_000:
            yield SourceVideo(chunk, f"{title} (part {n})", url, f"{vid}-{n}")
        # Stream ended? Stop. Still live? Refresh the stream URL (they expire) and keep going.
        info = live_status(url)
        if not info:
            return
        stream_url = info.get("url") or _best_url(info)


def record_chunks(
    channel_url: str,
    out_dir: Path,
    chunk_minutes: int,
    poll_seconds: int,
    stop: Callable[[], bool] = lambda: False,
) -> Iterator[SourceVideo]:
    """Wait for a channel to go live, record it until it ends, then wait for the next stream."""
    while not stop():
        if live_status(channel_url):
            yield from record_live(channel_url, out_dir, chunk_minutes, stop)
        else:
            time.sleep(poll_seconds)


def _best_url(info: dict) -> str:
    formats = [f for f in info.get("formats", []) if f.get("url") and (f.get("height") or 0) <= 1080]
    formats.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0))
    if not formats:
        raise RuntimeError("no playable stream format found")
    return formats[-1]["url"]
