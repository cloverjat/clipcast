from __future__ import annotations

from typing import Any

from .base import Poster, PosterError, PostResult
from .instagram import InstagramPoster
from .tiktok import TikTokPoster
from .x import XPoster
from .youtube import YouTubePoster

REGISTRY: dict[str, type[Poster]] = {
    "youtube": YouTubePoster,
    "tiktok": TikTokPoster,
    "x": XPoster,
    "instagram": InstagramPoster,
}


def get_poster(name: str, options: dict[str, Any] | None = None) -> Poster:
    if name not in REGISTRY:
        raise PosterError(f"unknown platform '{name}'. Available: {', '.join(REGISTRY)}")
    return REGISTRY[name](options)


__all__ = ["REGISTRY", "Poster", "PosterError", "PostResult", "get_poster"]
