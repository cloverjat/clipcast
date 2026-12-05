"""Write a caption per platform, sized to each platform's limits."""
from __future__ import annotations

import re

from .config import AISettings
from .llm import LLMUnavailable, chat_json
from .models import Highlight

LIMITS = {"youtube": 100, "x": 280, "tiktok": 2200, "instagram": 2200}  # youtube = title length
STYLE = {
    "youtube": "a Shorts title under 90 characters, curiosity-driven, no hashtags except #shorts at the end",
    "tiktok": "one or two punchy lines plus 3-5 relevant hashtags",
    "instagram": "a short hook line, one line of context, then 5-8 relevant hashtags",
    "x": "one tweet under 240 characters, conversational, at most 2 hashtags",
}


def _hashtag(word: str) -> str:
    return "#" + re.sub(r"[^A-Za-z0-9]", "", word)


def fit(text: str, limit: int) -> str:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:-") + "…"


def fallback_caption(h: Highlight, platform: str, extra_tags: list[str]) -> str:
    hook = h.title or h.text.split(".")[0]
    hook = fit(hook, 90)
    tags = [_hashtag(t) for t in extra_tags if t]
    if platform == "youtube":
        return fit(f"{hook} #shorts", LIMITS["youtube"])
    if platform == "x":
        return fit(" ".join([hook] + tags[:2]), LIMITS["x"])
    return fit(" ".join([hook, ""] + tags[:8]), LIMITS[platform])


def write_captions(
    h: Highlight,
    platforms: list[str],
    ai: AISettings,
    extra_tags: list[str],
    source_title: str = "",
    angle: str = "any",
) -> dict[str, str]:
    platforms = [p for p in platforms if p in LIMITS]
    if not platforms:
        return {}
    try:
        wanted = "\n".join(f'- "{p}": {STYLE[p]}' for p in platforms)
        data = chat_json(
            ai,
            "You write social media captions for short vertical video clips. Plain, natural "
            "wording that sounds like a real person. No emojis spam, no clickbait lies, "
            "nothing the clip doesn't actually show.",
            f"Source video: {source_title}\nClip angle: {angle}\nClip transcript: {h.text}\n\n"
            f"Write captions as JSON with these keys:\n{wanted}",
        )
        if not isinstance(data, dict):
            raise LLMUnavailable("expected an object")
        out = {}
        tags = " ".join(_hashtag(t) for t in extra_tags if t)
        for p in platforms:
            text = str(data.get(p) or fallback_caption(h, p, extra_tags))
            if tags and p != "youtube":
                text = f"{text} {tags}"
            out[p] = fit(text, LIMITS[p])
        return out
    except LLMUnavailable:
        return {p: fallback_caption(h, p, extra_tags) for p in platforms}
