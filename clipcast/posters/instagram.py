"""Instagram Reels via the Instagram Graph API.

Setup: an Instagram Business or Creator account linked to a Facebook Page, a Meta app with
instagram_content_publish permission, and a long-lived access token.
The video is sent with Meta's resumable upload, so no public hosting is needed. If you set
`public_url_base` in config, the clip URL is passed to Meta instead.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

from .base import Poster, PosterError, PostResult


class InstagramPoster(Poster):
    name = "instagram"
    required_env = ("IG_USER_ID", "IG_ACCESS_TOKEN")

    @property
    def graph(self) -> str:
        return f"https://graph.facebook.com/{self.options.get('api_version', 'v21.0')}"

    def post(self, video: Path, caption: str) -> PostResult:
        self.check()
        user, token = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
        base_url = self.options.get("public_url_base")
        params = {"media_type": "REELS", "caption": caption[:2200], "access_token": token,
                  "share_to_feed": "true"}
        if base_url:
            params["video_url"] = f"{base_url.rstrip('/')}/{video.name}"
        else:
            params["upload_type"] = "resumable"

        r = requests.post(f"{self.graph}/{user}/media", data=params, timeout=60)
        if not r.ok:
            raise PosterError(f"instagram container failed: {r.text}")
        container = r.json()["id"]

        if not base_url:
            upload_uri = r.json().get("uri") or f"https://rupload.facebook.com/ig-api-upload/{self.options.get('api_version', 'v21.0')}/{container}"
            data = video.read_bytes()
            up = requests.post(
                upload_uri,
                data=data,
                headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))},
                timeout=600,
            )
            if not up.ok:
                raise PosterError(f"instagram upload failed: {up.text}")

        for _ in range(60):  # Reels can take a couple of minutes to process
            s = requests.get(f"{self.graph}/{container}",
                             params={"fields": "status_code,status", "access_token": token}, timeout=30).json()
            code = s.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise PosterError(f"instagram processing failed: {s}")
            time.sleep(5)
        else:
            raise PosterError("instagram: timed out waiting for processing")

        pub = requests.post(f"{self.graph}/{user}/media_publish",
                            data={"creation_id": container, "access_token": token}, timeout=60)
        if not pub.ok:
            raise PosterError(f"instagram publish failed: {pub.text}")
        media_id = pub.json().get("id", "")
        return PostResult(self.name, True, "", media_id)
