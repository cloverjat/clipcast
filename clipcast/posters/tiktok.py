"""TikTok via the Content Posting API.

Setup: create an app at developers.tiktok.com, add the Content Posting API product with
the video.publish (direct post) or video.upload (drafts) scope, and get a user access token.
Until TikTok audits your app, direct posts can only be private (SELF_ONLY).
Set mode: draft in config to send clips to the TikTok inbox for manual posting instead.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

from .base import Poster, PosterError, PostResult

API = "https://open.tiktokapis.com/v2"
MAX_SINGLE = 64 * 1024 * 1024
CHUNK = 10 * 1024 * 1024


def plan_chunks(size: int) -> tuple[int, int]:
    """Return (chunk_size, total_chunk_count) following TikTok's rules:
    files up to 64MB go in one chunk; bigger files use 10MB chunks and the last
    chunk absorbs the remainder."""
    if size <= MAX_SINGLE:
        return size, 1
    return CHUNK, size // CHUNK


class TikTokPoster(Poster):
    name = "tiktok"
    required_env = ("TIKTOK_ACCESS_TOKEN",)

    def _token(self) -> str:
        refresh = os.getenv("TIKTOK_REFRESH_TOKEN")
        key, secret = os.getenv("TIKTOK_CLIENT_KEY"), os.getenv("TIKTOK_CLIENT_SECRET")
        if refresh and key and secret and self.options.get("auto_refresh", True):
            r = requests.post(
                f"{API}/oauth/token/",
                data={"client_key": key, "client_secret": secret,
                      "grant_type": "refresh_token", "refresh_token": refresh},
                timeout=30,
            )
            if r.ok and r.json().get("access_token"):
                os.environ["TIKTOK_ACCESS_TOKEN"] = r.json()["access_token"]
        return os.environ["TIKTOK_ACCESS_TOKEN"]

    def post(self, video: Path, caption: str) -> PostResult:
        self.check()
        token = self._token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
        size = video.stat().st_size
        chunk_size, total = plan_chunks(size)
        source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk_size, "total_chunk_count": total}

        if self.options.get("mode") == "draft":
            url, payload = f"{API}/post/publish/inbox/video/init/", {"source_info": source}
        else:
            url = f"{API}/post/publish/video/init/"
            payload = {
                "post_info": {
                    "title": caption[:2200],
                    "privacy_level": self.options.get("privacy", "SELF_ONLY"),
                    "disable_comment": False,
                    "disable_duet": False,
                    "disable_stitch": False,
                },
                "source_info": source,
            }
        r = requests.post(url, json=payload, headers=headers, timeout=60)
        data = r.json() if r.content else {}
        if not r.ok or data.get("error", {}).get("code") not in (None, "ok"):
            raise PosterError(f"tiktok init failed: {data.get('error') or r.text}")
        publish_id = data["data"]["publish_id"]
        upload_url = data["data"]["upload_url"]

        with open(video, "rb") as f:
            for i in range(total):
                start = i * chunk_size
                length = size - start if i == total - 1 else chunk_size
                f.seek(start)
                blob = f.read(length)
                up = requests.put(
                    upload_url,
                    data=blob,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(blob)),
                        "Content-Range": f"bytes {start}-{start + len(blob) - 1}/{size}",
                    },
                    timeout=300,
                )
                if up.status_code not in (200, 201, 206):
                    raise PosterError(f"tiktok upload chunk {i + 1}/{total} failed: {up.status_code} {up.text}")

        status = self._wait(publish_id, headers)
        return PostResult(self.name, True, "", publish_id, "" if status else "still processing")

    def _wait(self, publish_id: str, headers: dict, tries: int = 20) -> bool:
        for _ in range(tries):
            r = requests.post(f"{API}/post/publish/status/fetch/", json={"publish_id": publish_id},
                              headers=headers, timeout=30)
            status = (r.json().get("data") or {}).get("status", "")
            if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
                return True
            if status == "FAILED":
                raise PosterError(f"tiktok processing failed: {r.json()}")
            time.sleep(6)
        return False
