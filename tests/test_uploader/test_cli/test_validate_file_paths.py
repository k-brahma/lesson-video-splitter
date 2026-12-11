"""validate_file_paths関数のテスト"""

import tempfile
from pathlib import Path

import pytest

from uploader.cli.uploader import validate_file_paths


class TestValidateFilePaths:
    """validate_file_paths関数のテストクラス"""

    def test_both_files_exist(self):
        """両方のファイルが存在する場合のテスト"""
        with tempfile.NamedTemporaryFile(suffix=".mp4") as movie_file:
            with tempfile.NamedTemporaryFile(suffix=".png") as thumbnail_file:
                movie_path = Path(movie_file.name)
                thumbnail_path = Path(thumbnail_file.name)
                
                valid, error_msg = validate_file_paths(movie_path, thumbnail_path)
                
                assert valid is True
                assert error_msg == ""

    def test_movie_file_not_found(self):
        """動画ファイルが存在しない場合のテスト"""
        with tempfile.NamedTemporaryFile(suffix=".png") as thumbnail_file:
            movie_path = Path("/nonexistent/movie.mp4")
            thumbnail_path = Path(thumbnail_file.name)
            
            valid, error_msg = validate_file_paths(movie_path, thumbnail_path)
            
            assert valid is False
            assert error_msg == "Movie file not found"

    def test_thumbnail_file_not_found(self):
        """サムネイルファイルが存在しない場合のテスト"""
        with tempfile.NamedTemporaryFile(suffix=".mp4") as movie_file:
            movie_path = Path(movie_file.name)
            thumbnail_path = Path("/nonexistent/thumbnail.png")
            
            valid, error_msg = validate_file_paths(movie_path, thumbnail_path)
            
            assert valid is False
            assert error_msg == "Thumbnail file not found"

    def test_both_files_not_found(self):
        """両方のファイルが存在しない場合のテスト"""
        movie_path = Path("/nonexistent/movie.mp4")
        thumbnail_path = Path("/nonexistent/thumbnail.png")
        
        valid, error_msg = validate_file_paths(movie_path, thumbnail_path)
        
        assert valid is False
        assert error_msg == "Movie file not found"  # 動画ファイルのチェックが先

    def test_empty_movie_path_is_rejected(self):
        """空の動画パスは存在扱いにしない。"""
        with tempfile.NamedTemporaryFile(suffix=".png") as thumbnail_file:
            movie_path = Path("")
            thumbnail_path = Path(thumbnail_file.name)

            valid, error_msg = validate_file_paths(movie_path, thumbnail_path)

            assert valid is False
            assert error_msg == "Movie file not found"

    def test_directory_path_is_rejected(self, tmp_path):
        """ディレクトリはファイルとして扱わない。"""
        movie_dir = tmp_path / "movie_dir.mp4"
        movie_dir.mkdir()
        thumbnail_path = tmp_path / "thumb.png"
        thumbnail_path.write_bytes(b"test")

        valid, error_msg = validate_file_paths(movie_dir, thumbnail_path)

        assert valid is False
        assert error_msg == "Movie file not found"
