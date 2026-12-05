"""Plain data types passed between pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Segment:
    """One transcribed sentence/phrase with word-level timing."""

    text: str
    start: float
    end: float
    words: list[Word] = field(default_factory=list)


@dataclass
class Highlight:
    start: float
    end: float
    score: float
    text: str
    reason: str = ""
    title: str = ""

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Clip:
    path: Path
    highlight: Highlight
    source_title: str = ""
    source_url: str = ""
    captions: dict[str, str] = field(default_factory=dict)  # platform -> caption text
