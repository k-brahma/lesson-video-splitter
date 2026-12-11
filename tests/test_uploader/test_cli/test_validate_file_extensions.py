"""validate_file_extensions関数のテスト"""

from pathlib import Path

import pytest

from uploader.cli.uploader import validate_file_extensions


class TestValidateFileExtensions:
    """validate_file_extensions関数のテストクラス"""

    def test_valid_extensions(self):
        """正しい拡張子の場合のテスト"""
        movie_path = Path("/path/to/movie.mp4")
        thumbnail_path = Path("/path/to/thumbnail.png")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        assert valid is True
        assert error_msg == ""

    def test_invalid_movie_extension(self):
        """動画ファイルの拡張子が不正な場合のテスト"""
        movie_path = Path("/path/to/movie.avi")
        thumbnail_path = Path("/path/to/thumbnail.png")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        assert valid is False
        assert error_msg == "Invalid movie file extension (must be .mp4)"

    def test_invalid_thumbnail_extension(self):
        """サムネイルファイルの拡張子が不正な場合のテスト"""
        movie_path = Path("/path/to/movie.mp4")
        thumbnail_path = Path("/path/to/thumbnail.jpg")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        assert valid is False
        assert error_msg == "Invalid thumbnail file extension (must be .png)"

    def test_both_invalid_extensions(self):
        """両方の拡張子が不正な場合のテスト"""
        movie_path = Path("/path/to/movie.avi")
        thumbnail_path = Path("/path/to/thumbnail.jpg")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        assert valid is False
        assert error_msg == "Invalid movie file extension (must be .mp4)"  # 動画ファイルのチェックが先

    def test_uppercase_extensions(self):
        """大文字の拡張子の場合のテスト"""
        movie_path = Path("/path/to/movie.MP4")
        thumbnail_path = Path("/path/to/thumbnail.PNG")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        # 現在の実装では大文字は不正となる
        assert valid is False
        assert error_msg == "Invalid movie file extension (must be .mp4)"

    def test_no_extension(self):
        """拡張子がない場合のテスト"""
        movie_path = Path("/path/to/movie")
        thumbnail_path = Path("/path/to/thumbnail")
        
        valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
        
        assert valid is False
        assert error_msg == "Invalid movie file extension (must be .mp4)"