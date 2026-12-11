"""perform_upload関数のテスト"""

from unittest.mock import patch, MagicMock

import pytest

from uploader.core.upload_service import DEFAULT_USER_AGENT, get_request_timeout, perform_upload


class TestPerformUpload:
    """perform_upload関数のテストクラス"""

    @pytest.fixture
    def sample_fields(self):
        """テスト用のフィールドデータ"""
        return {
            "session_value": "test-session",
            "movie": ("movie.mp4", b"movie data", "video/mp4"),
            "thumbnail": ("thumb.png", b"thumb data", "image/jpeg"),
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

    @patch('uploader.core.upload_service.start_upload_progress_logger')
    @patch('uploader.core.upload_service.requests.post')
    @patch('uploader.core.upload_service.MultipartEncoderMonitor')
    @patch('uploader.core.upload_service.MultipartEncoder')
    def test_successful_upload(self, mock_encoder, mock_monitor, mock_post, mock_progress_logger, sample_fields):
        """正常にアップロードが成功する場合のテスト"""
        # MultipartEncoderのモック設定
        mock_encoder_instance = MagicMock()
        mock_encoder_instance.content_type = "multipart/form-data; boundary=test"
        mock_encoder_instance.len = 123
        mock_encoder.return_value = mock_encoder_instance

        mock_monitor_instance = MagicMock()
        mock_monitor_instance.content_type = "multipart/form-data; boundary=test"
        mock_monitor.return_value = mock_monitor_instance

        mock_stop_event = MagicMock()
        mock_thread = MagicMock()
        mock_progress_logger.return_value = (mock_stop_event, mock_thread)
        
        # レスポンスのモック設定
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.text = "Upload successful"
        mock_post.return_value = mock_response
        
        upload_url = "https://example.com/upload"
        title = "テスト動画"
        
        success, message = perform_upload(sample_fields, upload_url, title)
        
        assert success is True
        assert message == "Upload successful"
        
        # MultipartEncoderが正しいフィールドで呼ばれたか確認
        mock_encoder.assert_called_once_with(fields=sample_fields)
        mock_monitor.assert_called_once()
        
        # POSTリクエストが正しく送信されたか確認
        mock_post.assert_called_once_with(
            upload_url,
            data=mock_monitor_instance,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Content-Type": "multipart/form-data; boundary=test",
            },
            allow_redirects=False,
            timeout=get_request_timeout(),
        )
        mock_stop_event.set.assert_called_once()
        mock_thread.join.assert_called_once_with(timeout=1)

    @patch('uploader.core.upload_service.start_upload_progress_logger')
    @patch('uploader.core.upload_service.requests.post')
    @patch('uploader.core.upload_service.MultipartEncoderMonitor')
    @patch('uploader.core.upload_service.MultipartEncoder')
    def test_upload_failure_with_json_error(self, mock_encoder, mock_monitor, mock_post, mock_progress_logger, sample_fields):
        """アップロードが失敗し、JSONエラーが返される場合のテスト"""
        mock_encoder_instance = MagicMock()
        mock_encoder_instance.content_type = "multipart/form-data; boundary=test"
        mock_encoder_instance.len = 123
        mock_encoder.return_value = mock_encoder_instance
        mock_monitor.return_value = MagicMock(content_type="multipart/form-data; boundary=test")
        mock_progress_logger.return_value = (MagicMock(), MagicMock())
        
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "errors": ["ファイルサイズが大きすぎます", "無効なフォーマット"]
        }
        mock_post.return_value = mock_response
        
        success, message = perform_upload(sample_fields, "https://example.com/upload", "テスト")
        
        assert success is False
        assert message == "Upload failed with status code: 400"

    @patch('uploader.core.upload_service.start_upload_progress_logger')
    @patch('uploader.core.upload_service.requests.post')
    @patch('uploader.core.upload_service.MultipartEncoderMonitor')
    @patch('uploader.core.upload_service.MultipartEncoder')
    def test_upload_failure_without_json(self, mock_encoder, mock_monitor, mock_post, mock_progress_logger, sample_fields):
        """アップロードが失敗し、JSONでないレスポンスの場合のテスト"""
        mock_encoder_instance = MagicMock()
        mock_encoder_instance.content_type = "multipart/form-data; boundary=test"
        mock_encoder_instance.len = 123
        mock_encoder.return_value = mock_encoder_instance
        mock_monitor.return_value = MagicMock(content_type="multipart/form-data; boundary=test")
        mock_progress_logger.return_value = (MagicMock(), MagicMock())
        
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.side_effect = ValueError("Invalid JSON")
        mock_response.text = "Internal Server Error"
        mock_post.return_value = mock_response
        
        success, message = perform_upload(sample_fields, "https://example.com/upload", "テスト")
        
        assert success is False
        assert message == "Upload failed with status code: 500"

    def test_no_upload_url(self, sample_fields):
        """アップロードURLが設定されていない場合のテスト"""
        success, message = perform_upload(sample_fields, "", "テスト")
        
        assert success is False
        assert message == "Upload URL is not set"

    @patch('uploader.core.upload_service.start_upload_progress_logger')
    @patch('uploader.core.upload_service.requests.post')
    @patch('uploader.core.upload_service.MultipartEncoderMonitor')
    @patch('uploader.core.upload_service.MultipartEncoder')
    def test_network_error(self, mock_encoder, mock_monitor, mock_post, mock_progress_logger, sample_fields):
        """ネットワークエラーが発生する場合のテスト"""
        mock_encoder_instance = MagicMock()
        mock_encoder_instance.content_type = "multipart/form-data; boundary=test"
        mock_encoder_instance.len = 123
        mock_encoder.return_value = mock_encoder_instance
        mock_monitor.return_value = MagicMock(content_type="multipart/form-data; boundary=test")
        mock_progress_logger.return_value = (MagicMock(), MagicMock())
        
        mock_post.side_effect = Exception("Network error")
        
        success, message = perform_upload(sample_fields, "https://example.com/upload", "テスト")
        
        assert success is False
        assert "Upload error: Network error" in message
