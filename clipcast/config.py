"""Config loading. Values come from config.yaml, then environment variables override them.

Secrets (API keys, tokens) should live in environment variables or a .env file,
never in config.yaml.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ClipSettings:
    count: int = 3
    min_seconds: float = 15
    max_seconds: float = 59
    width: int = 1080
    height: int = 1920
    layout: str = "blur"  # blur (fit + blurred background) | crop (center crop) | zoom (crop + slow push-in)
    angle: str = "any"  # any | funny | hype | insight | drama | motivational | story
    hook_title: bool = True  # show a hook title at the top of the clip
    caption_style: str = "bold"  # "bold" or "minimal"
    words_per_line: int = 3
    hook_sfx: str | None = None  # optional path to a short sound played at clip start


@dataclass
class AISettings:
    # Any OpenAI-compatible endpoint: OpenAI, Groq, OpenRouter, Together, local Ollama...
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    api_key: str | None = None
    whisper_model: str = "small"  # faster-whisper model size
    language: str | None = None  # None = auto-detect


@dataclass
class PostSettings:
    platforms: list[str] = field(default_factory=list)
    interval_minutes: int = 60  # gap between posts to the same platform
    hashtags: list[str] = field(default_factory=list)  # always appended
    dry_run: bool = False


@dataclass
class LiveSettings:
    chunk_minutes: int = 10
    poll_seconds: int = 120


@dataclass
class Config:
    workdir: Path = Path("clipcast_data")
    clip: ClipSettings = field(default_factory=ClipSettings)
    ai: AISettings = field(default_factory=AISettings)
    post: PostSettings = field(default_factory=PostSettings)
    live: LiveSettings = field(default_factory=LiveSettings)
    platforms: dict[str, dict[str, Any]] = field(default_factory=dict)  # per-platform options

    @property
    def db_path(self) -> Path:
        return self.workdir / "clipcast.db"


def _merge(dc: Any, values: dict[str, Any]) -> None:
    for key, val in (values or {}).items():
        if hasattr(dc, key):
            setattr(dc, key, val)


def load_dotenv(path: str | Path = ".env") -> None:
    """Tiny .env loader so users don't need an extra dependency."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def load_config(path: str | Path | None = "config.yaml") -> Config:
    load_dotenv()
    cfg = Config()
    raw: dict[str, Any] = {}
    if path and Path(path).exists():
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")) or {}

    if "workdir" in raw:
        cfg.workdir = Path(raw["workdir"])
    _merge(cfg.clip, raw.get("clip", {}))
    _merge(cfg.ai, raw.get("ai", {}))
    _merge(cfg.post, raw.get("post", {}))
    _merge(cfg.live, raw.get("live", {}))
    cfg.platforms = raw.get("platforms", {}) or {}

    # Environment overrides
    cfg.ai.api_key = os.getenv("CLIPCAST_AI_API_KEY") or os.getenv("OPENAI_API_KEY") or cfg.ai.api_key
    cfg.ai.base_url = os.getenv("CLIPCAST_AI_BASE_URL", cfg.ai.base_url)
    cfg.ai.model = os.getenv("CLIPCAST_AI_MODEL", cfg.ai.model)
    if os.getenv("CLIPCAST_PLATFORMS"):
        cfg.post.platforms = [p.strip() for p in os.environ["CLIPCAST_PLATFORMS"].split(",") if p.strip()]

    cfg.workdir.mkdir(parents=True, exist_ok=True)
    return cfg
