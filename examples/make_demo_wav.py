"""Generate a demo WAV with a steady 120 BPM pulse, no dependencies.

Usage:
    python examples/make_demo_wav.py            # writes demo.wav
    python -m beat_sync demo.wav --format srt -o beats.srt
"""

from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 22050


def main(out: str = "demo.wav", bpm: float = 120.0, seconds: float = 8.0) -> None:
    interval = 60.0 / bpm
    beats = []
    t = 0.5
    while t < seconds:
        beats.append(t)
        t += interval

    samples = [0.0] * int(seconds * SAMPLE_RATE)
    pulse_len = int(0.09 * SAMPLE_RATE)
    for beat in beats:
        start = int(beat * SAMPLE_RATE)
        for i in range(pulse_len):
            if start + i >= len(samples):
                break
            decay = math.exp(-i / (0.025 * SAMPLE_RATE))
            samples[start + i] += 0.9 * decay * math.sin(
                2 * math.pi * 150 * i / SAMPLE_RATE
            )

    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(
            b"".join(
                struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
                for v in samples
            )
        )
    print(f"wrote {out}: {bpm:.0f} BPM, beats at {', '.join(f'{b:.1f}s' for b in beats)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo.wav")
    _ = Path  # keep linters quiet about the convenience import
