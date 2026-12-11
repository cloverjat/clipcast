"""Pick the best moments from a transcript.

1. Build candidate windows (min..max seconds) that start and end on sentence edges.
2. Score them with an LLM if one is configured, otherwise with a simple heuristic.
3. Keep the top N windows that don't overlap.
"""
from __future__ import annotations

import re

from .angles import get_angle
from .config import AISettings, ClipSettings
from .llm import LLMUnavailable, chat_json
from .models import Highlight, Segment

CHUNK_CHARS = 40000  # transcript size sent to the AI per request


def build_windows(segments: list[Segment], min_s: float, max_s: float) -> list[Highlight]:
    windows: list[Highlight] = []
    for i, first in enumerate(segments):
        texts: list[str] = []
        for seg in segments[i:]:
            if seg.end - first.start > max_s:
                break
            texts.append(seg.text)
            dur = seg.end - first.start
            if dur >= min_s:
                windows.append(Highlight(first.start, seg.end, 0.0, " ".join(texts)))
    return windows


def heuristic_score(h: Highlight, angle: str = "any") -> float:
    text = h.text.lower()
    words = re.findall(r"[\w']+", text)
    if not words or h.duration <= 0:
        return 0.0
    pace = min(len(words) / h.duration / 3.0, 1.0)  # ~3 words/sec feels energetic
    punch = min((text.count("!") + text.count("?")) / 4.0, 1.0)
    hype = min(sum(1 for w in get_angle(angle)["keywords"] if w in text) / 4.0, 1.0)
    # Slight preference for clips around 30-45s, which tend to retain well
    length = 1.0 - min(abs(h.duration - 38) / 38, 1.0)
    return round(0.35 * pace + 0.2 * punch + 0.3 * hype + 0.15 * length, 4)


def pick_non_overlapping(cands: list[Highlight], count: int) -> list[Highlight]:
    chosen: list[Highlight] = []
    for c in sorted(cands, key=lambda h: h.score, reverse=True):
        if all(c.end <= o.start or c.start >= o.end for o in chosen):
            chosen.append(c)
        if len(chosen) >= count:
            break
    return sorted(chosen, key=lambda h: h.start)


def transcript_chunks(segments: list[Segment], max_chars: int = CHUNK_CHARS) -> list[str]:
    """Split a long transcript so every part of a long stream gets looked at."""
    chunks, cur, size = [], [], 0
    for s in segments:
        line = f"[{s.start:.1f}-{s.end:.1f}] {s.text}"
        if cur and size + len(line) > max_chars:
            chunks.append("\n".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def _llm_pick(segments: list[Segment], clip: ClipSettings, ai: AISettings) -> list[Highlight]:
    angle = get_angle(clip.angle)
    system = (
        "You are a short-form video editor. You find the moments in a long video that will "
        f"hold attention as standalone vertical clips. Look for {angle['describe']}. "
        "Each clip must make sense without extra context and start with a hook."
    )
    items: list = []
    for chunk in transcript_chunks(segments):
        user = (
            f"Pick up to {clip.count} clips, each {clip.min_seconds:.0f}-{clip.max_seconds:.0f} seconds, "
            "not overlapping. Use timestamps from the transcript. Reply with JSON only: "
            '{"clips": [{"start": 12.3, "end": 48.0, "score": 0-10, '
            '"title": "hook title, max 6 words", "reason": "why it works"}]}\n\nTranscript:\n' + chunk
        )
        data = chat_json(ai, system, user)
        items += (data.get("clips", []) if isinstance(data, dict) else data) or []
    out: list[Highlight] = []
    for it in items:
        try:
            start, end = float(it["start"]), float(it["end"])
        except (KeyError, TypeError, ValueError):
            continue
        start, end = snap_to_segments(segments, start, end)
        if end - start > clip.max_seconds:
            end = trim_to_segment_end(segments, start, start + clip.max_seconds)
        if end - start < clip.min_seconds * 0.8:
            continue
        text = " ".join(s.text for s in segments if s.start >= start - 0.01 and s.end <= end + 0.01)
        out.append(
            Highlight(start, end, _score(it.get("score")), text, str(it.get("reason") or ""), str(it.get("title") or ""))
        )
    if not out:
        raise LLMUnavailable("model returned no usable clips")
    return pick_non_overlapping(out, clip.count)


def _score(value: object, default: float = 5.0) -> float:
    """Models sometimes answer "8/10" or "high" instead of a number; don't let that crash the run."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        match = re.search(r"\d+(?:\.\d+)?", str(value or ""))
        return float(match.group()) if match else default


def trim_to_segment_end(segments: list[Segment], start: float, limit: float) -> float:
    """Latest sentence end at or before `limit`, so a too-long clip is shortened without cutting mid-word."""
    ends = [seg.end for seg in segments if start < seg.end <= limit]
    return max(ends) if ends else limit


def snap_to_segments(segments: list[Segment], start: float, end: float) -> tuple[float, float]:
    """Move start/end to the nearest sentence boundaries so clips don't cut mid-word."""
    if not segments:
        return start, end
    s = min(segments, key=lambda seg: abs(seg.start - start)).start
    e = min(segments, key=lambda seg: abs(seg.end - end)).end
    return (s, e) if e > s else (start, end)


def find_highlights(segments: list[Segment], clip: ClipSettings, ai: AISettings) -> list[Highlight]:
    if not segments:
        return []
    try:
        return _llm_pick(segments, clip, ai)
    except LLMUnavailable:
        pass
    cands = build_windows(segments, clip.min_seconds, clip.max_seconds)
    for c in cands:
        c.score = heuristic_score(c, clip.angle)
        c.reason = f"heuristic ({clip.angle})"
    picks = pick_non_overlapping(cands, clip.count)
    for p in picks:
        p.title = auto_title(p.text)
    return picks


def auto_title(text: str, max_words: int = 6) -> str:
    """Free fallback hook title: the first sentence, trimmed to a few words."""
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0]
    words = first.split()
    title = " ".join(words[:max_words])
    return (title.rstrip(",.;:") + ("..." if len(words) > max_words else "")).strip()
