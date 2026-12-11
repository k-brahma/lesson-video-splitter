"""
Tests for uploader.core.course_api module.
"""
import pytest
from unittest.mock import patch, Mock
import requests

from uploader.core.api.course import CourseAPI
from uploader.core.data.models import CourseInfo, ConnectionTestResult
from uploader.core.upload_service import DEFAULT_USER_AGENT, get_request_timeout


class TestCourseAPI:
    """Test cases for CourseAPI class."""
    
    @pytest.fixture
    def api_client(self):
        """Create a CourseAPI instance."""
        return CourseAPI(
            domain="https://example.com",
            session_id="test_session_id",
            session_value="test_session_value"
        )
    
    def test_init(self):
        """Test CourseAPI initialization."""
        api = CourseAPI(
            domain="https://example.com/",
            session_id="session123",
            session_value="value123"
        )
        
        assert api.domain == "https://example.com"  # Trailing slash removed
        assert api.session_id == "session123"
        assert api.session_value == "value123"
    
    def test_build_url_upload(self, api_client):
        """Test building upload URL."""
        url = api_client.build_url("upload")
        assert url == "https://example.com/lesson/movie/upload/test_session_id/"
    
    def test_build_url_course_info(self, api_client):
        """Test building course info URL."""
        url = api_client.build_url("course_info")
        assert url == "https://example.com/lesson/api/course/"
    
    def test_build_url_default(self, api_client):
        """Test building URL with unknown type."""
        url = api_client.build_url("unknown")
        assert url == "https://example.com"
    
    def test_test_connection_no_domain(self):
        """Test connection test with no domain."""
        api = CourseAPI("", "session_id", "session_value")
        result = api.test_connection()
        
        assert isinstance(result, ConnectionTestResult)
        assert result.success is False
        assert result.message == "URLが設定されていません"
    
    def test_test_connection_no_session_value(self):
        """Test connection test with no session value."""
        api = CourseAPI("https://example.com", "session_id", "")
        result = api.test_connection()
        
        assert isinstance(result, ConnectionTestResult)
        assert result.success is False
        assert result.message == "セッション値が設定されていません"
    
    @patch('requests.get')
    def test_test_connection_success(self, mock_get, api_client):
        """Test successful connection test."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response
        
        result = api_client.test_connection()
        
        assert result.success is True
        assert result.message == "接続テスト成功 (ステータス 200)"
        assert result.status_code == 200
        
        # Verify request was made correctly
        mock_get.assert_called_once_with(
            "https://example.com/lesson/movie/upload/test_session_id/",
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Cookie": "session=test_session_value",
            },
            allow_redirects=False,
            timeout=get_request_timeout(),
        )
    
    @patch('requests.get')
    def test_test_connection_failure_with_json_error(self, mock_get, api_client):
        """Test connection failure with JSON error response."""
        mock_response = Mock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"errors": ["認証エラー"]}
        mock_get.return_value = mock_response
        
        result = api_client.test_connection()
        
        assert result.success is False
        assert "接続テスト失敗 (ステータス 401): 認証エラー" in result.message
        assert result.status_code == 401
    
    @patch('requests.get')
    def test_test_connection_failure_without_json(self, mock_get, api_client):
        """Test connection failure without JSON error."""
        mock_response = Mock()
        mock_response.status_code = 500
        mock_response.json.side_effect = ValueError("Invalid JSON")
        mock_get.return_value = mock_response
        
        result = api_client.test_connection()
        
        assert result.success is False
        assert "接続テスト失敗 (ステータス 500)" in result.message
        assert result.status_code == 500
    
    @patch('requests.get')
    def test_test_connection_request_exception(self, mock_get, api_client):
        """Test connection test with request exception."""
        mock_get.side_effect = requests.RequestException("Network error")
        
        result = api_client.test_connection()
        
        assert result.success is False
        assert "接続エラー: Network error" in result.message
        assert result.status_code is None
    
    @patch('requests.get')
    def test_get_course_info_success(self, mock_get, api_client):
        """Test successful course info retrieval."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "course_title": "Test Course",
            "max_page_view_order": 100,
            "max_page_title": "Last Page"
        }
        mock_get.return_value = mock_response
        
        success, course_info, error_msg = api_client.get_course_info("course123")
        
        assert success is True
        assert isinstance(course_info, CourseInfo)
        assert course_info.course_id == "course123"
        assert course_info.course_title == "Test Course"
        assert course_info.max_page_view_order == 100
        assert course_info.max_page_title == "Last Page"
        assert error_msg == ""
        
        # Verify request
        expected_url = "https://example.com/lesson/api/course/course123/max_page/test_session_id/"
        mock_get.assert_called_once_with(
            expected_url,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "X-Session-Value": "test_session_value",
            },
            timeout=get_request_timeout(),
        )
    
    @patch('requests.get')
    def test_get_course_info_api_error(self, mock_get, api_client):
        """Test course info retrieval with API error."""
        mock_response = Mock()
        mock_response.status_code = 404
        mock_response.text = "Course not found"
        mock_get.return_value = mock_response
        
        success, course_info, error_msg = api_client.get_course_info("invalid_course")
        
        assert success is False
        assert course_info is None
        assert "APIエラー (404): Course not found" in error_msg
    
    @patch('requests.get')
    def test_get_course_info_exception(self, mock_get, api_client):
        """Test course info retrieval with exception."""
        mock_get.side_effect = Exception("Connection failed")
        
        success, course_info, error_msg = api_client.get_course_info("course123")
        
        assert success is False
        assert course_info is None
        assert "コース情報取得エラー: Connection failed" in error_msg
    
    @patch('requests.get')
    def test_get_course_info_missing_fields(self, mock_get, api_client):
        """Test course info retrieval with missing fields in response."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "course_title": "Incomplete Course"
            # Missing max_page_view_order and max_page_title
        }
        mock_get.return_value = mock_response
        
        success, course_info, error_msg = api_client.get_course_info("course123")
        
        assert success is True
        assert isinstance(course_info, CourseInfo)
        assert course_info.course_title == "Incomplete Course"
        assert course_info.max_page_view_order == 0  # Default value
        assert course_info.max_page_title == ""  # Default value
