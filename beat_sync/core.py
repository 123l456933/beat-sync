"""Core helpers for beat-sync: filtering, offset and BPM maths.

Everything in this module uses only the Python standard library.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class Beat:
    """A single beat / cut point."""

    time: float  # seconds from the start of the audio
    index: int = 0  # 0-based position in the full beat list
    strength: float | None = None  # detector confidence / energy, if known

    def __post_init__(self) -> None:
        if self.time < 0:
            raise ValueError("beat time must be >= 0")


def apply_offset(beats: list[float], offset: float) -> list[float]:
    """Shift every beat by ``offset`` seconds, dropping any that go negative.

    A positive offset moves cut points later (useful when your editor's
    timeline starts a little after the audio), a negative one moves them
    earlier (useful to cut *just before* the drum hit).
    """
    shifted = [round(t + offset, 6) for t in beats]
    return [t for t in shifted if t >= 0]


def filter_every(beats: list[float], every: int = 1, start: int = 0) -> list[float]:
    """Keep one beat out of every ``every`` beats.

    ``every=1`` keeps all beats, ``every=2`` keeps beats 0, 2, 4, ...,
    ``every=4`` (in 4/4 time) keeps roughly one cut per bar.
    ``start`` shifts which beat the counting starts from.
    """
    if every < 1:
        raise ValueError("--every must be >= 1")
    if start < 0:
        raise ValueError("start must be >= 0")
    return list(beats[start::every])


def estimate_bpm(beats: list[float]) -> float | None:
    """Estimate BPM from the median interval between consecutive beats.

    Returns ``None`` when there are fewer than two beats.
    """
    if len(beats) < 2:
        return None
    intervals = [b - a for a, b in zip(beats, beats[1:]) if b > a]
    if not intervals:
        return None
    median = statistics.median(intervals)
    if median <= 0:
        return None
    return 60.0 / median


def bpm_to_interval(bpm: float) -> float:
    """Seconds per beat at ``bpm`` beats per minute."""
    if bpm <= 0:
        raise ValueError("bpm must be > 0")
    return 60.0 / bpm


def interval_to_bpm(interval_seconds: float) -> float:
    """BPM corresponding to one beat every ``interval_seconds``."""
    if interval_seconds <= 0:
        raise ValueError("interval must be > 0")
    return 60.0 / interval_seconds


def bar_duration(bpm: float, beats_per_bar: int = 4) -> float:
    """Seconds per bar, e.g. 4/4 at 120 BPM -> 2.0 seconds per bar."""
    if beats_per_bar < 1:
        raise ValueError("beats_per_bar must be >= 1")
    return bpm_to_interval(bpm) * beats_per_bar


def beats_for_duration(bpm: float, duration_seconds: float, first_beat: float = 0.0) -> list[float]:
    """Generate an idealised metronome grid (handy for tests / planning)."""
    if duration_seconds < 0:
        raise ValueError("duration must be >= 0")
    interval = bpm_to_interval(bpm)
    beats: list[float] = []
    t = first_beat
    # Guard against float drift accumulating over very long grids.
    while t <= duration_seconds + 1e-9:
        beats.append(round(t, 6))
        t += interval
    return beats


def format_timestamp(seconds: float, style: str = "srt") -> str:
    """Format ``seconds`` as a timestamp.

    Styles:
      * ``"srt"``   -> ``00:01:23,456`` (subtitle / SRT style, comma)
      * ``"clock"`` -> ``01:23.456``    (minutes:seconds.millis)
      * ``"hms"``   -> ``00:01:23.456``
    """
    if seconds < 0:
        raise ValueError("seconds must be >= 0")
    total_ms = int(round(seconds * 1000))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    if style == "srt":
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    if style == "hms":
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    if style == "clock":
        # Minutes may exceed 59 for long audio; that is intentional and
        # matches how editors display a running timecode-ish position.
        return f"{total_m:02d}:{s:02d}.{ms:03d}"
    raise ValueError(f"unknown timestamp style: {style!r}")
