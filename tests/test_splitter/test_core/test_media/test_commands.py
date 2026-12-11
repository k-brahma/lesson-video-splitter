"""
Tests for splitter.core.commands module.
"""

import os
import pytest
from splitter.core.media.commands import (
    get_ffmpeg_command,
    convert_path_for_ffmpeg,
    build_split_command,
    build_metadata_command
)


class TestGetFfmpegCommand:
    """Tests for get_ffmpeg_command function."""
    
    def test_get_ffmpeg_command_on_wsl(self):
        """Test getting ffmpeg command on WSL."""
        # Check if we're on WSL
        is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
        
        result = get_ffmpeg_command()
        
        if is_wsl:
            assert result == "ffmpeg.exe"
        else:
            assert result == "ffmpeg"


class TestConvertPathForFfmpeg:
    """Tests for convert_path_for_ffmpeg function."""
    
    def test_convert_wsl_path(self):
        """Test converting WSL path to Windows path."""
        # Test various WSL paths
        test_cases = [
            ("/mnt/d/projects/test.mp4", "D:\\\\projects\\\\test.mp4"),
            ("/mnt/c/Users/test/file.mp4", "C:\\\\Users\\\\test\\\\file.mp4"),
            ("/mnt/e/folder/sub/file.mp4", "E:\\\\folder\\\\sub\\\\file.mp4"),
        ]
        
        is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
        
        for wsl_path, expected_windows_path in test_cases:
            result = convert_path_for_ffmpeg(wsl_path)
            
            if is_wsl:
                assert result == expected_windows_path
            else:
                assert result == wsl_path
    
    def test_convert_non_wsl_path(self):
        """Test that non-WSL paths are not converted."""
        test_paths = [
            "/home/user/test.mp4",
            "/tmp/file.mp4",
            "/usr/local/bin/test",
            "relative/path/file.mp4"
        ]
        
        for path in test_paths:
            result = convert_path_for_ffmpeg(path)
            # These should never be converted
            assert result == path


class TestBuildSplitCommand:
    """Tests for build_split_command function."""
    
    def test_build_split_command_basic(self):
        """Test building basic split command."""
        cmd = build_split_command(
            "/mnt/d/input.mp4",
            "/mnt/d/output.mp4",
            10.0,
            20.0
        )
        
        # Check command structure
        assert cmd[0] in ["ffmpeg", "ffmpeg.exe"]
        assert "-y" in cmd
        assert "-i" in cmd
        assert "-ss" in cmd
        assert "10.0" in cmd
        assert "-to" in cmd
        assert "20.0" in cmd
        assert "-c" in cmd
        assert "copy" in cmd
        
        # Output path should be last
        assert cmd[-1].endswith("output.mp4")
    
    def test_build_split_command_with_float_times(self):
        """Test building split command with float times."""
        cmd = build_split_command(
            "/mnt/d/input.mp4",
            "/mnt/d/output.mp4",
            15.5,
            30.75
        )
        
        assert "15.5" in cmd
        assert "30.75" in cmd


class TestBuildMetadataCommand:
    """Tests for build_metadata_command function."""
    
    def test_build_metadata_command_empty_metadata(self):
        """Test building command with empty metadata."""
        cmd = build_metadata_command(
            "/mnt/d/input.mp3",
            "/mnt/d/output.mp3",
            0,
            60,
            {}
        )
        
        # Should be same as split command
        split_cmd = build_split_command("/mnt/d/input.mp3", "/mnt/d/output.mp3", 0, 60)
        assert cmd == split_cmd
    
    def test_build_metadata_command_with_metadata(self):
        """Test building command with metadata."""
        metadata = {
            "title": "Test Title",
            "artist": "Test Artist",
            "album": "Test Album",
            "track": "1",
            "genre": "Test Genre"
        }
        
        cmd = build_metadata_command(
            "/mnt/d/input.mp3",
            "/mnt/d/output.mp3",
            0,
            60,
            metadata
        )
        
        # Check metadata options
        assert "-metadata" in cmd
        assert "title=Test Title" in cmd
        assert "artist=Test Artist" in cmd
        assert "album=Test Album" in cmd
        assert "track=1" in cmd
        assert "genre=Test Genre" in cmd
        
        # Output path should still be last
        assert cmd[-1].endswith("output.mp3")
    
    def test_build_metadata_command_skip_empty_values(self):
        """Test that empty metadata values are skipped."""
        metadata = {
            "title": "Test Title",
            "artist": "",  # Empty value
            "album": None,  # None value
            "track": "1"
        }
        
        cmd = build_metadata_command(
            "/mnt/d/input.mp3",
            "/mnt/d/output.mp3",
            0,
            60,
            metadata
        )
        
        # Should include title and track
        assert "title=Test Title" in cmd
        assert "track=1" in cmd
        
        # Should NOT include artist or album
        assert "artist=" not in cmd
        assert "album=" not in cmd
    
    def test_build_metadata_command_special_characters(self):
        """Test metadata with special characters."""
        metadata = {
            "title": "Test's Title with \"quotes\"",
            "artist": "Artist & Band",
            "comment": "Line1\nLine2"
        }
        
        cmd = build_metadata_command(
            "/mnt/d/input.mp3",
            "/mnt/d/output.mp3",
            0,
            60,
            metadata
        )
        
        # Check that special characters are preserved
        assert "title=Test's Title with \"quotes\"" in cmd
        assert "artist=Artist & Band" in cmd
        assert "comment=Line1\nLine2" in cmd