"""clipcast command line.

  clipcast go <url> -n 5 --every 1h   one command: clip a video or live stream, then post on schedule
  clipcast clip <url|file> [-n 3]     make clips (and queue them if platforms are set)
  clipcast watch <channel-url>        auto-clip a channel every time it goes live
  clipcast post [--loop] [--dry-run]  post queued clips that are due
  clipcast status                     queue summary
  clipcast doctor                     check FFmpeg, AI key and platform credentials
  clipcast auth youtube               one-time YouTube login
"""
from __future__ import annotations

import argparse
import logging
import re
import shutil
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import __version__
from .angles import ANGLES
from .config import load_config
from .pipeline import clip_video, post_due, queue_clips
from .posters import REGISTRY, PosterError, active_platforms, get_poster
from .queue import PostQueue
from .sources import download, live_status, record_chunks, record_live

LAYOUTS = ("blur", "crop", "zoom")


def parse_interval(text: str) -> int:
    """'30' or '30m' -> 30, '2h' -> 120, '1h30m' -> 90. Minimum 1 minute."""
    text = str(text).strip().lower()
    if text.isdigit():
        return max(int(text), 1)
    parts = re.findall(r"(\d+)\s*(h|m)", text)
    if not parts or "".join(n + u for n, u in parts) != text.replace(" ", ""):
        raise argparse.ArgumentTypeError(f"can't read interval '{text}'. Use e.g. 15m, 1h, 1h30m")
    return max(sum(int(n) * (60 if u == "h" else 1) for n, u in parts), 1)


def apply_options(args, cfg) -> None:
    """Command-line choices override config.yaml."""
    if getattr(args, "every", None):
        cfg.post.interval_minutes = args.every
    if getattr(args, "angle", None):
        cfg.clip.angle = args.angle
    if getattr(args, "layout", None):
        cfg.clip.layout = args.layout
    if getattr(args, "no_title", False):
        cfg.clip.hook_title = False
    if getattr(args, "to", None):
        cfg.post.platforms = [p.strip() for p in args.to.split(",") if p.strip()]
    usable, blocked = active_platforms(cfg.post.platforms)
    for b in blocked:
        print(f"• {b}: auto-posting is off (paid API). Its caption is saved in each clip's .json so you can post it yourself.")
    cfg.post.platforms = usable


def add_clip_options(s: argparse.ArgumentParser) -> None:
    s.add_argument("--angle", choices=list(ANGLES), help="what kind of moments to look for")
    s.add_argument("--layout", choices=LAYOUTS, help="blur = full frame, crop = fill screen, zoom = fill + slow push-in")
    s.add_argument("--no-title", action="store_true", help="don't show the hook title at the top")
    s.add_argument("--every", type=parse_interval, metavar="TIME", help="time between posts, e.g. 15m, 1h, 1h30m")
    s.add_argument("--to", metavar="PLATFORMS", help="post to these, e.g. youtube,tiktok,instagram")


def cmd_clip(args, cfg) -> int:
    apply_options(args, cfg)
    src = download(args.source, cfg.workdir / "downloads")
    clips = clip_video(src, cfg, args.count)
    for c in clips:
        print(f"✔ {c.path}")
    if cfg.post.platforms and not args.no_queue:
        n = queue_clips(clips, cfg)
        print(f"Queued {n} posts for: {', '.join(cfg.post.platforms)}. Run `clipcast post --loop` to publish.")
    return 0


def _poster_loop(cfg, stop: threading.Event, dry_run: bool, every: float = 30) -> None:
    while not stop.is_set():
        for line in post_due(cfg, dry_run, consume_dry_run=dry_run):
            print(f"{datetime.now():%H:%M} {line}", flush=True)
        stop.wait(every)


def _is_live(url: str) -> bool:
    if Path(url).exists():
        return False
    return bool(live_status(url))


def cmd_go(args, cfg) -> int:
    """Hands-off mode: send a link and walk away."""
    apply_options(args, cfg)
    if not cfg.post.platforms:
        print("• No platforms to post to, so clips will only be saved. Use --to youtube,tiktok,instagram")
    print(f"Plan: {args.count or cfg.clip.count} clips | angle: {cfg.clip.angle} | layout: {cfg.clip.layout} | "
          f"one post every {cfg.post.interval_minutes} min per platform | to: {', '.join(cfg.post.platforms) or 'none'}")

    stop = threading.Event()
    poster = threading.Thread(target=_poster_loop, args=(cfg, stop, args.dry_run), daemon=True)
    poster.start()
    try:
        if _is_live(args.url):
            print(f"🔴 Live stream detected. Clipping every {cfg.live.chunk_minutes} min until it ends.")
            for chunk in record_live(args.url, cfg.workdir / "live", cfg.live.chunk_minutes, stop.is_set):
                clips = clip_video(chunk, cfg, args.count)
                n = queue_clips(clips, cfg)
                print(f"✔ {len(clips)} clips from {chunk.path.name}, {n} posts queued", flush=True)
            print("Stream ended.")
        else:
            print("Downloading video...")
            src = download(args.url, cfg.workdir / "downloads")
            clips = clip_video(src, cfg, args.count)
            n = queue_clips(clips, cfg)
            for c in clips:
                print(f"✔ {c.path.name}")
            print(f"{len(clips)} clips ready, {n} posts queued.")

        q = PostQueue(cfg.db_path)
        while q.pending_count() and cfg.post.platforms:
            nxt = q.next_due_at()
            when = datetime.fromtimestamp(nxt).strftime("%H:%M") if nxt else "soon"
            print(f"… {q.pending_count()} posts left, next at {when}", flush=True)
            time.sleep(min(max((nxt or 0) - time.time(), 30), 600))
        time.sleep(1)
        print("✅ All done.")
    except KeyboardInterrupt:
        print("\nStopped. Unposted clips stay in the queue: run `clipcast post --loop` to finish them.")
    finally:
        stop.set()
    return 0


def cmd_watch(args, cfg) -> int:
    apply_options(args, cfg)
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
        time.sleep(30)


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
    print("✔ AI key set" if cfg.ai.api_key else "• no AI key: using free built-in picker (works fine)")
    for name in cfg.post.platforms:
        try:
            get_poster(name, cfg.platforms.get(name)).check()
            print(f"✔ {name}")
        except PosterError as exc:
            print(f"{'•' if REGISTRY.get(name) and REGISTRY[name].blocked else '✘'} {exc}")
            if not (REGISTRY.get(name) and REGISTRY[name].blocked):
                ok = False
    if not cfg.post.platforms:
        print("• no platforms enabled (choose from: youtube, tiktok, instagram)")
    return 0 if ok else 1


def cmd_auth(args, cfg) -> int:
    if args.platform == "youtube":
        from .posters.youtube import authorize
        authorize()
        return 0
    print("Only YouTube needs an interactive login. Other platforms use tokens in .env.")
    return 1


def cmd_bot(args, cfg) -> int:
    import os

    from .telegram_bot import Bot, TelegramAPI

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN is missing. Make a bot with @BotFather and put the token in .env.")
        return 1
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    owner = int(chat) if chat.lstrip("-").isdigit() else None
    if owner is None:
        print("No TELEGRAM_CHAT_ID yet: open your bot in Telegram and send /start. The first chat to do that becomes the owner.")
    print("Bot running. Control it from Telegram. Ctrl+C to stop.")
    try:
        Bot(cfg, TelegramAPI(token), owner, args.dry_run).run()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="clipcast", description="Clip long videos into shorts and auto-post them.")
    p.add_argument("-c", "--config", default="config.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("go", help="clip a video or live stream and post on schedule, hands-off")
    s.add_argument("url", help="YouTube video, VOD, live stream link, or a local file")
    s.add_argument("-n", "--count", type=int, help="clips to make (for live streams: per chunk)")
    s.add_argument("--dry-run", action="store_true", help="do everything except actually posting")
    add_clip_options(s)
    s.set_defaults(fn=cmd_go)

    s = sub.add_parser("clip", help="clip a video URL or file")
    s.add_argument("source")
    s.add_argument("-n", "--count", type=int)
    s.add_argument("--no-queue", action="store_true", help="only make clips, don't queue posts")
    add_clip_options(s)
    s.set_defaults(fn=cmd_clip)

    s = sub.add_parser("watch", help="auto-clip a channel every time it goes live")
    s.add_argument("channel")
    s.add_argument("-n", "--count", type=int, help="clips per chunk")
    s.add_argument("--dry-run", action="store_true")
    add_clip_options(s)
    s.set_defaults(fn=cmd_watch)

    s = sub.add_parser("post", help="publish queued clips that are due")
    s.add_argument("--loop", action="store_true", help="keep running and post on schedule")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_post)

    s = sub.add_parser("bot", help="control clipcast from a Telegram bot")
    s.add_argument("--dry-run", action="store_true", help="never really post")
    s.set_defaults(fn=cmd_bot)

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
