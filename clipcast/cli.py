"""clipcast command line.

  clipcast clip <url|file> [-n 3]     make clips (and queue them if platforms are set)
  clipcast watch <channel-url>        auto-clip a channel whenever it goes live
  clipcast post [--loop] [--dry-run]  post queued clips that are due
  clipcast status                     queue summary
  clipcast doctor                     check FFmpeg, AI key and platform credentials
  clipcast auth youtube               one-time YouTube login
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
import threading
import time

from . import __version__
from .config import load_config
from .pipeline import clip_video, post_due, queue_clips
from .posters import REGISTRY, PosterError, get_poster
from .queue import PostQueue
from .sources import download, record_chunks


def cmd_clip(args, cfg) -> int:
    src = download(args.source, cfg.workdir / "downloads")
    clips = clip_video(src, cfg, args.count)
    for c in clips:
        print(f"✔ {c.path}")
    if cfg.post.platforms and not args.no_queue:
        n = queue_clips(clips, cfg)
        print(f"Queued {n} posts for: {', '.join(cfg.post.platforms)}. Run `clipcast post --loop` to publish.")
    return 0


def _poster_loop(cfg, stop: threading.Event, dry_run: bool) -> None:
    while not stop.is_set():
        for line in post_due(cfg, dry_run):
            print(line)
        stop.wait(60)


def cmd_watch(args, cfg) -> int:
    stop = threading.Event()
    t = threading.Thread(target=_poster_loop, args=(cfg, stop, args.dry_run), daemon=True)
    t.start()
    print(f"Watching {args.channel}. Clips are made every {cfg.live.chunk_minutes} min while live. Ctrl+C to stop.")
    try:
        for chunk in record_chunks(args.channel, cfg.workdir / "live", cfg.live.chunk_minutes,
                                   cfg.live.poll_seconds, stop.is_set):
            clips = clip_video(chunk, cfg, args.count)
            n = queue_clips(clips, cfg)
            print(f"✔ {len(clips)} clips from {chunk.path.name}, {n} posts queued")
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
    return 0


def cmd_post(args, cfg) -> int:
    while True:
        for line in post_due(cfg, args.dry_run):
            print(line)
        if not args.loop:
            return 0
        time.sleep(60)


def cmd_status(args, cfg) -> int:
    summary = PostQueue(cfg.db_path).summary()
    if not summary:
        print("Queue is empty.")
    for platform, counts in summary.items():
        print(f"{platform:10} " + "  ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


def cmd_doctor(args, cfg) -> int:
    ok = True
    print(f"clipcast {__version__}")
    print(("✔" if shutil.which("ffmpeg") else "✘") + " ffmpeg")
    ok &= bool(shutil.which("ffmpeg"))
    try:
        import faster_whisper  # noqa: F401
        print("✔ faster-whisper")
    except ImportError:
        print("✘ faster-whisper (pip install 'clipcast[whisper]')")
        ok = False
    print("✔ AI key set" if cfg.ai.api_key else "• no AI key: using built-in heuristics (still works)")
    for name in cfg.post.platforms:
        try:
            get_poster(name, cfg.platforms.get(name)).check()
            print(f"✔ {name}")
        except PosterError as exc:
            print(f"✘ {exc}")
            ok = False
    if not cfg.post.platforms:
        print(f"• no platforms enabled (choose from: {', '.join(REGISTRY)})")
    return 0 if ok else 1


def cmd_auth(args, cfg) -> int:
    if args.platform == "youtube":
        from .posters.youtube import authorize
        authorize()
        return 0
    print("Only YouTube needs an interactive login. Other platforms use tokens in .env.")
    return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="clipcast", description="Clip long videos into shorts and auto-post them.")
    p.add_argument("-c", "--config", default="config.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("clip", help="clip a video URL or file")
    s.add_argument("source")
    s.add_argument("-n", "--count", type=int)
    s.add_argument("--no-queue", action="store_true", help="only make clips, don't queue posts")
    s.set_defaults(fn=cmd_clip)

    s = sub.add_parser("watch", help="auto-clip a channel when it goes live")
    s.add_argument("channel")
    s.add_argument("-n", "--count", type=int, help="clips per chunk")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_watch)

    s = sub.add_parser("post", help="publish queued clips that are due")
    s.add_argument("--loop", action="store_true", help="keep running and post on schedule")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_post)

    sub.add_parser("status", help="show the post queue").set_defaults(fn=cmd_status)
    sub.add_parser("doctor", help="check your setup").set_defaults(fn=cmd_doctor)

    s = sub.add_parser("auth", help="log in to a platform")
    s.add_argument("platform", choices=["youtube"])
    s.set_defaults(fn=cmd_auth)

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(message)s")
    cfg = load_config(args.config)
    return args.fn(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
