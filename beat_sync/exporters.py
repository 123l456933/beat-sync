"""Export beat lists as SRT / CSV / TXT / JSON (standard library only)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from .core import estimate_bpm, format_timestamp

FORMATS = ("srt", "csv", "txt", "json")


def to_srt(beats: list[float], cue_duration: float = 0.30) -> str:
    """SRT subtitles: one cue per cut point, labelled ``卡点 N``.

    Import the .srt into your editor (剪映 / Premiere / etc.) as a subtitle
    track and the cues line up with the beats, so you can cut on them.
    Each cue lasts ``cue_duration`` seconds, or until the next beat if
    that comes sooner.
    """
    if cue_duration <= 0:
        raise ValueError("cue_duration must be > 0")
    blocks: list[str] = []
    for i, t in enumerate(beats):
        end = t + cue_duration
        if i + 1 < len(beats):
            end = min(end, beats[i + 1])
        if end <= t:  # duplicate / out-of-order guard
            end = t + 0.01
        blocks.append(
            f"{i + 1}\n"
            f"{format_timestamp(t, 'srt')} --> {format_timestamp(end, 'srt')}\n"
            f"卡点 {i + 1}\n"
        )
    return "\n".join(blocks)


def to_csv(beats: list[float]) -> str:
    """CSV with columns: index, time_seconds, timestamp."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["index", "time_seconds", "timestamp"])
    for i, t in enumerate(beats):
        writer.writerow([i + 1, f"{t:.3f}", format_timestamp(t, "clock")])
    return buf.getvalue()


def to_txt(beats: list[float]) -> str:
    """Plain list, one cut point per line: ``01  00:00.500  (0.500s)``."""
    lines = [
        f"{i + 1:02d}  {format_timestamp(t, 'clock')}  ({t:.3f}s)"
        for i, t in enumerate(beats)
    ]
    return "\n".join(lines) + ("\n" if lines else "")


def to_json(beats: list[float], source: str | None = None) -> str:
    """JSON object with the beat list plus a small summary."""
    bpm = estimate_bpm(beats)
    payload = {
        "source": source,
        "count": len(beats),
        "estimated_bpm": round(bpm, 2) if bpm is not None else None,
        "beats": [
            {
                "index": i + 1,
                "time_seconds": round(t, 3),
                "timestamp": format_timestamp(t, "clock"),
            }
            for i, t in enumerate(beats)
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render(beats: list[float], fmt: str, source: str | None = None) -> str:
    fmt = fmt.lower().lstrip(".")
    if fmt == "srt":
        return to_srt(beats)
    if fmt == "csv":
        return to_csv(beats)
    if fmt == "txt":
        return to_txt(beats)
    if fmt == "json":
        return to_json(beats, source=source)
    raise ValueError(f"unsupported format {fmt!r}; choose one of {', '.join(FORMATS)}")


def infer_format(output_path: str | Path | None, default: str = "txt") -> str:
    """Guess the export format from an output filename's extension."""
    if output_path is None:
        return default
    suffix = Path(output_path).suffix.lower().lstrip(".")
    return suffix if suffix in FORMATS else default
