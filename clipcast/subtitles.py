"""Build animated word-by-word captions as an .ass subtitle file for FFmpeg to burn in."""
from __future__ import annotations

from .models import Segment, Word

STYLES = {
    # Big, bold, outlined — the classic short-form look
    "bold": "Style: Default,Arial Black,92,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,"
    "-1,0,0,0,100,100,0,0,1,6,2,2,60,60,520,1",
    "minimal": "Style: Default,Arial,70,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,"
    "-1,0,0,0,100,100,0,0,1,3,0,2,80,80,420,1",
}
TITLE_STYLE = (
    "Style: Title,Arial Black,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,"
    "-1,0,0,0,100,100,0,0,3,14,0,8,70,70,170,1"
)
HIGHLIGHT_COLOR = r"{\c&H00E5FF&}"  # yellow (BGR) for the word being spoken


def _ts(seconds: float) -> str:
    seconds = max(seconds, 0)
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def words_in_range(segments: list[Segment], start: float, end: float) -> list[Word]:
    words: list[Word] = []
    for seg in segments:
        if seg.end < start or seg.start > end:
            continue
        seg_words = seg.words or [Word(seg.text, seg.start, seg.end)]
        for w in seg_words:
            if w.start >= start - 0.05 and w.end <= end + 0.05:
                words.append(Word(w.text, w.start - start, w.end - start))
    return words


def build_ass(
    words: list[Word],
    width: int,
    height: int,
    style: str = "bold",
    per_line: int = 3,
    title: str = "",
    duration: float = 0.0,
) -> str:
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{STYLES.get(style, STYLES['bold'])}\n{TITLE_STYLE}\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = []
    if title:
        # Hook title in a dark box at the top for the whole clip
        events.append(f"Dialogue: 1,{_ts(0)},{_ts(max(duration, 1))},Title,,0,0,0,,{_escape(title.upper())}")
    per_line = max(per_line, 1)
    for i in range(0, len(words), per_line):
        group = words[i : i + per_line]
        for j, active in enumerate(group):
            end = group[j + 1].start if j + 1 < len(group) else active.end
            parts = []
            for k, w in enumerate(group):
                t = _escape(w.text.upper() if style == "bold" else w.text)
                parts.append(f"{HIGHLIGHT_COLOR}{t}{{\\c&HFFFFFF&}}" if k == j else t)
            # small pop-in scale on each new word
            text = r"{\fscx105\fscy105\t(0,80,\fscx100\fscy100)}" + " ".join(parts)
            events.append(f"Dialogue: 0,{_ts(active.start)},{_ts(max(end, active.start + 0.05))},Default,,0,0,0,,{text}")
    return header + "\n".join(events) + "\n"
