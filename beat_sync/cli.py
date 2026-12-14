"""Command-line interface for beat-sync.

Examples:
    python -m beat_sync song.mp3 --format srt -o beats.srt
    python -m beat_sync song.wav --every 2 --offset 0.1
    python -m beat_sync song.wav --detector energy --format json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import apply_offset, estimate_bpm, filter_every
from .detector import DetectorUnavailable, get_detector
from .exporters import FORMATS, infer_format, render


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="beat-sync",
        description=(
            "分析音频节拍，导出卡点时间戳清单（SRT/CSV/TXT/JSON），"
            "供剪映等剪辑软件照着切画面。"
        ),
        epilog=(
            "示例：python -m beat_sync song.mp3 --format srt -o beats.srt\n"
            "      python -m beat_sync song.wav --every 2 --offset 0.1\n"
            "说明：mp3/m4a 等格式需要 librosa（pip install librosa）；"
            "WAV 文件可用内置检测器，无需安装任何依赖。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("audio", help="音频文件路径（mp3/wav/m4a/flac...）")
    parser.add_argument(
        "--format",
        choices=FORMATS,
        default=None,
        help="导出格式 srt/csv/txt/json（默认按 -o 后缀推断，否则 txt）",
    )
    parser.add_argument("-o", "--output", default=None, help="输出文件路径（默认打印到终端）")
    parser.add_argument(
        "--every",
        type=int,
        default=1,
        metavar="N",
        help="每 N 拍保留一个卡点（默认 1；4/4 拍想一小节切一次就用 4）",
    )
    parser.add_argument(
        "--offset",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="所有卡点整体偏移的秒数，可为负数（默认 0）",
    )
    parser.add_argument(
        "--detector",
        choices=("auto", "librosa", "energy"),
        default="auto",
        help="节拍检测器：auto（默认，有 librosa 用 librosa，WAV 自动兜底）/ librosa / energy（纯标准库，仅 WAV）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.every < 1:
        print("错误：--every 必须 >= 1", file=sys.stderr)
        return 2

    audio_path = Path(args.audio)
    if not audio_path.is_file():
        print(f"错误：找不到音频文件：{audio_path}", file=sys.stderr)
        return 2

    try:
        detector = get_detector(args.detector, path=audio_path)
        beats = detector.detect(audio_path)
    except DetectorUnavailable as exc:
        # Clear, actionable hint instead of a traceback.
        print(str(exc), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    # BPM describes the music itself, so estimate it before --every
    # thinning (every-2 cut points would otherwise look like half tempo).
    bpm = estimate_bpm(beats)
    beats = filter_every(beats, every=args.every)
    beats = apply_offset(beats, args.offset)

    fmt = args.format or infer_format(args.output)
    text = render(beats, fmt, source=audio_path.name)
    summary = f"检测器 {detector.name}，共 {len(beats)} 个卡点"
    if bpm is not None:
        summary += f"，估算 BPM ≈ {bpm:.1f}"
    if args.every > 1:
        summary += f"（每 {args.every} 拍一个）"

    if args.output:
        out = Path(args.output)
        out.write_text(text, encoding="utf-8")
        print(f"{summary}，已写入 {out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
        print(summary, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
