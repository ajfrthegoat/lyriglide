"""Parsing helpers for LRC synced lyrics and plain lyrics.

The parser is intentionally dependency-free and pure so it can be unit-tested
without a player, network, or Qt event loop.  It handles the variants LRCLIB
returns in practice: ``[mm:ss.xx]`` and ``[mm:ss.xxx]`` timestamps, optional
fractions, several timestamps on one line, metadata tags, CRLF, a UTF-8 BOM,
unsorted input, inline enhanced-LRC word tags, and blank lines.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "LyricLine",
    "format_timestamp",
    "parse_lrc",
    "split_plain_lyrics",
]

# One leading LRC time tag: [mm:ss], [mm:ss.xx], [mm:ss.xxx], or with a colon
# before the fraction (a variant emitted by some editors).
_LRC_TIME_TAG_RE = re.compile(r"\[(\d+):([0-5]\d)(?:[.:](\d{1,3}))?\]")

# Enhanced LRC word tags such as <00:12.34>.  They are not line timestamps and
# should not be shown as lyric text.
_WORD_TAG_RE = re.compile(r"<\d+:[0-5]\d(?:[.:]\d{1,3})?>")


@dataclass(frozen=True, slots=True)
class LyricLine:
    """One timed lyric line."""

    time: float
    text: str


def _fraction_to_milliseconds(fraction: str | None) -> int:
    if not fraction:
        return 0
    # ".5" means 500 ms, ".05" means 50 ms, ".005" means 5 ms.
    return int(fraction.ljust(3, "0"))


def _line_timestamps(line: str) -> tuple[list[float], int]:
    """Return all leading timestamps on a line and the end position of tags."""

    timestamps: list[float] = []
    position = 0

    while True:
        # Whitespace is allowed between consecutive tags: "[00:10.00] [00:20.00]".
        while position < len(line) and line[position].isspace():
            position += 1
        match = _LRC_TIME_TAG_RE.match(line, position)
        if match is None:
            break

        minutes = int(match.group(1))
        seconds = int(match.group(2))
        milliseconds = _fraction_to_milliseconds(match.group(3))
        timestamps.append(minutes * 60 + seconds + milliseconds / 1000.0)
        position = match.end()

    return timestamps, position


def parse_lrc(synced_lyrics: str | None) -> list[LyricLine]:
    """Parse synced LRC text into lines sorted by timestamp.

    Lines without a leading timestamp (including ``[ar:...]``, ``[ti:...]``
    and ``[offset:...]`` metadata tags) and lines whose text is empty after
    the tags are ignored.  A line with several timestamps produces one
    :class:`LyricLine` per timestamp.
    """

    if not synced_lyrics:
        return []

    ordered: list[tuple[float, int, LyricLine]] = []

    for input_order, raw_line in enumerate(synced_lyrics.splitlines()):
        line = raw_line.lstrip("\ufeff").strip()
        if not line:
            continue

        timestamps, body_start = _line_timestamps(line)
        if not timestamps:
            continue

        body = _WORD_TAG_RE.sub("", line[body_start:]).strip()
        if not body:
            continue

        for timestamp in timestamps:
            ordered.append((timestamp, input_order, LyricLine(timestamp, body)))

    # Sort by time; keep the original order for duplicate timestamps.
    ordered.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in ordered]


def split_plain_lyrics(plain_lyrics: str | None) -> list[str]:
    """Split plain lyrics into non-empty, trimmed lines."""

    if not plain_lyrics:
        return []

    text = plain_lyrics.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.lstrip("\ufeff").strip()
        if line:
            lines.append(line)
    return lines


def format_timestamp(seconds: float, *, centiseconds: bool = True) -> str:
    """Format seconds as an LRC-style timestamp without brackets.

    ``format_timestamp(12.98)`` returns ``"00:12.98"``.  Minutes keep counting
    past 60 (for example ``"75:03.50"``), matching LRC conventions.
    """

    value = max(0.0, float(seconds))
    if centiseconds:
        # The tiny epsilon counters binary floating-point values such as
        # 62.345 * 100 == 6234.499999..., which should still round to .35.
        total_units = int(round(value * 100 + 1e-9))
        units_per_second = 100
    else:
        total_units = int(value)
        units_per_second = 1

    total_seconds, fraction = divmod(total_units, units_per_second)
    minutes, whole_seconds = divmod(total_seconds, 60)
    if centiseconds:
        return f"{minutes:02d}:{whole_seconds:02d}.{fraction:02d}"
    return f"{minutes:02d}:{whole_seconds:02d}"
