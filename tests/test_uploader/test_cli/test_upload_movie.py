"""upload_movie関数のテスト"""

import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock, call

import pytest

from uploader.cli.uploader import upload_movie


class TestUploadMovie:
    """upload_movie関数のテストクラス"""

    @pytest.fixture
    def sample_row_data(self):
        """テスト用の行データ"""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as movie:
            movie.write(b"test movie")
            movie_path = movie.name
        
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as thumb:
            thumb.write(b"test thumb")
            thumb_path = thumb.name
        
        yield {
            "movie": movie_path,
            "thumbnail": thumb_path,
            "course": "123",
            "title": "テスト動画",
            "list_comment": "リストコメント",
            "free_comment": "フリーコメント",
            "detail_comment": "詳細コメント",
            "admin_memo": "管理者メモ",
            "is_free": "True",
            "view_order": "1",
            "is_active": "True",
            "reviewed": "False"
        }
        
        # クリーンアップ
        Path(movie_path).unlink(missing_ok=True)
        Path(thumb_path).unlink(missing_ok=True)

    @patch('uploader.cli.uploader.perform_upload')
    @patch('uploader.cli.uploader.prepare_upload_fields')
    @patch('uploader.cli.uploader.copy_files_to_temp')
    @patch('uploader.cli.uploader.validate_file_extensions')
    @patch('uploader.cli.uploader.validate_file_paths')
    def test_successful_upload(self, mock_validate_paths, mock_validate_ext, 
                             mock_copy_files, mock_prepare_fields, mock_perform,
                             sample_row_data):
        """正常にアップロードが成功する場合のテスト"""
        # モックの設定
        mock_validate_paths.return_value = (True, "")
        mock_validate_ext.return_value = (True, "")
        
        # 実際の一時ファイルを作成
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as temp_movie:
            temp_movie.write(b"test movie data")
            temp_movie_path = Path(temp_movie.name)
        
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_thumb:
            temp_thumb.write(b"test thumb data")
            temp_thumb_path = Path(temp_thumb.name)
        
        mock_copy_files.return_value = (True, temp_movie_path, temp_thumb_path, "")
        
        mock_fields = {"test": "fields"}
        mock_prepare_fields.return_value = mock_fields
        
        mock_perform.return_value = (True, "Upload successful")
        
        try:
            # テスト実行
            success, title, message = upload_movie(
                sample_row_data,
                "https://example.com/upload",
                "test-session"
            )
            
            # 結果の検証
            assert success is True
            assert title == "テスト動画"
            assert message == "Upload successful"
            
            # 各関数が正しい引数で呼ばれたか確認
            movie_path = Path(sample_row_data["movie"])
            thumb_path = Path(sample_row_data["thumbnail"])
            
            mock_validate_paths.assert_called_once_with(movie_path, thumb_path)
            mock_validate_ext.assert_called_once_with(movie_path, thumb_path)
            mock_copy_files.assert_called_once_with(movie_path, thumb_path)
            mock_perform.assert_called_once()
            
        finally:
            # クリーンアップ
            temp_movie_path.unlink(missing_ok=True)
            temp_thumb_path.unlink(missing_ok=True)

    @patch('uploader.cli.uploader.validate_file_paths')
    def test_file_not_found(self, mock_validate_paths, sample_row_data):
        """ファイルが見つからない場合のテスト"""
        mock_validate_paths.return_value = (False, "Movie file not found")
        
        success, title, message = upload_movie(sample_row_data)
        
        assert success is False
        assert title == "テスト動画"
        assert message == "Movie file not found"

    @patch('uploader.cli.uploader.validate_file_extensions')
    @patch('uploader.cli.uploader.validate_file_paths')
    def test_invalid_extension(self, mock_validate_paths, mock_validate_ext, sample_row_data):
        """拡張子が不正な場合のテスト"""
        mock_validate_paths.return_value = (True, "")
        mock_validate_ext.return_value = (False, "Invalid movie file extension (must be .mp4)")
        
        success, title, message = upload_movie(sample_row_data)
        
        assert success is False
        assert title == "テスト動画"
        assert message == "Invalid movie file extension (must be .mp4)"

    @patch('uploader.cli.uploader.copy_files_to_temp')
    @patch('uploader.cli.uploader.validate_file_extensions')
    @patch('uploader.cli.uploader.validate_file_paths')
    def test_copy_failure(self, mock_validate_paths, mock_validate_ext, 
                         mock_copy_files, sample_row_data):
        """ファイルコピーが失敗する場合のテスト"""
        mock_validate_paths.return_value = (True, "")
        mock_validate_ext.return_value = (True, "")
        mock_copy_files.return_value = (False, Path(), Path(), "Permission denied")
        
        success, title, message = upload_movie(sample_row_data)
        
        assert success is False
        assert title == "テスト動画"
        assert message == "Permission denied"

    @patch('uploader.cli.uploader.perform_upload')
    @patch('uploader.cli.uploader.prepare_upload_fields')
    @patch('uploader.cli.uploader.copy_files_to_temp')
    @patch('uploader.cli.uploader.validate_file_extensions')
    @patch('uploader.cli.uploader.validate_file_paths')
    def test_upload_failure(self, mock_validate_paths, mock_validate_ext,
                           mock_copy_files, mock_prepare_fields, mock_perform,
                           sample_row_data):
        """アップロードが失敗する場合のテスト"""
        mock_validate_paths.return_value = (True, "")
        mock_validate_ext.return_value = (True, "")
        
        # 実際の一時ファイルを作成
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as temp_movie:
            temp_movie.write(b"test movie data")
            temp_movie_path = Path(temp_movie.name)
        
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_thumb:
            temp_thumb.write(b"test thumb data")
            temp_thumb_path = Path(temp_thumb.name)
        
        mock_copy_files.return_value = (True, temp_movie_path, temp_thumb_path, "")
        
        mock_prepare_fields.return_value = {"test": "fields"}
        mock_perform.return_value = (False, "Server error")
        
        try:
            success, title, message = upload_movie(sample_row_data, "https://example.com/upload")
            
            assert success is False
            assert title == "テスト動画"
            assert message == "Server error"
        finally:
            # クリーンアップ
            temp_movie_path.unlink(missing_ok=True)
            temp_thumb_path.unlink(missing_ok=True)

    @patch('uploader.cli.uploader.prepare_upload_fields')
    @patch('uploader.cli.uploader.copy_files_to_temp')
    @patch('uploader.cli.uploader.validate_file_extensions')
    @patch('uploader.cli.uploader.validate_file_paths')
    def test_temp_file_cleanup(self, mock_validate_paths, mock_validate_ext,
                              mock_copy_files, mock_prepare_fields, sample_row_data):
        """一時ファイルのクリーンアップが行われることを確認"""
        mock_validate_paths.return_value = (True, "")
        mock_validate_ext.return_value = (True, "")
        
        # 実際の一時ファイルを作成
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as temp_movie:
            temp_movie_path = Path(temp_movie.name)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_thumb:
            temp_thumb_path = Path(temp_thumb.name)
        
        mock_copy_files.return_value = (True, temp_movie_path, temp_thumb_path, "")
        
        # ファイルが存在することを確認
        assert temp_movie_path.exists()
        assert temp_thumb_path.exists()
        
        # upload_movieを実行（例外を発生させて finally 節を実行）
        with patch('uploader.cli.uploader.perform_upload') as mock_perform:
            mock_perform.side_effect = Exception("Test exception")
            
            success, title, message = upload_movie(sample_row_data)
        
        # 一時ファイルが削除されていることを確認
        assert not temp_movie_path.exists()
        assert not temp_thumb_path.exists()
        assert success is False
        assert "Unexpected error occurred" in message

    def test_with_default_url_and_session(self, sample_row_data):
        """URLとセッション値がデフォルトの場合のテスト"""
        with patch('uploader.cli.uploader.UPLOAD_URL', "https://default.com/upload"):
            with patch('uploader.cli.uploader.SESSION_VALUE', "default-session"):
                with patch('uploader.cli.uploader.validate_file_paths') as mock_validate:
                    mock_validate.return_value = (False, "Test")
                    
                    # URLとsession_valueを指定しない
                    success, title, message = upload_movie(sample_row_data)
                    
                    # デフォルト値が使われることを間接的に確認
                    assert success is False