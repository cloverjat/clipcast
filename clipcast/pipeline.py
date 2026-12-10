"""Glue: source video -> transcript -> highlights -> rendered clips -> captions -> queue."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict

from .config import Config
from .highlights import find_highlights
from .models import Clip
from .posters import PosterError, active_platforms, get_poster
from .queue import PostQueue
from .render import render_clip
from .social import LIMITS, write_captions
from .sources import SourceVideo
from .transcribe import transcribe

log = logging.getLogger("clipcast")


def clip_video(src: SourceVideo, cfg: Config, count: int | None = None) -> list[Clip]:
    if count:
        cfg.clip.count = count
    log.info("Transcribing %s", src.path.name)
    segments = transcribe(src.path, cfg.ai.whisper_model, cfg.ai.language)
    log.info("Finding the best %s moments", cfg.clip.angle if cfg.clip.angle != "any" else "")
    highlights = find_highlights(segments, cfg.clip, cfg.ai)
    if not highlights:
        log.warning("No speech found, nothing to clip")
        return []

    out_dir = cfg.workdir / "clips" / src.video_id
    clips: list[Clip] = []
    for i, h in enumerate(highlights, 1):
        log.info("Rendering clip %d/%d (%.0fs-%.0fs)", i, len(highlights), h.start, h.end)
        path = render_clip(src.path, h, segments, out_dir, cfg.clip, i)
        # Captions for every platform, including ones you post to by hand (like X)
        captions = write_captions(h, list(LIMITS), cfg.ai, cfg.post.hashtags, src.title, cfg.clip.angle)
        clip = Clip(path, h, src.title, src.url, captions)
        path.with_suffix(".json").write_text(
            json.dumps({"highlight": asdict(h), "captions": captions, "source": src.url}, indent=2)
        )
        clips.append(clip)
    return clips


def queue_clips(clips: list[Clip], cfg: Config) -> int:
    platforms, blocked = active_platforms(cfg.post.platforms)
    for b in blocked:
        log.warning("%s auto-posting is off (paid API). Its caption is saved in each clip's .json.", b)
    q = PostQueue(cfg.db_path)
    n = 0
    for clip in clips:
        for platform in platforms:
            caption = clip.captions.get(platform, clip.highlight.title or clip.highlight.text[:100])
            q.add(clip.path, platform, caption, cfg.post.interval_minutes)
            n += 1
    return n


def post_due(cfg: Config, dry_run: bool = False, consume_dry_run: bool = False) -> list[str]:
    """Post every job that's due now. Returns human-readable result lines.

    consume_dry_run marks dry-run jobs as done, so a scheduled dry run moves through the queue.
    """
    q = PostQueue(cfg.db_path)
    lines = []
    for job in q.due():
        if dry_run or cfg.post.dry_run:
            if consume_dry_run:
                q.mark_posted(job, "dry-run")
            lines.append(f"[dry-run] {job.platform}: {job.clip_path.name} | {job.caption[:60]}")
            continue
        try:
            poster = get_poster(job.platform, cfg.platforms.get(job.platform))
            if not job.clip_path.exists():
                raise PosterError(f"clip file missing: {job.clip_path}")
            res = poster.post(job.clip_path, job.caption)
            q.mark_posted(job, res.url or res.post_id)
            lines.append(f"[posted] {job.platform}: {job.clip_path.name} {res.url}")
        except PosterError as exc:
            q.mark_failed(job, str(exc))
            lines.append(f"[failed] {job.platform}: {exc}")
        except Exception as exc:  # network drop, odd API reply: count it as a failed try, keep the loop alive
            log.exception("posting to %s crashed", job.platform)
            q.mark_failed(job, f"{type(exc).__name__}: {exc}")
            lines.append(f"[failed] {job.platform}: {type(exc).__name__}: {exc}")
    return lines
