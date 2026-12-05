"""Poster plugin interface.

To add a new platform:
  1. Create clipcast/posters/<name>.py with a class that subclasses Poster.
  2. Register it in REGISTRY in clipcast/posters/__init__.py.
  3. Document its env vars in .env.example and the README.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class PosterError(RuntimeError):
    pass


@dataclass
class PostResult:
    platform: str
    ok: bool
    url: str = ""
    post_id: str = ""
    error: str = ""


class Poster(ABC):
    name: str = "base"
    #: env vars that must be set for this poster to work
    required_env: tuple[str, ...] = ()
    #: if set, this platform is turned off and this message explains why
    blocked: str = ""

    def __init__(self, options: dict[str, Any] | None = None):
        self.options = options or {}

    def missing_env(self) -> list[str]:
        return [k for k in self.required_env if not os.getenv(k)]

    def check(self) -> None:
        if self.blocked:
            raise PosterError(f"{self.name}: {self.blocked}")
        missing = self.missing_env()
        if missing:
            raise PosterError(f"{self.name}: missing env vars {', '.join(missing)}")

    @abstractmethod
    def post(self, video: Path, caption: str) -> PostResult:
        """Upload `video` with `caption`. Must raise PosterError on failure."""
