"""
Command utilities for splitter core.
Handles platform-specific command generation.
"""

import os
import logging
import shutil
import subprocess
from typing import List, Tuple

logger = logging.getLogger(__name__)


def get_ffmpeg_command() -> str:
    """
    Get the appropriate ffmpeg command for the current platform.
    
    Returns:
        str: 'ffmpeg.exe' on WSL, 'ffmpeg' otherwise
    """
    is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
    return "ffmpeg.exe" if is_wsl else "ffmpeg"


def resolve_ffmpeg_executable(command: str | None = None) -> str:
    """Resolve the actual ffmpeg executable path when available."""
    selected = command or get_ffmpeg_command()
    resolved = shutil.which(selected)
    if resolved:
        return resolved

    if selected == "ffmpeg.exe":
        common_wsl_path = "/mnt/c/ffmpeg/bin/ffmpeg.exe"
        if os.path.exists(common_wsl_path):
            return common_wsl_path

    fallback = shutil.which("ffmpeg")
    if fallback:
        return fallback

    return selected


def convert_runtime_path_for_ffmpeg(path: str, command: str | None = None) -> str:
    """Convert paths for the actual ffmpeg executable used at runtime."""
    selected = command or get_ffmpeg_command()
    path_str = str(path)

    if selected.endswith(".exe") and os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop"):
        try:
            return subprocess.check_output(
                ["wslpath", "-w", path_str],
                text=True,
            ).strip()
        except Exception:
            logger.warning("wslpath conversion failed for %s; falling back", path_str)

    return convert_path_for_ffmpeg(path_str)


def convert_path_for_ffmpeg(path: str) -> str:
    """
    Convert path to appropriate format for ffmpeg command.
    On WSL, converts to Windows path format for ffmpeg.exe.
    
    Args:
        path: Path to convert
        
    Returns:
        str: Converted path
    """
    is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
    
    if is_wsl and get_ffmpeg_command() == "ffmpeg.exe":
        # Convert /mnt/d/... to D:\...
        path_str = str(path)
        if path_str.startswith("/mnt/"):
            drive = path_str[5]
            converted_suffix = path_str[6:].replace("/", "\\\\")
            windows_path = f"{drive.upper()}:{converted_suffix}"
            logger.debug(f"Converted WSL path: {path_str} -> {windows_path}")
            return windows_path
    
    return str(path)


def build_split_command(
    input_path: str,
    output_path: str,
    start_time: float,
    end_time: float
) -> List[str]:
    """
    Build ffmpeg command for splitting media file.
    
    Args:
        input_path: Input file path
        output_path: Output file path
        start_time: Start time in seconds
        end_time: End time in seconds
        
    Returns:
        List[str]: Command arguments
    """
    ffmpeg_cmd = get_ffmpeg_command()
    
    # Convert paths if needed
    input_path = convert_path_for_ffmpeg(input_path)
    output_path = convert_path_for_ffmpeg(output_path)
    
    return [
        ffmpeg_cmd,
        "-y",  # overwrite output file if it exists
        "-i", input_path,  # input file
        "-ss", str(start_time),  # start time
        "-to", str(end_time),  # end time
        "-c", "copy",  # copy codec
        output_path  # output file
    ]


def build_metadata_command(
    input_path: str,
    output_path: str,
    start_time: float,
    end_time: float,
    metadata: dict
) -> List[str]:
    """
    Build ffmpeg command with metadata for audio files.
    
    Args:
        input_path: Input file path
        output_path: Output file path
        start_time: Start time in seconds
        end_time: End time in seconds
        metadata: Dictionary of metadata tags
        
    Returns:
        List[str]: Command arguments
    """
    cmd = build_split_command(input_path, output_path, start_time, end_time)
    
    # Remove the output path temporarily
    output_path = cmd.pop()
    
    # Add metadata options
    for key, value in metadata.items():
        if value:
            cmd.extend(["-metadata", f"{key}={value}"])
    
    # Add output path back
    cmd.append(output_path)
    
    return cmd
