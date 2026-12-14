"""Tests for beat-sync.

The audio used here is synthesised in code (a WAV with regular drum-like
pulses), so the whole suite runs with the standard library only -- no
librosa, no sample files, no network.
"""

from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from beat_sync.cli import main as cli_main
from beat_sync.core import (
    apply_offset,
    bar_duration,
    beats_for_duration,
    bpm_to_interval,
    estimate_bpm,
    filter_every,
    format_timestamp,
    interval_to_bpm,
)
from beat_sync.detector import (
    DetectorUnavailable,
    EnergyEnvelopeDetector,
    LibrosaDetector,
    get_detector,
)
from beat_sync.exporters import infer_format, render, to_csv, to_json, to_srt, to_txt

SAMPLE_RATE = 22050
TRUE_BEATS = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]  # 120 BPM, first beat at 0.5s


def make_pulse_wav(path: Path, beats=TRUE_BEATS, duration=4.0, channels=1) -> Path:
    """Write a WAV containing a short decaying sine 'kick' at each beat."""
    n_samples = int(duration * SAMPLE_RATE)
    samples = [0.0] * n_samples
    pulse_len = int(0.09 * SAMPLE_RATE)
    for beat in beats:
        start = int(beat * SAMPLE_RATE)
        for i in range(pulse_len):
            pos = start + i
            if pos >= n_samples:
                break
            decay = math.exp(-i / (0.025 * SAMPLE_RATE))
            samples[pos] += 0.9 * decay * math.sin(2 * math.pi * 150 * i / SAMPLE_RATE)

    frames = bytearray()
    for value in samples:
        clamped = max(-1.0, min(1.0, value))
        packed = struct.pack("<h", int(clamped * 32767))
        frames += packed * channels
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(frames))
    return path


def make_silent_wav(path: Path, duration=1.0) -> Path:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"\x00\x00" * int(duration * SAMPLE_RATE))
    return path


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_energy_detector_finds_synthetic_beats(self):
        wav = make_pulse_wav(self.dir / "click.wav")
        detected = EnergyEnvelopeDetector().detect(wav)
        self.assertEqual(
            len(detected), len(TRUE_BEATS),
            f"expected {len(TRUE_BEATS)} beats, got {detected}",
        )
        for got, expected in zip(detected, TRUE_BEATS):
            self.assertAlmostEqual(got, expected, delta=0.08)

    def test_energy_detector_handles_stereo(self):
        wav = make_pulse_wav(self.dir / "stereo.wav", channels=2)
        detected = EnergyEnvelopeDetector().detect(wav)
        self.assertEqual(len(detected), len(TRUE_BEATS))
        for got, expected in zip(detected, TRUE_BEATS):
            self.assertAlmostEqual(got, expected, delta=0.08)

    def test_energy_detector_silence_returns_empty(self):
        wav = make_silent_wav(self.dir / "silent.wav")
        self.assertEqual(EnergyEnvelopeDetector().detect(wav), [])

    def test_energy_detector_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            EnergyEnvelopeDetector().detect(self.dir / "nope.wav")

    def test_energy_detector_rejects_non_wav_with_hint(self):
        fake = self.dir / "song.mp3"
        fake.write_bytes(b"not really an mp3")
        with self.assertRaises(DetectorUnavailable) as ctx:
            EnergyEnvelopeDetector().detect(fake)
        self.assertIn("librosa", str(ctx.exception))

    def test_librosa_missing_gives_install_hint_not_crash(self):
        # Force `import librosa` to fail even if it happens to be installed.
        with mock.patch.dict(sys.modules, {"librosa": None}):
            with self.assertRaises(DetectorUnavailable) as ctx:
                LibrosaDetector().detect(self.dir / "song.mp3")
        self.assertIn("pip install librosa", str(ctx.exception))

    def test_auto_detector_falls_back_to_energy_for_wav(self):
        with mock.patch.dict(sys.modules, {"librosa": None}):
            detector = get_detector("auto", path=self.dir / "song.wav")
        self.assertEqual(detector.name, "energy")

    def test_auto_detector_explains_librosa_for_mp3(self):
        with mock.patch.dict(sys.modules, {"librosa": None}):
            with self.assertRaises(DetectorUnavailable) as ctx:
                get_detector("auto", path=self.dir / "song.mp3")
        self.assertIn("pip install librosa", str(ctx.exception))


class CoreTests(unittest.TestCase):
    def test_filter_every(self):
        beats = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
        self.assertEqual(filter_every(beats, 1), beats)
        self.assertEqual(filter_every(beats, 2), [0.0, 1.0, 2.0])
        self.assertEqual(filter_every(beats, 4), [0.0, 2.0])
        self.assertEqual(filter_every(beats, 2, start=1), [0.5, 1.5, 2.5])
        with self.assertRaises(ValueError):
            filter_every(beats, 0)

    def test_apply_offset(self):
        self.assertEqual(apply_offset([0.5, 1.0], 0.1), [0.6, 1.1])
        self.assertEqual(apply_offset([0.05, 1.0], -0.1), [0.9])  # negative dropped

    def test_bpm_maths(self):
        self.assertAlmostEqual(estimate_bpm([0.5, 1.0, 1.5, 2.0]), 120.0)
        self.assertIsNone(estimate_bpm([0.5]))
        self.assertAlmostEqual(bpm_to_interval(120), 0.5)
        self.assertAlmostEqual(interval_to_bpm(0.5), 120.0)
        self.assertAlmostEqual(bar_duration(120, beats_per_bar=4), 2.0)
        self.assertAlmostEqual(bar_duration(90, beats_per_bar=3), 2.0)
        self.assertEqual(beats_for_duration(120, 2.0, first_beat=0.5),
                         [0.5, 1.0, 1.5, 2.0])

    def test_format_timestamp(self):
        self.assertEqual(format_timestamp(0.5, "srt"), "00:00:00,500")
        self.assertEqual(format_timestamp(83.456, "srt"), "00:01:23,456")
        self.assertEqual(format_timestamp(83.456, "clock"), "01:23.456")
        self.assertEqual(format_timestamp(3661.0, "hms"), "01:01:01.000")
        with self.assertRaises(ValueError):
            format_timestamp(-1)


class ExporterTests(unittest.TestCase):
    BEATS = [0.5, 1.0, 1.5]

    def test_srt(self):
        srt = to_srt(self.BEATS)
        self.assertIn("1\n00:00:00,500 --> 00:00:00,800\n卡点 1", srt)
        self.assertIn("00:00:01,500 --> 00:00:01,800", srt)
        self.assertEqual(srt.count("-->"), 3)

    def test_csv(self):
        lines = to_csv(self.BEATS).strip().splitlines()
        self.assertEqual(lines[0], "index,time_seconds,timestamp")
        self.assertEqual(lines[1], "1,0.500,00:00.500")
        self.assertEqual(len(lines), 4)

    def test_txt(self):
        lines = to_txt(self.BEATS).strip().splitlines()
        self.assertEqual(lines[0], "01  00:00.500  (0.500s)")
        self.assertEqual(len(lines), 3)

    def test_json(self):
        payload = json.loads(to_json(self.BEATS, source="song.wav"))
        self.assertEqual(payload["source"], "song.wav")
        self.assertEqual(payload["count"], 3)
        self.assertAlmostEqual(payload["estimated_bpm"], 120.0)
        self.assertEqual(payload["beats"][1]["time_seconds"], 1.0)

    def test_render_and_infer_format(self):
        self.assertIn("-->", render(self.BEATS, "srt"))
        with self.assertRaises(ValueError):
            render(self.BEATS, "xml")
        self.assertEqual(infer_format("beats.srt"), "srt")
        self.assertEqual(infer_format("beats.unknown"), "txt")
        self.assertEqual(infer_format(None), "txt")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.wav = make_pulse_wav(self.dir / "click.wav")

    def tearDown(self):
        self.tmp.cleanup()

    def test_cli_writes_srt_with_every_and_offset(self):
        out = self.dir / "beats.srt"
        code = cli_main([str(self.wav), "--format", "srt", "-o", str(out),
                         "--every", "2", "--offset", "0.1"])
        self.assertEqual(code, 0)
        text = out.read_text(encoding="utf-8")
        # 7 beats, every 2 -> 4 cut points; first at ~0.5+0.1=0.6s.
        self.assertEqual(text.count("-->"), 4)
        self.assertIn("00:00:00,60", text)

    def test_cli_infers_format_from_output_extension(self):
        out = self.dir / "beats.json"
        code = cli_main([str(self.wav), "-o", str(out)])
        self.assertEqual(code, 0)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["count"], len(TRUE_BEATS))

    def test_cli_missing_file_returns_error_code(self):
        self.assertEqual(cli_main([str(self.dir / "nope.wav")]), 2)

    def test_cli_mp3_without_librosa_is_friendly_error(self):
        fake = self.dir / "song.mp3"
        fake.write_bytes(b"fake")
        with mock.patch.dict(sys.modules, {"librosa": None}):
            self.assertEqual(cli_main([str(fake)]), 2)


if __name__ == "__main__":
    unittest.main()
