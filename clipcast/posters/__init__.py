from __future__ import annotations

import logging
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


def active_platforms(names: list[str]) -> tuple[list[str], list[str]]:
    """Split requested platforms into (usable, blocked)."""
    usable, blocked = [], []
    for n in names:
        if n not in REGISTRY:
            logging.getLogger("clipcast").warning(
                "unknown platform '%s' skipped. Available: %s", n, ", ".join(REGISTRY))
            continue
        if REGISTRY[n].blocked:
            blocked.append(n)
        else:
            usable.append(n)
    return usable, blocked


def get_poster(name: str, options: dict[str, Any] | None = None) -> Poster:
    if name not in REGISTRY:
        raise PosterError(f"unknown platform '{name}'. Available: {', '.join(REGISTRY)}")
    return REGISTRY[name](options)


__all__ = ["REGISTRY", "PostResult", "Poster", "PosterError", "active_platforms", "get_poster"]
