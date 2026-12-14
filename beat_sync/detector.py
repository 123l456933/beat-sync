"""Pluggable beat detectors.

Two implementations ship with beat-sync:

* :class:`LibrosaDetector` -- the accurate one. Uses `librosa
  <https://librosa.org>`_ (an *optional* dependency) and therefore
  understands mp3 / m4a / flac / wav and real, messy music.
* :class:`EnergyEnvelopeDetector` -- the zero-dependency fallback.
  Pure standard library (``wave`` + energy-envelope peak picking).
  It only reads uncompressed PCM WAV files, but it genuinely works
  with no installation at all, which makes it perfect for a quick
  check, for CI, and for clean drum / click tracks.

Both expose the same tiny interface::

    detector.detect("song.wav") -> list[float]   # beat times in seconds

so you can drop in your own detector (aubio, madmom, a cloud API, ...)
by implementing :class:`BeatDetector`.
"""

from __future__ import annotations

import math
import statistics
import struct
import wave
from pathlib import Path
from typing import Protocol, runtime_checkable

LIBROSA_INSTALL_HINT = (
    "需要 librosa 才能分析这种音频文件，但当前环境没有安装它。\n"
    "安装方法（任选其一）：\n"
    "  pip install librosa\n"
    "  pip install 'beat-sync[librosa]'\n"
    "或者先把音频转成 WAV，再用内置的纯标准库检测器（无需安装任何东西）：\n"
    "  python -m beat_sync song.wav --detector energy --format srt -o beats.srt\n"
    "(librosa is not installed; run `pip install librosa`, or convert the "
    "audio to WAV and use --detector energy.)"
)


class DetectorUnavailable(RuntimeError):
    """Raised when a detector cannot run (e.g. librosa is missing)."""


@runtime_checkable
class BeatDetector(Protocol):
    """Interface every detector implements."""

    name: str

    def detect(self, path: str | Path) -> list[float]:
        """Return beat times in seconds, sorted ascending."""
        ...


# ---------------------------------------------------------------------------
# librosa detector (optional dependency)
# ---------------------------------------------------------------------------

class LibrosaDetector:
    """Beat tracking via librosa. Supports mp3/m4a/flac/wav/..."""

    name = "librosa"

    def detect(self, path: str | Path) -> list[float]:
        try:
            import librosa  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DetectorUnavailable(LIBROSA_INSTALL_HINT) from exc

        audio_path = Path(path)
        if not audio_path.is_file():
            raise FileNotFoundError(f"找不到音频文件：{audio_path}")
        y, sr = librosa.load(str(audio_path), sr=None, mono=True)
        _tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        times = librosa.frames_to_time(beat_frames, sr=sr)
        return [round(float(t), 6) for t in times]


# ---------------------------------------------------------------------------
# Pure-standard-library energy-envelope detector (WAV only)
# ---------------------------------------------------------------------------

def _read_wav_mono(path: Path) -> tuple[list[float], int]:
    """Read a PCM WAV file and return (mono samples in [-1, 1], sample_rate).

    Supports 8/16/24/32-bit PCM, any channel count (channels are averaged).
    """
    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except (wave.Error, EOFError) as exc:
        raise DetectorUnavailable(
            f"内置检测器只能读取未压缩的 PCM WAV 文件，无法解析 {path.name}。\n"
            "请把音频转成 WAV 后重试，或安装 librosa 分析 mp3/m4a 等格式："
            "pip install librosa"
        ) from exc

    if sampwidth == 1:  # 8-bit PCM is unsigned
        values = [(b - 128) / 128.0 for b in raw]
    elif sampwidth == 2:
        count = len(raw) // 2
        values = [v / 32768.0 for v in struct.unpack(f"<{count}h", raw[: count * 2])]
    elif sampwidth == 3:
        values = []
        for i in range(0, len(raw) - 2, 3):
            v = raw[i] | (raw[i + 1] << 8) | (raw[i + 2] << 16)
            if v & 0x800000:  # sign-extend 24-bit
                v -= 0x1000000
            values.append(v / 8388608.0)
    elif sampwidth == 4:
        count = len(raw) // 4
        values = [v / 2147483648.0 for v in struct.unpack(f"<{count}i", raw[: count * 4])]
    else:
        raise DetectorUnavailable(f"不支持的 WAV 采样位宽：{sampwidth * 8} bit")

    if channels > 1:
        mono = [
            sum(values[i : i + channels]) / channels
            for i in range(0, len(values) - channels + 1, channels)
        ]
    else:
        mono = values
    return mono, sample_rate


class EnergyEnvelopeDetector:
    """Simple onset detector: energy envelope + peak picking.

    How it works, in plain words: slide a tiny window over the audio and
    measure how loud each slice is; a drum hit makes the loudness jump
    suddenly, so we look for sudden *increases* (the onset envelope) and
    keep the strongest peaks that are at least ``min_interval`` seconds
    apart. It is not as smart as librosa on dense real-world mixes, but
    on clear beats it is fast, dependency-free and predictable.
    """

    name = "energy"

    def __init__(
        self,
        min_interval: float = 0.25,  # 0.25s apart == at most 240 BPM
        frame_size: int = 1024,
        hop_size: int = 256,
        threshold_factor: float = 0.5,
    ) -> None:
        if min_interval <= 0:
            raise ValueError("min_interval must be > 0")
        self.min_interval = min_interval
        self.frame_size = frame_size
        self.hop_size = hop_size
        self.threshold_factor = threshold_factor

    def detect(self, path: str | Path) -> list[float]:
        audio_path = Path(path)
        if not audio_path.is_file():
            raise FileNotFoundError(f"找不到音频文件：{audio_path}")
        samples, sample_rate = _read_wav_mono(audio_path)
        if not samples or sample_rate <= 0:
            return []

        # 1. Energy (RMS) envelope, one value per hop.
        energies: list[float] = []
        frame = self.frame_size
        hop = self.hop_size
        for start in range(0, max(1, len(samples) - frame + 1), hop):
            chunk = samples[start : start + frame]
            if not chunk:
                break
            energies.append(math.sqrt(sum(v * v for v in chunk) / len(chunk)))

        if len(energies) < 2:
            return []

        # 2. Onset envelope: only sudden increases count.
        onset = [0.0] + [
            max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))
        ]
        # A beat right at the very start has no "before"; count its energy.
        onset[0] = energies[0]

        peak = max(onset)
        if peak <= 0:
            return []  # silence
        mean = statistics.fmean(onset)
        stdev = statistics.pstdev(onset) if len(onset) > 1 else 0.0
        # Adaptive threshold, but never so high that a clean, sparse click
        # track (mostly silence, huge spikes) loses its beats.
        threshold = min(mean + self.threshold_factor * stdev, peak * 0.25)
        threshold = max(threshold, peak * 0.08)

        # 3. Local maxima above the threshold.
        candidates: list[tuple[float, int]] = []  # (strength, frame index)
        for i, value in enumerate(onset):
            if value < threshold:
                continue
            left = onset[i - 1] if i > 0 else 0.0
            right = onset[i + 1] if i + 1 < len(onset) else 0.0
            if value >= left and value >= right:
                candidates.append((value, i))

        # 4. Greedy selection, strongest first, honouring min_interval.
        min_hops = max(1, int(round(self.min_interval * sample_rate / hop)))
        chosen: list[int] = []
        for _strength, idx in sorted(candidates, reverse=True):
            if all(abs(idx - other) >= min_hops for other in chosen):
                chosen.append(idx)

        # 5. Refine each peak to sample accuracy: the analysis window
        #    "sees" a hit slightly before it starts, so walk the raw
        #    samples in/after the peak window and take the first sample
        #    that rises above 30% of the local peak amplitude.
        times: list[float] = []
        for idx in sorted(chosen):
            start = idx * hop
            end = min(len(samples), start + frame + hop * 4)
            window = samples[start:end]
            if not window:
                times.append(round(start / sample_rate, 6))
                continue
            local_peak = max(abs(v) for v in window)
            threshold_amp = local_peak * 0.3
            refined = start
            for offset, value in enumerate(window):
                if abs(value) >= threshold_amp:
                    refined = start + offset
                    break
            times.append(round(refined / sample_rate, 6))
        return times


# ---------------------------------------------------------------------------
# Selection helper used by the CLI
# ---------------------------------------------------------------------------

def get_detector(name: str = "auto", path: str | Path | None = None) -> BeatDetector:
    """Pick a detector by name.

    ``auto`` prefers librosa when it is installed; otherwise it falls
    back to the energy detector for WAV files, and explains how to
    install librosa for anything else (instead of crashing).
    """
    name = name.lower()
    if name == "energy":
        return EnergyEnvelopeDetector()
    if name == "librosa":
        return LibrosaDetector()
    if name == "auto":
        try:
            import librosa  # noqa: F401  # type: ignore[import-not-found]
        except ImportError:
            if path is not None and Path(path).suffix.lower() == ".wav":
                return EnergyEnvelopeDetector()
            raise DetectorUnavailable(LIBROSA_INSTALL_HINT) from None
        return LibrosaDetector()
    raise ValueError(f"unknown detector {name!r}; choose auto, librosa or energy")
