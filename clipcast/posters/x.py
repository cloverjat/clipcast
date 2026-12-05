"""X (Twitter) via tweepy: chunked media upload, then a post with the video attached.

Setup: create an app at developer.x.com with Read and Write permissions and generate the
user access token + secret. Video upload may require a paid API tier.
"""
from __future__ import annotations

import os
from pathlib import Path

from .base import Poster, PosterError, PostResult


class XPoster(Poster):
    name = "x"
    required_env = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")

    def post(self, video: Path, caption: str) -> PostResult:
        self.check()
        try:
            import tweepy
        except ImportError as exc:
            raise PosterError("Run: pip install 'clipcast[x]'") from exc

        keys = dict(
            consumer_key=os.environ["X_API_KEY"],
            consumer_secret=os.environ["X_API_SECRET"],
            access_token=os.environ["X_ACCESS_TOKEN"],
            access_token_secret=os.environ["X_ACCESS_SECRET"],
        )
        try:
            auth = tweepy.OAuth1UserHandler(**keys)
            media = tweepy.API(auth).media_upload(
                filename=str(video), media_category="tweet_video", chunked=True, wait_for_async_finalize=True
            )
            resp = tweepy.Client(**keys).create_tweet(text=caption[:280], media_ids=[media.media_id])
        except Exception as exc:
            raise PosterError(f"x: {exc}") from exc
        tid = str(resp.data.get("id", ""))
        return PostResult(self.name, True, f"https://x.com/i/status/{tid}", tid)
