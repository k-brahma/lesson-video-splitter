"""copy_files_to_temp関数のテスト"""

import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from uploader.cli.uploader import copy_files_to_temp


class TestCopyFilesToTemp:
    """copy_files_to_temp関数のテストクラス"""

    @pytest.fixture
    def temp_files(self):
        """テスト用の一時ファイルを作成"""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as movie_file:
            movie_file.write(b"test movie content")
            movie_path = Path(movie_file.name)
        
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as thumbnail_file:
            thumbnail_file.write(b"test thumbnail content")
            thumbnail_path = Path(thumbnail_file.name)
        
        yield movie_path, thumbnail_path
        
        # クリーンアップ
        movie_path.unlink(missing_ok=True)
        thumbnail_path.unlink(missing_ok=True)

    def test_successful_copy(self, temp_files):
        """正常にファイルがコピーされる場合のテスト"""
        movie_path, thumbnail_path = temp_files
        
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch('uploader.cli.uploader.SCRIPT_DIR', Path(temp_dir)):
                success, temp_movie, temp_thumbnail, error_msg = copy_files_to_temp(
                    movie_path, thumbnail_path
                )
                
                assert success is True
                assert error_msg == ""
                assert temp_movie.exists()
                assert temp_thumbnail.exists()
                assert temp_movie.name == movie_path.name
                assert temp_thumbnail.name == thumbnail_path.name
                
                # ファイル内容が正しくコピーされているか確認
                assert temp_movie.read_bytes() == b"test movie content"
                assert temp_thumbnail.read_bytes() == b"test thumbnail content"

    def test_temp_dir_creation(self, temp_files):
        """一時ディレクトリが作成される場合のテスト"""
        movie_path, thumbnail_path = temp_files
        
        with tempfile.TemporaryDirectory() as temp_dir:
            script_dir = Path(temp_dir)
            tmp_dir = script_dir / "tmp"
            
            # tmpディレクトリが存在しないことを確認
            assert not tmp_dir.exists()
            
            with patch('uploader.cli.uploader.SCRIPT_DIR', script_dir):
                success, _, _, _ = copy_files_to_temp(movie_path, thumbnail_path)
                
                assert success is True
                assert tmp_dir.exists()

    def test_copy_failure(self, temp_files):
        """コピーが失敗する場合のテスト"""
        movie_path, thumbnail_path = temp_files
        
        with patch('uploader.cli.uploader.shutil.copy2') as mock_copy:
            mock_copy.side_effect = OSError("Permission denied")
            
            success, temp_movie, temp_thumbnail, error_msg = copy_files_to_temp(
                movie_path, thumbnail_path
            )
            
            assert success is False
            assert "Permission denied" in error_msg
            assert temp_movie == Path()
            assert temp_thumbnail == Path()

    def test_movie_file_not_exists_after_copy(self, temp_files):
        """コピー後に動画ファイルが存在しない場合のテスト"""
        movie_path, thumbnail_path = temp_files
        
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch('uploader.cli.uploader.SCRIPT_DIR', Path(temp_dir)):
                # Pathオブジェクトのexists()メソッドを直接モック
                original_exists = Path.exists
                
                def mock_exists_method(path_obj):
                    # tmpディレクトリ内の.mp4ファイルだけFalseを返す
                    if "tmp" in str(path_obj) and path_obj.suffix == ".mp4":
                        return False
                    # それ以外は元のメソッドを呼ぶ
                    return original_exists(path_obj)
                
                with patch.object(Path, 'exists', mock_exists_method):
                    success, _, _, error_msg = copy_files_to_temp(
                        movie_path, thumbnail_path
                    )
                    
                    assert success is False
                    assert error_msg == "Failed to copy files to temporary directory"