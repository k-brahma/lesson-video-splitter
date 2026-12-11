"""
Exception handling tests for splitter.core.thumbnail module.
"""

import os
import tempfile
import shutil
from pathlib import Path
import pytest
from unittest.mock import patch, MagicMock
import cv2

from splitter.core.media.thumbnail import (
    generate_thumbnails,
    generate_single_thumbnail,
    get_video_info
)


class TestThumbnailExceptions:
    """Test exception handling in thumbnail generation."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create temporary directory."""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir)
    
    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        return Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
    
    def test_get_video_info_invalid_file(self, temp_dir):
        """Test get_video_info with invalid video file."""
        invalid_path = temp_dir / "nonexistent.mp4"
        
        info = get_video_info(str(invalid_path))
        
        assert info is None
    
    def test_get_video_info_corrupted_file(self, temp_dir):
        """Test get_video_info with corrupted file."""
        # Create a fake video file with invalid content
        corrupted_file = temp_dir / "corrupted.mp4"
        corrupted_file.write_text("This is not a video file")
        
        info = get_video_info(str(corrupted_file))
        
        assert info is None
    
    @patch('cv2.VideoCapture')
    def test_get_video_info_exception(self, mock_capture):
        """Test get_video_info when exception occurs."""
        # Mock VideoCapture to raise exception
        mock_capture.side_effect = Exception("Failed to create VideoCapture")
        
        info = get_video_info("/fake/video.mp4")
        
        assert info is None
    
    def test_generate_thumbnails_invalid_video(self, temp_dir):
        """Test generate_thumbnails with invalid video file."""
        invalid_video = temp_dir / "nonexistent.mp4"
        output_dir = temp_dir / "thumbnails"
        
        count = generate_thumbnails(
            str(invalid_video),
            output_dir,
            "test_video",
            interval=5
        )
        
        assert count == 0
    
    def test_generate_thumbnails_zero_interval(self, video_path, temp_dir):
        """Test generate_thumbnails with zero interval."""
        output_dir = temp_dir / "thumbnails"
        
        count = generate_thumbnails(
            str(video_path),
            output_dir,
            "test_video",
            interval=0
        )
        
        assert count == 0
    
    def test_generate_thumbnails_negative_interval(self, video_path, temp_dir):
        """Test generate_thumbnails with negative interval."""
        output_dir = temp_dir / "thumbnails"
        
        count = generate_thumbnails(
            str(video_path),
            output_dir,
            "test_video",
            interval=-5
        )
        
        assert count == 0
    
    @patch('cv2.VideoCapture')
    def test_generate_thumbnails_video_open_failure(self, mock_capture, temp_dir):
        """Test generate_thumbnails when video fails to open."""
        # Mock VideoCapture that reports it's not opened
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = False
        mock_capture.return_value = mock_cap
        
        output_dir = temp_dir / "thumbnails"
        
        count = generate_thumbnails(
            "/fake/video.mp4",
            output_dir,
            "test_video",
            interval=5
        )
        
        assert count == 0
    
    @patch('cv2.VideoCapture')
    def test_generate_thumbnails_frame_read_failures(self, mock_capture, temp_dir):
        """Test generate_thumbnails when frame reads fail."""
        # Mock VideoCapture with some read failures
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.get.side_effect = lambda prop: {
            cv2.CAP_PROP_FPS: 25.0,
            cv2.CAP_PROP_FRAME_COUNT: 100  # 4 seconds at 25fps
        }.get(prop, 0)
        
        # Create an iterator for read results
        read_results = iter([
            (False, None),  # Frame 0 - Fail
            (True, MagicMock()),  # Frame 50 - Success
            (False, None),  # Extra call - Fail
        ])
        mock_cap.read.side_effect = lambda: next(read_results, (False, None))
        mock_capture.return_value = mock_cap
        
        output_dir = temp_dir / "thumbnails"
        
        with patch('cv2.imwrite', return_value=True):
            count = generate_thumbnails(
                "/fake/video.mp4",
                output_dir,
                "test_video",
                interval=2  # Will try at frames 0 and 50
            )
            
            # Should have 1 successful thumbnail (frame 50)
            assert count == 1
    
    @patch('cv2.imwrite')
    @patch('cv2.VideoCapture')
    def test_generate_thumbnails_write_failures(self, mock_capture, mock_imwrite, temp_dir):
        """Test generate_thumbnails when imwrite fails."""
        # Mock successful video capture and read
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.get.side_effect = lambda prop: {
            cv2.CAP_PROP_FPS: 25.0,
            cv2.CAP_PROP_FRAME_COUNT: 250
        }.get(prop, 0)
        mock_cap.read.return_value = (True, MagicMock())
        mock_capture.return_value = mock_cap
        
        # Make imwrite fail
        mock_imwrite.return_value = False
        
        output_dir = temp_dir / "thumbnails"
        
        count = generate_thumbnails(
            "/fake/video.mp4",
            output_dir,
            "test_video",
            interval=5
        )
        
        # Should have 0 successful thumbnails due to write failures
        assert count == 0
    
    @patch('cv2.VideoCapture')
    def test_generate_thumbnails_exception_handling(self, mock_capture, temp_dir):
        """Test generate_thumbnails general exception handling."""
        # Mock VideoCapture to raise exception after being opened
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.get.side_effect = Exception("Unexpected error")
        mock_capture.return_value = mock_cap
        
        output_dir = temp_dir / "thumbnails"
        
        # generate_thumbnails raises exceptions, so we need to catch it
        with pytest.raises(Exception) as exc_info:
            generate_thumbnails(
                "/fake/video.mp4",
                output_dir,
                "test_video",
                interval=5
            )
        
        assert "Unexpected error" in str(exc_info.value)
    
    def test_generate_single_thumbnail_invalid_video(self, temp_dir):
        """Test generate_single_thumbnail with invalid video."""
        invalid_video = temp_dir / "nonexistent.mp4"
        output_path = temp_dir / "thumbnail.jpg"
        
        success = generate_single_thumbnail(
            str(invalid_video),
            str(output_path),
            time_position=5.0
        )
        
        assert success is False
        assert not output_path.exists()
    
    @patch('cv2.VideoCapture')
    def test_generate_single_thumbnail_seek_failure(self, mock_capture, temp_dir):
        """Test generate_single_thumbnail when seek fails."""
        # Mock VideoCapture that fails to seek
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.get.return_value = 25.0  # FPS
        mock_cap.set.return_value = False  # Seek fails
        mock_cap.read.return_value = (False, None)
        mock_capture.return_value = mock_cap
        
        output_path = temp_dir / "thumbnail.jpg"
        
        success = generate_single_thumbnail(
            "/fake/video.mp4",
            str(output_path),
            time_position=5.0
        )
        
        assert success is False
    
    @patch('cv2.imwrite')
    @patch('cv2.VideoCapture')
    def test_generate_single_thumbnail_write_failure(self, mock_capture, mock_imwrite, temp_dir):
        """Test generate_single_thumbnail when imwrite fails."""
        # Mock successful video operations
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.get.return_value = 25.0
        mock_cap.read.return_value = (True, MagicMock())
        mock_capture.return_value = mock_cap
        
        # Make imwrite fail
        mock_imwrite.return_value = False
        
        output_path = temp_dir / "thumbnail.jpg"
        
        success = generate_single_thumbnail(
            "/fake/video.mp4",
            str(output_path),
            time_position=5.0
        )
        
        assert success is False
    
    @patch('cv2.VideoCapture')
    def test_generate_single_thumbnail_exception(self, mock_capture, temp_dir):
        """Test generate_single_thumbnail general exception handling."""
        # Mock VideoCapture to raise exception
        mock_capture.side_effect = Exception("VideoCapture failed")
        
        output_path = temp_dir / "thumbnail.jpg"
        
        success = generate_single_thumbnail(
            "/fake/video.mp4",
            str(output_path),
            time_position=5.0
        )
        
        assert success is False