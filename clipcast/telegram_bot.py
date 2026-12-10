"""Control clipcast from Telegram.

Send the bot a video, stream or VOD link, tap buttons to choose how many clips, which kind of
moments, the layout, where to post and how often. It clips, sends you the results to approve (or
posts on its own if you pick auto), and keeps posting on schedule.

Needs only the standard library. Create a bot with @BotFather, then set TELEGRAM_BOT_TOKEN and
TELEGRAM_CHAT_ID in .env. Only that chat is obeyed.
"""
from __future__ import annotations

import copy
import json
import logging
import queue
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .angles import ANGLES
from .config import Config
from .models import Clip
from .pipeline import clip_video, post_due, queue_clips
from .posters import REGISTRY, active_platforms
from .queue import PostQueue
from .sources import download, live_status, record_live

log = logging.getLogger("clipcast")

LAYOUTS = ("blur", "crop", "zoom")
SETTABLE = ("count", "angle", "layout", "gap")  # Draft fields a "set:" button may change
COUNTS = (1, 3, 5, 8)
GAPS = ("15m", "30m", "1h", "2h")
URL_RE = re.compile(r"https?://\S+")

HELP = (
    "Send me a link (YouTube, Twitch, Kick, a live stream or a VOD) and I'll show buttons to choose "
    "how it gets clipped.\n\n"
    "/status  what's queued and posted\n"
    "/post  post anything that's due right now\n"
    "/stop  stop the current job or live recording\n"
    "/help  this message"
)


class TelegramError(RuntimeError):
    pass


class TelegramAPI:
    """Minimal Bot API client (JSON calls plus multipart video upload)."""

    def __init__(self, token: str, timeout: float = 60):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.timeout = timeout

    def call(self, method: str, **params):
        req = urllib.request.Request(
            self.base + method, data=json.dumps(params).encode(), headers={"Content-Type": "application/json"}
        )
        return self._open(req, self.timeout)

    def send_video(self, chat_id: int, path: Path, caption: str = "", reply_markup: dict | None = None):
        boundary = uuid.uuid4().hex
        fields = {"chat_id": str(chat_id), "caption": caption[:1000], "supports_streaming": "true"}
        if reply_markup:
            fields["reply_markup"] = json.dumps(reply_markup)
        body = b""
        for k, v in fields.items():
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="video"; filename="{path.name}"\r\n'
                 "Content-Type: video/mp4\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            self.base + "sendVideo", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        return self._open(req, 300)

    @staticmethod
    def _open(req, timeout):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise TelegramError(f"Telegram said {e.code}: {e.read()[:200]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise TelegramError(f"can't reach Telegram: {e}") from e
        if not data.get("ok"):
            raise TelegramError(str(data))
        return data["result"]


@dataclass
class Draft:
    url: str
    count: int = 3
    angle: str = "any"
    layout: str = "blur"
    platforms: list[str] = field(default_factory=list)
    gap: str = "1h"
    review: bool = True


def _btn(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


class Bot:
    def __init__(self, cfg: Config, api, owner_id: int | None, dry_run: bool = False):
        self.cfg = cfg
        self.api = api
        self.owner_id = owner_id
        self.dry_run = dry_run
        self.draft: Draft | None = None
        self.jobs: queue.Queue[Draft] = queue.Queue()
        self.reviews: dict[str, tuple[Clip, Config]] = {}
        self.stop = threading.Event()
        self.busy = False
        self.offset = 0
        self.usable, _ = active_platforms(sorted(REGISTRY))

    # ---- sending helpers -------------------------------------------------
    def say(self, text: str, markup: dict | None = None):
        params = {"chat_id": self.owner_id, "text": text[:4000]}
        if markup:
            params["reply_markup"] = markup
        try:
            return self.api.call("sendMessage", **params)
        except TelegramError as e:
            log.warning("telegram: %s", e)

    # ---- settings card ---------------------------------------------------
    def card_text(self, d: Draft) -> str:
        return (
            f"🎬 {d.url}\n\n"
            f"Clips: {d.count}\nMoments: {d.angle}\nLayout: {d.layout}\n"
            f"Post to: {', '.join(d.platforms) or 'nowhere (just save clips)'}\n"
            f"One post every: {d.gap}\n"
            f"Mode: {'I approve each clip first' if d.review else 'auto, post without asking'}"
        )

    def card_markup(self, d: Draft) -> dict:
        def mark(cond, label):
            return ("✅ " if cond else "") + label

        angles = list(ANGLES)
        rows = [
            [_btn(mark(d.count == n, f"{n} clips"), f"set:count:{n}") for n in COUNTS],
            *[[_btn(mark(d.angle == a, a), f"set:angle:{a}") for a in angles[i:i + 4]] for i in range(0, len(angles), 4)],
            [_btn(mark(d.layout == x, x), f"set:layout:{x}") for x in LAYOUTS],
            [_btn(mark(p in d.platforms, p), f"tog:{p}") for p in self.usable],
            [_btn(mark(d.gap == g, g), f"set:gap:{g}") for g in GAPS],
            [_btn("🔍 Approve each" if d.review else "🤖 Auto-post", "tog:review")],
            [_btn("▶️ Start", "go"), _btn("✖ Cancel", "cancel")],
        ]
        return {"inline_keyboard": rows}

    def show_card(self, d: Draft, message_id: int | None = None):
        text, markup = self.card_text(d), self.card_markup(d)
        if message_id:
            try:
                self.api.call("editMessageText", chat_id=self.owner_id, message_id=message_id,
                              text=text, reply_markup=markup)
                return
            except TelegramError as e:
                if "not modified" in str(e):
                    return
        self.say(text, markup)

    # ---- incoming --------------------------------------------------------
    def handle_update(self, update: dict) -> None:
        if "callback_query" in update:
            cq = update["callback_query"]
            if not self._allowed(cq["from"]["id"], cq.get("message", {}).get("chat", {}).get("id")):
                return
            self._safe_answer(cq["id"])
            self.on_button(cq["data"], cq["message"]["message_id"])
            return
        msg = update.get("message")
        if not msg:
            return
        chat_id = msg["chat"]["id"]
        text = (msg.get("text") or "").strip()
        if self.owner_id is None and text.split("@")[0].lower() == "/start":
            self.claim(chat_id)
            return
        if self.owner_id is None or chat_id != self.owner_id:
            # Never obey strangers. Tell the owner-to-be their id so they can lock the bot to themselves.
            self.api.call("sendMessage", chat_id=chat_id, text=(
                f"Your chat id is {chat_id}. Put TELEGRAM_CHAT_ID={chat_id} in clipcast's .env and restart "
                "the bot. Until then I won't do anything."))
            return
        self.on_text(text)

    def claim(self, chat_id: int) -> None:
        """First /start becomes the owner and is remembered in .env. Do this right after creating the bot."""
        self.owner_id = chat_id
        try:
            with open(".env", "a", encoding="utf-8") as f:
                f.write(f"\nTELEGRAM_CHAT_ID={chat_id}\n")
        except OSError as e:
            log.warning("couldn't save chat id to .env: %s", e)
        self.say("👋 You're set as the owner. I'll only obey this chat.\n\n" + HELP)

    def _allowed(self, user_id, chat_id) -> bool:
        return self.owner_id is not None and chat_id == self.owner_id

    def _safe_answer(self, cq_id: str) -> None:
        try:
            self.api.call("answerCallbackQuery", callback_query_id=cq_id)
        except TelegramError:
            pass

    def on_text(self, text: str) -> None:
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if cmd in ("/start", "/help"):
            self.say("👋 clipcast is ready.\n\n" + HELP)
        elif cmd == "/status":
            self.say(self.status_text())
        elif cmd == "/post":
            lines = post_due(self.cfg, self.dry_run, consume_dry_run=self.dry_run)
            self.say("\n".join(lines) or "Nothing is due yet.")
        elif cmd == "/stop":
            self.stop.set()
            self.say("🛑 Stopping the current job. Clips already queued will still post on schedule.")
        elif m := URL_RE.search(text):
            self.draft = self.new_draft(m.group(0))
            self.show_card(self.draft)
        else:
            self.say(HELP)

    def new_draft(self, url: str) -> Draft:
        c = self.cfg
        plats = [p for p in c.post.platforms if p in self.usable] or (["youtube"] if "youtube" in self.usable else [])
        return Draft(url=url, count=c.clip.count, angle=c.clip.angle, layout=c.clip.layout,
                     platforms=plats, gap=f"{c.post.interval_minutes}m")

    def on_button(self, data: str, message_id: int) -> None:
        if data.startswith(("rv:ok:", "rv:no:")):
            return self.on_review(data, message_id)
        d = self.draft
        if not d:
            return self.say("That card has expired. Send the link again.")
        kind, _, rest = data.partition(":")
        if data == "cancel":
            self.draft = None
            return self.say("Cancelled.")
        if data == "go":
            self.draft = None
            self.jobs.put(d)
            where = f"{self.jobs.qsize()} in line" if self.busy else "starting now"
            return self.say(f"▶️ On it ({where}). I'll message you as it goes.")
        if kind == "set":
            field_, _, value = rest.partition(":")
            if field_ not in SETTABLE:  # only the card's own buttons, never e.g. url or platforms
                return
            if field_ == "count":
                if not value.isdigit():
                    return
                value = int(value)
            setattr(d, field_, value)
        elif data == "tog:review":
            d.review = not d.review
        elif kind == "tog" and rest in self.usable:
            d.platforms = [p for p in d.platforms if p != rest] if rest in d.platforms else d.platforms + [rest]
        self.show_card(d, message_id)

    def on_review(self, data: str, message_id: int) -> None:
        _, verdict, key = data.split(":", 2)
        item = self.reviews.pop(key, None)
        if not item:
            return self.say("That clip was already handled.")
        clip, jcfg = item
        if verdict == "ok":
            n = queue_clips([clip], jcfg)
            self.say(f"✅ Queued {n} post(s) for {clip.path.name}.")
        else:
            self.say(f"🗑 Skipped {clip.path.name}.")

    def status_text(self) -> str:
        summary = PostQueue(self.cfg.db_path).summary()
        if not summary:
            return "Queue is empty."
        return "\n".join(f"{p}: " + ", ".join(f"{k}={v}" for k, v in sorted(c.items())) for p, c in summary.items())

    # ---- background work -------------------------------------------------
    def job_cfg(self, d: Draft) -> Config:
        from .cli import parse_interval  # local import avoids a cycle

        jc = copy.deepcopy(self.cfg)
        jc.clip.count, jc.clip.angle, jc.clip.layout = d.count, d.angle, d.layout
        jc.post.interval_minutes = parse_interval(d.gap)
        jc.post.platforms = list(d.platforms)
        return jc

    def run_job(self, d: Draft) -> None:
        jc = self.job_cfg(d)
        self.stop.clear()
        try:
            if not Path(d.url).exists() and live_status(d.url):
                self.say("🔴 That's live. I'll clip it every "
                         f"{jc.live.chunk_minutes} min until it ends (auto-post). /stop to end.")
                for chunk in record_live(d.url, jc.workdir / "live", jc.live.chunk_minutes, self.stop.is_set):
                    clips = clip_video(chunk, jc, d.count)
                    n = queue_clips(clips, jc)
                    self.say(f"✔ {len(clips)} clips from this chunk, {n} posts queued.")
                return self.say("Stream ended.")
            self.say("⬇️ Downloading…")
            src = download(d.url, jc.workdir / "downloads")
            self.say("🧠 Transcribing and picking moments. This can take several minutes.")
            clips = clip_video(src, jc, d.count)
            if not clips:
                return self.say("I couldn't find any speech to clip in that video.")
            if not d.review:
                n = queue_clips(clips, jc)
                return self.say(f"✔ {len(clips)} clips made, {n} posts queued. I'll post them on schedule.")
            self.say(f"✔ {len(clips)} clips ready. Approve the ones you want posted:")
            for c in clips:
                self.send_for_review(c, jc)
        except Exception as e:  # report instead of dying silently
            log.exception("job failed")
            self.say(f"❌ That failed: {e}")

    def send_for_review(self, clip: Clip, jc: Config) -> None:
        key = uuid.uuid4().hex[:10]
        self.reviews[key] = (clip, jc)
        cap = clip.highlight.title or clip.path.name
        yt = clip.captions.get("youtube") or ""
        markup = {"inline_keyboard": [[_btn("✅ Post it", f"rv:ok:{key}"), _btn("🗑 Skip", f"rv:no:{key}")]]}
        try:
            self.api.send_video(self.owner_id, clip.path, f"{cap}\n\n{yt}", markup)
        except TelegramError as e:
            self.say(f"{clip.path.name} (couldn't upload the video: {e})", markup)

    def worker(self) -> None:
        while True:
            d = self.jobs.get()
            self.busy = True
            try:
                self.run_job(d)
            finally:
                self.busy = False

    def poster(self, every: float = 30) -> None:
        while True:
            try:
                for line in post_due(self.cfg, self.dry_run, consume_dry_run=self.dry_run):
                    self.say(line)
            except Exception:
                log.exception("poster loop")
            time.sleep(every)

    # ---- main loop -------------------------------------------------------
    def poll_once(self, timeout: int = 30) -> None:
        updates = self.api.call("getUpdates", offset=self.offset, timeout=timeout)
        for u in updates:
            self.offset = u["update_id"] + 1
            try:
                self.handle_update(u)
            except Exception:
                log.exception("update failed")

    def run(self) -> None:
        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.poster, daemon=True).start()
        if self.owner_id:
            self.say("🟢 clipcast is online. Send me a link to start.")
        while True:
            try:
                self.poll_once()
            except TelegramError as e:
                log.warning("telegram: %s", e)
                time.sleep(5)
