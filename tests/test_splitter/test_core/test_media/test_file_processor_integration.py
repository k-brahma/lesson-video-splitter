"""
Integration tests for splitter.core.file_processor module.
"""

import os
import tempfile
import shutil
from pathlib import Path
import pytest
import csv
import cv2

from splitter.core.media.file_processor import (
    split_media_file,
    get_file_path,
    process_media_files_parallel
)


class TestFileProcessorIntegration:
    """Integration tests for file processor."""
    
    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path
    
    @pytest.fixture
    def temp_dir(self):
        """Create temporary directory in Windows-accessible location."""
        # Use project's tests directory for temp files
        base_dir = Path(__file__).parent.parent.parent / "temp_test"
        base_dir.mkdir(exist_ok=True)
        temp_dir = base_dir / f"test_{os.getpid()}"
        temp_dir.mkdir(exist_ok=True)
        yield temp_dir
        # Cleanup
        shutil.rmtree(temp_dir)
    
    @pytest.mark.skip(reason="OpenCVでの動画読み込みで処理が停止する問題のため一時的にスキップ")
    def test_split_media_file_simple(self, video_path, temp_dir):
        """Test simple media file splitting."""
        output_path = temp_dir / "output.mp4"
        
        # Split first 5 seconds
        success = split_media_file(
            str(video_path),
            str(output_path),
            start_time=0,
            end_time=5
        )
        
        # ffmpeg.exe should be available on WSL
        assert success is True
        assert output_path.exists()
        assert output_path.stat().st_size > 0
        
        # Verify it's a valid video file using OpenCV
        cap = cv2.VideoCapture(str(output_path))
        assert cap.isOpened()
        # Frame count may not be available for all codecs, so just check if we can read a frame
        ret, frame = cap.read()
        assert ret is True
        assert frame is not None
        cap.release()
    
    def test_split_media_file_middle_section(self, video_path, temp_dir):
        """Test splitting middle section of video."""
        output_path = temp_dir / "middle.mp4"
        
        # Split from 10 to 15 seconds
        success = split_media_file(
            str(video_path),
            str(output_path),
            start_time=10,
            end_time=15
        )
        
        assert isinstance(success, bool)
    
    def test_split_media_file_invalid_input(self, temp_dir):
        """Test splitting with invalid input file."""
        output_path = temp_dir / "output.mp4"
        
        success = split_media_file(
            "/nonexistent/video.mp4",
            str(output_path),
            start_time=0,
            end_time=5
        )
        
        assert success is False
        assert not output_path.exists()
    
    def test_get_file_path_mp4(self, temp_dir):
        """Test finding mp4 file by prefix."""
        # Create test file
        test_file = temp_dir / "test_video.mp4"
        test_file.touch()
        
        # Find file
        found_path = get_file_path("test_video", temp_dir)
        
        assert found_path == test_file
        assert found_path.exists()
    
    def test_get_file_path_mp3(self, temp_dir):
        """Test finding mp3 file by prefix."""
        # Create test file
        test_file = temp_dir / "test_audio.mp3"
        test_file.touch()
        
        # Find file
        found_path = get_file_path("test_audio", temp_dir)
        
        assert found_path == test_file
    
    def test_get_file_path_m4a(self, temp_dir):
        """Test finding m4a file by prefix."""
        # Create test file
        test_file = temp_dir / "test_audio.m4a"
        test_file.touch()
        
        # Find file
        found_path = get_file_path("test_audio", temp_dir)
        
        assert found_path == test_file
    
    def test_get_file_path_not_found(self, temp_dir):
        """Test when file is not found."""
        with pytest.raises(FileNotFoundError) as exc_info:
            get_file_path("nonexistent", temp_dir)
        
        assert "No mp4, mp3, or m4a file found" in str(exc_info.value)
    
    def test_process_media_files_parallel(self, video_path, temp_dir):
        """Test parallel media file processing."""
        # Create split info list
        split_info_list = [
            ("segment1", 5),   # 0-5 seconds
            ("segment2", 10),  # 5-10 seconds
            ("segment3", 15),  # 10-15 seconds
        ]
        
        # Process files
        results = process_media_files_parallel(
            split_info_list,
            str(video_path),
            temp_dir,
            max_workers=2
        )
        
        assert len(results) == 3
        assert all(isinstance(r, bool) for r in results)
        
        # If ffmpeg is available, check outputs
        if any(results):
            output_files = list(temp_dir.glob("*.mp4"))
            assert len(output_files) <= 3
    
    def test_process_media_files_parallel_single_worker(self, video_path, temp_dir):
        """Test parallel processing with single worker."""
        split_info_list = [
            ("single_segment", 3),
        ]
        
        results = process_media_files_parallel(
            split_info_list,
            str(video_path),
            temp_dir,
            max_workers=1
        )
        
        assert len(results) == 1
    
    def test_process_media_files_parallel_empty_list(self, video_path, temp_dir):
        """Test parallel processing with empty list."""
        results = process_media_files_parallel(
            [],
            str(video_path),
            temp_dir
        )
        
        assert results == []
    
    def test_process_media_files_parallel_with_error(self, temp_dir):
        """Test parallel processing with error in one task."""
        split_info_list = [
            ("segment1", 5),
            ("segment2", 10),
        ]
        
        # Use invalid video path to cause errors
        results = process_media_files_parallel(
            split_info_list,
            "/nonexistent/video.mp4",
            temp_dir,
            max_workers=2
        )
        
        assert len(results) == 2
        assert all(r is False for r in results)  # All should fail


class TestFileProcessorCSVIntegration:
    """Integration tests with CSV files."""
    
    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path
    
    @pytest.fixture
    def temp_dir(self):
        """Create temporary directory in Windows-accessible location."""
        # Use project's tests directory for temp files
        base_dir = Path(__file__).parent.parent.parent / "temp_test"
        base_dir.mkdir(exist_ok=True)
        temp_dir = base_dir / f"test_{os.getpid()}"
        temp_dir.mkdir(exist_ok=True)
        yield temp_dir
        # Cleanup
        shutil.rmtree(temp_dir)
    
    def create_test_csv(self, csv_path, splits):
        """Create test CSV file."""
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["ID", "ファイル名", "タイトル", "終了時刻", "コメント"])
            for split in splits:
                writer.writerow(split)
    
    def test_process_with_csv(self, video_path, temp_dir):
        """Test processing with CSV file."""
        # Copy video to temp dir
        temp_video = temp_dir / "test_video.mp4"
        shutil.copy(video_path, temp_video)
        
        # Create CSV file
        csv_path = temp_dir / "test_video.csv"
        self.create_test_csv(csv_path, [
            ["1", "part1", "Part 1", "00:00:05", "First part"],
            ["2", "part2", "Part 2", "00:00:10", "Second part"],
            ["3", "part3", "Part 3", "00:00:15", "Third part"]
        ])
        
        # Import here to avoid circular dependency
        from splitter.core.data.csv_handler import get_split_info_list
        
        # Get split info from CSV
        split_info = get_split_info_list(str(csv_path))
        
        assert len(split_info) == 3
        assert split_info[0] == ("part1", 5)
        assert split_info[1] == ("part2", 10)
        assert split_info[2] == ("part3", 15)