"""
Video cutter CLI tool.

Removes a specified time range (A to B) from a video by extracting
the segments before A and after B, then concatenating them using
ffmpeg's concat demuxer with stream copy (no re-encoding).

Usage:
    python -m cutter input.mp4 00:01:30 00:03:45 output.mp4
"""

import argparse
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def _get_ffmpeg_command() -> str:
    """Return 'ffmpeg.exe' on WSL, 'ffmpeg' otherwise."""
    is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
    return "ffmpeg.exe" if is_wsl else "ffmpeg"


def _convert_path_for_ffmpeg(path: str) -> str:
    """Convert WSL path to Windows path when using ffmpeg.exe."""
    is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
    if is_wsl and _get_ffmpeg_command() == "ffmpeg.exe":
        path_str = str(path)
        if path_str.startswith("/mnt/"):
            drive = path_str[5]
            rest = path_str[6:].replace("/", "\\")
            return f"{drive.upper()}:{rest}"
    return str(path)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Remove a time range from a video and output the result."
    )
    parser.add_argument("input", help="Input video file path")
    parser.add_argument("start", help="Start of cut range (HH:MM:SS or HH:MM:SS.mmm)")
    parser.add_argument("end", help="End of cut range (HH:MM:SS or HH:MM:SS.mmm)")
    parser.add_argument("output", help="Output file name (saved in same directory as input)")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose logging"
    )
    return parser.parse_args(argv)


def run_ffmpeg(cmd: list[str]) -> None:
    """Run an ffmpeg command and raise on failure."""
    logger.info("Running: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        logger.error("ffmpeg stderr:\n%s", result.stderr)
        raise RuntimeError(f"ffmpeg failed with return code {result.returncode}")


def cut_video(input_path: str, start: str, end: str, output_name: str) -> Path:
    """
    Remove the segment between *start* and *end* from the input video.

    Returns the Path of the generated output file.
    """
    input_file = Path(input_path).resolve()
    if not input_file.exists():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    output_file = input_file.parent / output_name
    ffmpeg = _get_ffmpeg_command()

    with tempfile.TemporaryDirectory() as tmpdir:
        seg1 = Path(tmpdir) / f"seg1{input_file.suffix}"
        seg2 = Path(tmpdir) / f"seg2{input_file.suffix}"
        concat_list = Path(tmpdir) / "concat.txt"

        # Segment 1: start of video → A
        run_ffmpeg([
            ffmpeg, "-y",
            "-i", _convert_path_for_ffmpeg(str(input_file)),
            "-to", start,
            "-c", "copy",
            _convert_path_for_ffmpeg(str(seg1)),
        ])

        # Segment 2: B → end of video
        run_ffmpeg([
            ffmpeg, "-y",
            "-i", _convert_path_for_ffmpeg(str(input_file)),
            "-ss", end,
            "-c", "copy",
            _convert_path_for_ffmpeg(str(seg2)),
        ])

        # Concat list file (use forward slashes to avoid ffmpeg escape issues)
        seg1_path = _convert_path_for_ffmpeg(str(seg1)).replace("\\", "/")
        seg2_path = _convert_path_for_ffmpeg(str(seg2)).replace("\\", "/")
        concat_list.write_text(
            f"file '{seg1_path}'\n"
            f"file '{seg2_path}'\n",
            encoding="utf-8",
        )

        # Concatenate
        run_ffmpeg([
            ffmpeg, "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", _convert_path_for_ffmpeg(str(concat_list)),
            "-c", "copy",
            _convert_path_for_ffmpeg(str(output_file)),
        ])

    print(f"Output: {output_file}")
    return output_file


def main(argv=None) -> None:
    args = parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    try:
        cut_video(args.input, args.start, args.end, args.output)
    except (FileNotFoundError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
