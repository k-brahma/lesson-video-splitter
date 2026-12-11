"""
Exception handling tests for splitter.core.file_processor module.
"""

import os
import tempfile
import shutil
from pathlib import Path
import pytest
from unittest.mock import patch, MagicMock
import subprocess

from splitter.core.media.file_processor import (
    split_media_file,
    process_media_files_parallel,
    process_files,
    get_file_path
)


class TestSplitMediaFileExceptions:
    """Test exception handling in split_media_file."""
    
    def test_split_media_file_subprocess_error(self):
        """Test handling subprocess errors."""
        with patch('subprocess.run') as mock_run:
            # Simulate subprocess failure
            mock_run.side_effect = subprocess.CalledProcessError(1, 'ffmpeg')
            
            result = split_media_file(
                "/fake/input.mp4",
                "/fake/output.mp4",
                0,
                10
            )
            
            assert result is False
    
    def test_split_media_file_general_exception(self):
        """Test handling general exceptions."""
        with patch('splitter.core.media.file_processor.build_split_command') as mock_cmd:
            # Simulate an unexpected error
            mock_cmd.side_effect = RuntimeError("Unexpected error")
            
            result = split_media_file(
                "/fake/input.mp4",
                "/fake/output.mp4",
                0,
                10
            )
            
            assert result is False


class TestProcessMediaFilesParallelExceptions:
    """Test exception handling in process_media_files_parallel."""
    
    def test_process_func_exception(self):
        """Test handling exceptions in process function."""
        def failing_process_func(*args, **kwargs):
            raise RuntimeError("Processing failed")
        
        split_info = [("test1", 10), ("test2", 20)]
        
        results = process_media_files_parallel(
            split_info,
            "/fake/media.mp4",
            Path("/fake/output"),
            max_workers=2,
            process_func=failing_process_func
        )
        
        # All results should be False due to exceptions
        assert len(results) == 2
        assert all(r is False for r in results)
    
    def test_future_exception_handling(self):
        """Test handling Future.result() exceptions."""
        # Use a custom process function that we control
        def test_process_func(input_path, output_path, start, end):
            # Simulate different behaviors based on output path
            if "test1" in output_path:
                raise Exception("Processing failed for test1")
            return True
        
        split_info = [("test1", 10), ("test2", 20)]
        
        # Create a temporary directory for outputs
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            
            results = process_media_files_parallel(
                split_info,
                "/fake/media.mp4",
                output_dir,
                max_workers=2,
                process_func=test_process_func
            )
            
            assert len(results) == 2
            assert results[0] is False  # First one failed due to exception
            assert results[1] is True   # Second one succeeded


class TestProcessFilesExceptions:
    """Test exception handling in process_files."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create temporary directory."""
        temp_dir = Path(tempfile.mkdtemp())
        yield temp_dir
        shutil.rmtree(temp_dir)
    
    def test_process_files_file_not_found(self, temp_dir):
        """Test when media file is not found."""
        # Create CSV but not the media file
        csv_path = temp_dir / "test.csv"
        csv_path.write_text("ID,ファイル名,タイトル,終了時刻,コメント\n1,test,Test,00:00:10,\n", encoding='utf-8')
        
        with pytest.raises(FileNotFoundError) as exc_info:
            process_files("test", str(temp_dir))
        
        assert "No mp4, mp3, or m4a file found with prefix: test" in str(exc_info.value)
    
    def test_process_files_csv_not_found(self, temp_dir):
        """Test when CSV file is not found."""
        # Create media file but not CSV
        media_path = temp_dir / "test.mp4"
        media_path.touch()
        
        with pytest.raises(FileNotFoundError) as exc_info:
            process_files("test", str(temp_dir))
        
        assert "CSV file not found:" in str(exc_info.value)
    
    def test_process_files_unsupported_type(self, temp_dir):
        """Test with unsupported file type."""
        # Create files with unsupported extension
        media_path = temp_dir / "test.avi"
        media_path.touch()
        csv_path = temp_dir / "test.csv"
        csv_path.write_text("ID,ファイル名,タイトル,終了時刻,コメント\n1,test,Test,00:00:10,\n", encoding='utf-8')
        
        # Mock get_file_path to return the .avi file
        with patch('splitter.core.media.file_processor.get_file_path') as mock_get:
            mock_get.return_value = media_path
            
            with pytest.raises(ValueError) as exc_info:
                process_files("test", str(temp_dir))
            
            assert "Unsupported file type: avi" in str(exc_info.value)
    
    def test_process_files_mp4_without_thumbnails(self, temp_dir):
        """Test processing MP4 without thumbnail generation."""
        from pathlib import Path
        
        # Copy real test video to temp dir
        source_video = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not source_video.exists():
            pytest.skip("Test video file not found")
        
        media_path = temp_dir / "test.mp4"
        shutil.copy(source_video, media_path)
        
        # Create CSV file
        csv_path = temp_dir / "test.csv"
        csv_path.write_text(
            "ID,ファイル名,タイトル,終了時刻,コメント\n1,part1,Part 1,00:00:05,Test\n",
            encoding='utf-8'
        )
        
        # Test with generate_thumbnails=False
        with patch('splitter.core.media.processor.process_mp4_files') as mock_process:
            process_files(
                "test",
                str(temp_dir),
                generate_thumbnails=False
            )
            
            # Verify thumbnail_interval was set to 0
            mock_process.assert_called_once()
            call_args = mock_process.call_args[1]
            assert call_args['thumbnail_interval'] == 0
    
    def test_process_files_mp3_with_metadata(self, temp_dir):
        """Test processing MP3 with metadata."""
        from pathlib import Path
        
        # Copy and convert test video to MP3 for testing
        source_video = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not source_video.exists():
            pytest.skip("Test video file not found")
        
        # Create MP3 from test video using ffmpeg
        media_path = temp_dir / "test.mp3"
        try:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(source_video), 
                "-vn", "-acodec", "libmp3lame", "-ab", "128k",
                str(media_path)
            ], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            pytest.skip("ffmpeg not available or conversion failed")
        
        # Create CSV file
        csv_path = temp_dir / "test.csv"
        csv_path.write_text(
            "ID,ファイル名,タイトル,終了時刻,コメント\n1,part1,Part 1,00:00:05,Test\n",
            encoding='utf-8'
        )
        
        # Test with all metadata parameters using mock to verify parameters
        with patch('splitter.core.media.processor.process_mp3_files') as mock_process:
            process_files(
                "test",
                str(temp_dir),
                update_track_numbers=True,
                artist="Test Artist",
                album="Test Album",
                album_artist="Album Artist",
                composer="Test Composer",
                genre="Test Genre",
                year="2024",
                comment="Test Comment"
            )
            
            # Verify all metadata was passed
            mock_process.assert_called_once()
            call_args = mock_process.call_args[1]
            assert call_args['update_track_numbers'] is True
            assert call_args['artist'] == "Test Artist"
            assert call_args['album'] == "Test Album"
            assert call_args['album_artist'] == "Album Artist"
            assert call_args['composer'] == "Test Composer"
            assert call_args['genre'] == "Test Genre"
            assert call_args['year'] == "2024"
            assert call_args['comment'] == "Test Comment"
            assert call_args['split_info_list'] == [("part1", "Part 1", 5)]
    
    def test_process_files_m4a(self, temp_dir):
        """Test processing M4A files."""
        from pathlib import Path
        
        # Copy and convert test video to M4A for testing
        source_video = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not source_video.exists():
            pytest.skip("Test video file not found")
        
        # Create M4A from test video using ffmpeg
        media_path = temp_dir / "test.m4a"
        try:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(source_video), 
                "-vn", "-acodec", "aac", "-ab", "128k",
                str(media_path)
            ], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            pytest.skip("ffmpeg not available or conversion failed")
        
        # Create CSV file
        csv_path = temp_dir / "test.csv"
        csv_path.write_text(
            "ID,ファイル名,タイトル,終了時刻,コメント\n1,part1,Part 1,00:00:05,Test\n",
            encoding='utf-8'
        )
        
        # Process M4A file with mock to verify it's treated as audio
        with patch('splitter.core.media.processor.process_mp3_files') as mock_process:
            process_files("test", str(temp_dir))
            
            # Verify it was processed as audio
            mock_process.assert_called_once()

    def test_process_files_prefers_selected_file_path_over_stem_lookup(self, temp_dir):
        """Test that an explicitly selected file is used even if a same-stem mp4 exists."""
        (temp_dir / "test.mp4").write_bytes(b"fake mp4")
        selected_mp3 = temp_dir / "test.mp3"
        selected_mp3.write_bytes(b"fake mp3")

        csv_path = temp_dir / "test.csv"
        csv_path.write_text(
            "ID,ファイル名,タイトル,終了時刻,コメント\n1,part1,Part 1,00:00:05,Test\n",
            encoding="utf-8",
        )

        with patch('splitter.core.media.processor.process_mp3_files') as mock_mp3, \
             patch('splitter.core.media.processor.process_mp4_files') as mock_mp4:
            process_files("test", selected_file_path=str(selected_mp3), input_dir=str(temp_dir))

            mock_mp3.assert_called_once()
            mock_mp4.assert_not_called()
            assert mock_mp3.call_args.kwargs["base_audio_path"] == str(selected_mp3)
