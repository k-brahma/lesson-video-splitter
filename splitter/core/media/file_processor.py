"""
File processing functions for splitter application.
"""

import os
import time
import logging
import subprocess
from pathlib import Path
from typing import List, Tuple, Optional
from concurrent.futures import ThreadPoolExecutor

from ..data.csv_handler import get_split_info_list, get_audio_split_info_list
from .commands import build_split_command

logger = logging.getLogger(__name__)


def split_media_file(input_path: str, output_path: str, start_time: float, end_time: float) -> bool:
    """
    Split media file using ffmpeg.
    
    Args:
        input_path: Path to input media file
        output_path: Path to output media file
        start_time: Start time in seconds
        end_time: End time in seconds
    
    Returns:
        True if successful, False otherwise
    """
    try:
        cmd = build_split_command(input_path, output_path, start_time, end_time)
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            logger.error(f"ffmpeg error: {result.stderr}")
            return False
            
        return True
        
    except Exception as e:
        logger.error(f"Error splitting file: {e}")
        return False


def process_files(
    file_name_stem: str,
    input_dir: str = "data",
    output_dir: Optional[str] = None,
    selected_file_path: Optional[str] = None,
    thumbnail_interval: int = 10,
    overwrite_thumbnails: bool = False,
    max_workers: int = 8,
    update_track_numbers: bool = False,
    artist: str = "",
    album: str = "",
    album_artist: str = "",
    composer: str = "",
    genre: str = "",
    year: str = "",
    comment: str = "",
    generate_thumbnails: bool = True
):
    """
    Process media files (split based on CSV data).
    
    Args:
        file_name_stem: Filename without extension
        input_dir: Input directory path
        output_dir: Output directory path (defaults to input_dir/results)
        selected_file_path: Explicitly selected media file path to process
        thumbnail_interval: Interval for thumbnail generation in seconds
        overwrite_thumbnails: Whether to overwrite existing thumbnails
        max_workers: Maximum number of worker threads
        update_track_numbers: Whether to update track numbers (audio only)
        artist: Artist metadata
        album: Album metadata
        album_artist: Album artist metadata
        composer: Composer metadata
        genre: Genre metadata
        year: Year metadata
        comment: Comment metadata
        generate_thumbnails: Whether to generate thumbnails (video only)
    """
    # Import here to avoid circular dependency
    from .processor import process_mp4_files, process_mp3_files
    
    data_dir = Path(input_dir)
    if selected_file_path:
        file_path = Path(selected_file_path)
    else:
        file_path = get_file_path(file_name_stem, data_dir)
    csv_path = data_dir / f"{file_name_stem}.csv"
    file_type = file_path.suffix[1:]  # Remove the leading dot
    
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    
    split_info_list = get_split_info_list(str(csv_path))
    audio_split_info_list = get_audio_split_info_list(str(csv_path))
    
    # Set output directory
    if output_dir is None:
        output_dir = data_dir / "results"
    else:
        output_dir = Path(output_dir)
    
    # Create output directory
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if file_type == "mp4":
        # Control thumbnail generation
        actual_thumbnail_interval = thumbnail_interval if generate_thumbnails else 0
        process_mp4_files(
            split_info_list=split_info_list,
            base_video_path=str(file_path),
            output_dir=output_dir,
            thumbnail_interval=actual_thumbnail_interval,
            overwrite_thumbnails=overwrite_thumbnails,
            max_workers=max_workers,
        )
        if not generate_thumbnails:
            logger.info("Skipping thumbnail generation.")
    elif file_type in ["mp3", "m4a"]:
        process_mp3_files(
            split_info_list=audio_split_info_list,
            base_audio_path=str(file_path),
            output_dir=output_dir,
            max_workers=max_workers,
            update_track_numbers=update_track_numbers,
            artist=artist,
            album=album,
            album_artist=album_artist,
            composer=composer,
            genre=genre,
            year=year,
            comment=comment,
        )
    else:
        raise ValueError(f"Unsupported file type: {file_type}")


def get_file_path(file_name_prefix: str, input_dir: Path) -> Path:
    """
    Get file path by searching for files with given prefix.
    
    Args:
        file_name_prefix: File name prefix
        input_dir: Directory to search in
    
    Returns:
        Path to found file
        
    Raises:
        FileNotFoundError: If no matching file found
    """
    for ext in [".mp4", ".mp3", ".m4a"]:
        file_path = input_dir / f"{file_name_prefix}{ext}"
        if file_path.exists():
            return file_path
    
    raise FileNotFoundError(
        f"No mp4, mp3, or m4a file found with prefix: {file_name_prefix} in {input_dir}"
    )


def process_media_files_parallel(
    split_info_list: List[Tuple[str, int]],
    base_media_path: str,
    output_dir: Path,
    max_workers: int = 8,
    process_func=None,
    **kwargs
) -> List[bool]:
    """
    Process media files in parallel.
    
    Args:
        split_info_list: List of (filename, end_time) tuples
        base_media_path: Path to base media file
        output_dir: Output directory
        max_workers: Maximum number of worker threads
        process_func: Function to process each file (defaults to split_media_file)
        **kwargs: Additional arguments for process_func
    
    Returns:
        List of success/failure results
    """
    start_time = time.monotonic()
    
    # Determine optimal number of workers
    optimal_workers = min(max_workers, max(1, len(split_info_list)))
    
    if process_func is None:
        process_func = split_media_file
    
    results = []
    
    with ThreadPoolExecutor(max_workers=optimal_workers) as executor:
        futures = []
        start_time_pos = 0
        
        for i, (filename, end_time) in enumerate(split_info_list, start=1):
            output_file = output_dir / f"{filename}{Path(base_media_path).suffix}"
            
            logger.info(
                f"Processing {i}/{len(split_info_list)}: {filename}, "
                f"{start_time_pos}s → {end_time}s"
            )
            
            future = executor.submit(
                process_func,
                base_media_path,
                str(output_file),
                start_time_pos,
                end_time,
                **kwargs
            )
            futures.append(future)
            start_time_pos = end_time
        
        # Collect results
        for i, future in enumerate(futures):
            try:
                result = future.result()
                results.append(result)
                logger.info(f"Completed {i+1}/{len(split_info_list)}")
            except Exception as e:
                logger.error(f"Error processing {i+1}/{len(split_info_list)}: {e}")
                results.append(False)
    
    end_time = time.monotonic()
    total_time = end_time - start_time
    
    logger.info(f"All processing completed. Total time: {total_time:.2f}s")
    logger.info(f"Workers used: {optimal_workers}")
    logger.info(f"Success: {results.count(True)}/{len(results)}")
    
    return results