"""
Integration tests for splitter.core.thumbnail module using real video files.
"""

import os
import tempfile
import shutil
from pathlib import Path
import pytest

from splitter.core.media.thumbnail import (
    generate_thumbnails,
    generate_single_thumbnail,
    get_video_info
)


class TestThumbnailIntegration:
    """Integration tests for thumbnail generation."""
    
    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path
    
    @pytest.fixture
    def temp_output_dir(self):
        """Create temporary output directory."""
        temp_dir = tempfile.mkdtemp()
        yield Path(temp_dir)
        # Cleanup
        shutil.rmtree(temp_dir)
    
    def test_get_video_info(self, video_path):
        """Test getting video information."""
        info = get_video_info(str(video_path))
        
        assert info is not None
        assert info["fps"] == 30.0  # Updated to match test video
        assert info["width"] == 640  # Updated to match test video (reduced resolution)
        assert info["height"] == 360  # Updated to match test video (reduced resolution)
        assert info["frame_count"] == 749  # 25 seconds * 30 fps (実際のフレーム数)
        assert abs(info["duration"] - 25.0) < 0.1  # 25-second test video
    
    def test_get_video_info_invalid_path(self):
        """Test getting video info with invalid path."""
        info = get_video_info("/nonexistent/video.mp4")
        assert info is None
    
    def test_generate_single_thumbnail(self, video_path, temp_output_dir):
        """Test generating a single thumbnail."""
        output_path = temp_output_dir / "thumbnail.png"
        
        # Generate thumbnail at 5 seconds (within 25-second video)
        success = generate_single_thumbnail(
            str(video_path),
            str(output_path),
            time_position=5.0
        )
        
        assert success is True
        assert output_path.exists()
        assert output_path.stat().st_size > 0
    
    def test_generate_single_thumbnail_at_start(self, video_path, temp_output_dir):
        """Test generating thumbnail at video start."""
        output_path = temp_output_dir / "thumbnail_start.png"
        
        success = generate_single_thumbnail(
            str(video_path),
            str(output_path),
            time_position=0.0
        )
        
        assert success is True
        assert output_path.exists()
    
    def test_generate_single_thumbnail_invalid_video(self, temp_output_dir):
        """Test generating thumbnail with invalid video."""
        output_path = temp_output_dir / "thumbnail.png"
        
        success = generate_single_thumbnail(
            "/nonexistent/video.mp4",
            str(output_path),
            time_position=10.0
        )
        
        assert success is False
        assert not output_path.exists()
    
    def test_generate_thumbnails_with_interval(self, video_path, temp_output_dir):
        """Test generating multiple thumbnails with interval."""
        base_name = "test_video"
        
        # Generate thumbnails every 5 seconds
        count = generate_thumbnails(
            str(video_path),
            temp_output_dir,
            base_name,
            interval=5,
            overwrite=True
        )
        
        # Should generate 5 thumbnails (0, 5, 10, 15, 20 seconds for 25-second video)
        assert count >= 5  # At least 5 thumbnails for 25-second video
        
        # Check thumbnails directory
        thumb_dir = temp_output_dir / base_name / "candidates"
        assert thumb_dir.exists()
        
        # Check thumbnail files
        thumbnails = list(thumb_dir.glob("*.png"))
        assert len(thumbnails) == count
        
        # Check first thumbnail (the name format depends on frame count)
        # Find any png file in the directory
        png_files = list(thumb_dir.glob("*.png"))
        assert len(png_files) > 0
        assert all(f.stat().st_size > 0 for f in png_files)
    
    def test_generate_thumbnails_zero_interval(self, video_path, temp_output_dir):
        """Test that zero interval skips thumbnail generation."""
        count = generate_thumbnails(
            str(video_path),
            temp_output_dir,
            "test_video",
            interval=0
        )
        
        assert count == 0
        
        # No thumbnails directory should be created
        thumb_dir = temp_output_dir / "test_video" / "candidates"
        assert not thumb_dir.exists()
    
    def test_generate_thumbnails_overwrite_false(self, video_path, temp_output_dir):
        """Test thumbnail generation with overwrite=False."""
        base_name = "test_video"
        
        # First generation
        count1 = generate_thumbnails(
            str(video_path),
            temp_output_dir,
            base_name,
            interval=10,
            overwrite=True
        )
        
        # Second generation without overwrite
        count2 = generate_thumbnails(
            str(video_path),
            temp_output_dir,
            base_name,
            interval=10,
            overwrite=False
        )
        
        # Should skip existing files
        assert count2 == 0
    
    def test_generate_thumbnails_small_interval(self, video_path, temp_output_dir):
        """Test thumbnail generation with small interval."""
        count = generate_thumbnails(
            str(video_path),
            temp_output_dir,
            "test_video",
            interval=1,  # Every second
            overwrite=True
        )
        
        # Should generate about 25 thumbnails (every second for 25-second video)
        assert count >= 25
        assert count <= 30
    
    def test_generate_thumbnails_invalid_video(self, temp_output_dir):
        """Test thumbnail generation with invalid video path."""
        # Should return 0 instead of raising exception
        count = generate_thumbnails(
            "/nonexistent/video.mp4",
            temp_output_dir,
            "test_video",
            interval=5
        )
        
        assert count == 0