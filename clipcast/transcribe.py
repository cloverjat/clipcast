"""Speech-to-text with word timestamps, using faster-whisper (free, runs locally)."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .models import Segment, Word


def transcribe(video: Path, model_size: str = "small", language: str | None = None) -> list[Segment]:
    cache = video.with_suffix(".transcript.json")
    if cache.exists():
        return load_transcript(cache)

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise SystemExit(
            "faster-whisper is not installed. Run: pip install 'clipcast[whisper]'"
        ) from exc

    model = WhisperModel(model_size, device="auto", compute_type="auto")
    raw_segments, _info = model.transcribe(
        str(video), word_timestamps=True, language=language, vad_filter=True
    )
    segments: list[Segment] = []
    for s in raw_segments:
        words = [Word(w.word.strip(), float(w.start), float(w.end)) for w in (s.words or []) if w.word.strip()]
        segments.append(Segment(s.text.strip(), float(s.start), float(s.end), words))

    cache.write_text(json.dumps([asdict(s) for s in segments]))
    return segments


def load_transcript(path: Path) -> list[Segment]:
    data = json.loads(Path(path).read_text())
    return [
        Segment(d["text"], d["start"], d["end"], [Word(**w) for w in d.get("words", [])])
        for d in data
    ]
