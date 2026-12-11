"""
Thumbnail generation functionality for video files.
"""

import os
import logging
from pathlib import Path
from typing import Optional

import cv2

logger = logging.getLogger(__name__)


def generate_thumbnails(
    video_path: str,
    output_dir: Path,
    base_name: str,
    interval: int = 5,
    overwrite: bool = False
) -> int:
    """
    Generate thumbnail images from video file.
    
    Args:
        video_path: Path to video file
        output_dir: Directory to save thumbnails
        base_name: Base name for thumbnail files
        interval: Interval between thumbnails in seconds
        overwrite: Whether to overwrite existing thumbnails
    
    Returns:
        Number of thumbnails generated
    """
    if interval <= 0:
        logger.info("Thumbnail interval is 0 or negative, skipping generation")
        return 0
    
    try:
        # Create output directory
        thumbnail_dir = output_dir / base_name / "candidates"
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Saving thumbnails to: {thumbnail_dir}")
        
        # Open video file
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"Failed to open video file: {video_path}")
            return 0
        
        # Get video properties
        fps = cap.get(cv2.CAP_PROP_FPS)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        
        if fps <= 0:
            logger.error(f"Invalid FPS value: {fps}")
            cap.release()
            return 0
        
        logger.info(
            f"Video info - FPS: {fps}, Total frames: {total_frames}, "
            f"Thumbnail interval: {interval} seconds"
        )
        
        # Calculate frame interval
        frame_interval = int(fps * interval)
        if frame_interval <= 0:
            logger.error(f"Frame interval too small: {frame_interval}")
            cap.release()
            return 0
        
        # Generate thumbnails
        generated_count = 0
        frame_digits = len(str(total_frames))
        
        for i in range(0, total_frames, frame_interval):
            output_path = thumbnail_dir / f"{base_name}_{i:0{frame_digits}d}.png"
            
            # Skip if file exists and overwrite is False
            if output_path.exists() and not overwrite:
                logger.debug(f"Skipping existing thumbnail: {output_path}")
                continue
            
            # Seek to frame
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ret, frame = cap.read()
            
            if ret:
                # Save frame as image
                success = cv2.imwrite(str(output_path), frame)
                if success:
                    generated_count += 1
                    logger.debug(f"Saved thumbnail: {output_path}")
                else:
                    logger.error(f"Failed to save thumbnail: {output_path}")
            else:
                logger.error(f"Failed to read frame at position: {i}")
        
        cap.release()
        logger.info(f"Thumbnail generation completed: {generated_count} thumbnails generated")
        
        return generated_count
        
    except Exception as e:
        logger.error(f"Error during thumbnail generation: {e}")
        raise


def generate_single_thumbnail(
    video_path: str,
    output_path: str,
    time_position: float = 0.0
) -> bool:
    """
    Generate a single thumbnail at specified time position.
    
    Args:
        video_path: Path to video file
        output_path: Path to save thumbnail
        time_position: Time position in seconds
    
    Returns:
        True if successful, False otherwise
    """
    try:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"Failed to open video file: {video_path}")
            return False
        
        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0:
            logger.error(f"Invalid FPS value: {fps}")
            cap.release()
            return False
        
        # Calculate frame number
        frame_number = int(time_position * fps)
        
        # Seek to frame
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
        ret, frame = cap.read()
        
        if ret:
            # Save frame
            success = cv2.imwrite(output_path, frame)
            cap.release()
            
            if success:
                logger.info(f"Saved thumbnail: {output_path}")
                return True
            else:
                logger.error(f"Failed to save thumbnail: {output_path}")
                return False
        else:
            logger.error(f"Failed to read frame at time: {time_position}s")
            cap.release()
            return False
            
    except Exception as e:
        logger.error(f"Error generating thumbnail: {e}")
        return False


def get_video_info(video_path: str) -> Optional[dict]:
    """
    Get video file information.
    
    Args:
        video_path: Path to video file
    
    Returns:
        Dictionary with video information or None if error
    """
    try:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"Failed to open video file: {video_path}")
            return None
        
        info = {
            "fps": cap.get(cv2.CAP_PROP_FPS),
            "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "duration": 0.0
        }
        
        # Calculate duration
        if info["fps"] > 0:
            info["duration"] = info["frame_count"] / info["fps"]
        
        cap.release()
        return info
        
    except Exception as e:
        logger.error(f"Error getting video info: {e}")
        return None