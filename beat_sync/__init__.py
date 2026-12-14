"""beat-sync: analyse audio beats and export cut-point timestamps.

分析音频文件的节拍点，导出卡点时间戳清单，供视频剪辑照着切画面。
"""

from .core import (
    Beat,
    apply_offset,
    bar_duration,
    beats_for_duration,
    bpm_to_interval,
    estimate_bpm,
    filter_every,
    format_timestamp,
    interval_to_bpm,
)
from .detector import (
    BeatDetector,
    DetectorUnavailable,
    EnergyEnvelopeDetector,
    LibrosaDetector,
    get_detector,
)
from .exporters import render, to_csv, to_json, to_srt, to_txt

__version__ = "0.1.0"

__all__ = [
    "Beat",
    "BeatDetector",
    "DetectorUnavailable",
    "EnergyEnvelopeDetector",
    "LibrosaDetector",
    "__version__",
    "apply_offset",
    "bar_duration",
    "beats_for_duration",
    "bpm_to_interval",
    "estimate_bpm",
    "filter_every",
    "format_timestamp",
    "get_detector",
    "interval_to_bpm",
    "render",
    "to_csv",
    "to_json",
    "to_srt",
    "to_txt",
]
