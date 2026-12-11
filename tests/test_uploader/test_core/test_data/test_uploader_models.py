"""
Tests for uploader.core.models module.
"""
import pytest
import os
from pathlib import Path
from uploader.core.data.models import (
    UploadDataInfo, FileValidationResult, CourseInfo, ConnectionTestResult
)

# Test fixtures path
FIXTURES_DIR = Path(__file__).parent.parent.parent.parent / "fixtures"
MOVIE_FIXTURE = str(FIXTURES_DIR / "movie-sample.mp4")
THUMBNAIL_FIXTURE = str(FIXTURES_DIR / "thumbnail-sample.png")


class TestUploadDataInfo:
    """Test cases for UploadDataInfo model."""
    
    def test_create_with_required_fields(self):
        """Test creating UploadDataInfo with required fields only."""
        data = UploadDataInfo(
            title="Test Video",
            course="test_course",
            view_order=10
        )
        
        assert data.title == "Test Video"
        assert data.course == "test_course"
        assert data.view_order == 10
        assert data.movie is None
        assert data.thumbnail is None
        assert data.list_comment == ""
        assert data.is_free is False
        assert data.is_active is True
        assert data.reviewed is False
    
    def test_create_with_all_fields(self):
        """Test creating UploadDataInfo with all fields."""
        data = UploadDataInfo(
            title="Test Video",
            course="test_course",
            view_order=10,
            movie="/path/to/movie.mp4",
            thumbnail="/path/to/thumb.png",
            list_comment="List comment",
            free_comment="Free comment",
            detail_comment="Detail comment",
            admin_memo="Admin memo",
            is_free=True,
            is_active=False,
            reviewed=True,
            status="成功",
            result_detail="アップロード成功",
            updated="2024-01-01 10:00:00"
        )
        
        assert data.movie == "/path/to/movie.mp4"
        assert data.thumbnail == "/path/to/thumb.png"
        assert data.is_free is True
        assert data.is_active is False
        assert data.reviewed is True
        assert data.status == "成功"
    
    def test_view_order_string_conversion(self):
        """Test view_order converts string to int."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order="20"
        )
        
        assert data.view_order == 20
        assert isinstance(data.view_order, int)
    
    def test_view_order_invalid_string(self):
        """Test invalid view_order string raises error."""
        with pytest.raises(ValueError, match="view_order must be a valid integer"):
            UploadDataInfo(
                title="Test",
                course="test_course",
                view_order="invalid"
            )
    
    def test_boolean_string_conversion(self):
        """Test boolean fields convert from strings."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            is_free="True",
            is_active="1",
            reviewed="yes"
        )
        
        assert data.is_free is True
        assert data.is_active is True
        assert data.reviewed is True
        
        data2 = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            is_free="False",
            is_active="0",
            reviewed="no"
        )
        
        assert data2.is_free is False
        assert data2.is_active is False
        assert data2.reviewed is False
    
    def test_to_dict(self):
        """Test conversion to dictionary."""
        data = UploadDataInfo(
            title="Test Video",
            course="test_course",
            view_order=10,
            movie="/path/to/movie.mp4",
            is_free=True
        )
        
        result = data.to_dict()
        
        assert result['title'] == "Test Video"
        assert result['course'] == "test_course"
        assert result['view_order'] == 10
        assert result['movie'] == "/path/to/movie.mp4"
        assert result['thumbnail'] == ''  # None converts to empty string
        assert result['is_free'] == 'True'  # Boolean converts to string
        assert result['is_active'] == 'True'
        assert result['reviewed'] == 'False'
    
    def test_from_dict(self):
        """Test creating from dictionary."""
        data_dict = {
            'title': 'Test Video',
            'course': 'test_course',
            'view_order': 10,
            'movie': '/path/to/movie.mp4',
            'thumbnail': '',  # Empty string
            'is_free': 'True',
            'list_comment': 'Comment'
        }
        
        data = UploadDataInfo.from_dict(data_dict)
        
        assert data.title == "Test Video"
        assert data.course == "test_course"
        assert data.view_order == 10
        assert data.movie == "/path/to/movie.mp4"
        assert data.thumbnail is None  # Empty string converts to None
        assert data.is_free is True
        assert data.list_comment == "Comment"
    
    def test_from_dict_missing_required_fields(self):
        """Test from_dict with missing required fields."""
        # Missing title
        with pytest.raises(ValueError, match="title is required"):
            UploadDataInfo.from_dict({'course': 'test', 'view_order': 10})
        
        # Missing course
        with pytest.raises(ValueError, match="course is required"):
            UploadDataInfo.from_dict({'title': 'Test', 'view_order': 10})
        
        # Missing view_order
        with pytest.raises(ValueError, match="view_order is required"):
            UploadDataInfo.from_dict({'title': 'Test', 'course': 'test'})
    
    def test_validate_files_no_files(self):
        """Test file validation with no files."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10
        )
        
        errors = data.validate_files()
        assert len(errors) == 2
        assert "Movie file is required" in errors
        assert "Thumbnail file is required" in errors
    
    def test_validate_files_missing_movie(self):
        """Test file validation with missing movie file."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            movie="/nonexistent/movie.mp4"
        )
        
        errors = data.validate_files()
        # Movie file missing AND thumbnail is required
        assert len(errors) == 2
        assert "Movie file not found" in errors[0]
        assert "Thumbnail file is required" in errors[1]
    
    def test_validate_files_missing_thumbnail(self):
        """Test file validation with missing thumbnail using real movie fixture."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            movie=MOVIE_FIXTURE,  # Use real movie file
            thumbnail="/nonexistent/thumb.png"
        )
        
        errors = data.validate_files()
        assert len(errors) == 1
        assert "Thumbnail file not found" in errors[0]
    
    def test_validate_files_movie_requires_thumbnail(self):
        """Test that movie requires thumbnail using real movie fixture."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            movie=MOVIE_FIXTURE  # Use real movie file, no thumbnail
        )
        
        errors = data.validate_files()
        assert len(errors) == 1
        assert "Thumbnail file is required" in errors[0]

    def test_validate_files_thumbnail_without_movie(self):
        """Test that thumbnail-only rows are invalid."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            thumbnail=THUMBNAIL_FIXTURE
        )

        errors = data.validate_files()
        assert len(errors) == 1
        assert "Movie file is required" in errors[0]
    
    def test_validate_files_all_valid(self):
        """Test file validation with all files present using real fixtures."""
        data = UploadDataInfo(
            title="Test",
            course="test_course",
            view_order=10,
            movie=MOVIE_FIXTURE,
            thumbnail=THUMBNAIL_FIXTURE
        )
        
        errors = data.validate_files()
        assert len(errors) == 0


class TestFileValidationResult:
    """Test cases for FileValidationResult model."""
    
    def test_create_empty(self):
        """Test creating empty validation result."""
        result = FileValidationResult()
        
        assert result.duplicates == []
        assert result.missing == []
        assert result.required_fields == []
        assert result.has_errors is False
    
    def test_has_errors_with_duplicates(self):
        """Test has_errors with duplicates."""
        result = FileValidationResult(
            duplicates=["Duplicate file found"]
        )
        
        assert result.has_errors is True
    
    def test_has_errors_with_missing(self):
        """Test has_errors with missing files."""
        result = FileValidationResult(
            missing=["File not found"]
        )
        
        assert result.has_errors is True
    
    def test_has_errors_with_required_fields(self):
        """Test has_errors with missing required fields."""
        result = FileValidationResult(
            required_fields=["Title is required"]
        )
        
        assert result.has_errors is True
    
    def test_format_message_empty(self):
        """Test formatting empty result."""
        result = FileValidationResult()
        message = result.format_message()
        
        assert message == ""
    
    def test_format_message_with_all_errors(self):
        """Test formatting with all error types."""
        result = FileValidationResult(
            duplicates=["Duplicate movie.mp4"],
            missing=["Missing thumb.png"],
            required_fields=["Title is required"]
        )
        
        message = result.format_message()
        
        assert "重複ファイルが見つかりました" in message
        assert "Duplicate movie.mp4" in message
        assert "ファイルが見つかりません" in message
        assert "Missing thumb.png" in message
        assert "必須フィールドが入力されていません" in message
        assert "Title is required" in message
    
    def test_format_message_for_upload(self):
        """Test formatting for upload confirmation."""
        result = FileValidationResult(
            duplicates=["Duplicate movie.mp4"]
        )
        
        message = result.format_message(is_upload=True)
        
        assert message.startswith("以下の問題が見つかりました:")
        assert message.endswith("アップロードを続行しますか？")


class TestCourseInfo:
    """Test cases for CourseInfo model."""
    
    def test_create_course_info(self):
        """Test creating CourseInfo."""
        info = CourseInfo(
            course_id="test_course",
            course_title="Test Course",
            max_page_view_order=100,
            max_page_title="Last Page"
        )
        
        assert info.course_id == "test_course"
        assert info.course_title == "Test Course"
        assert info.max_page_view_order == 100
        assert info.max_page_title == "Last Page"
    
    def test_next_view_order(self):
        """Test next_view_order property."""
        info = CourseInfo(
            course_id="test",
            course_title="Test",
            max_page_view_order=100,
            max_page_title="Page"
        )
        
        assert info.next_view_order == 101


class TestConnectionTestResult:
    """Test cases for ConnectionTestResult model."""
    
    def test_create_success(self):
        """Test creating successful connection result."""
        result = ConnectionTestResult(
            success=True,
            message="Connection successful",
            status_code=200
        )
        
        assert result.success is True
        assert result.message == "Connection successful"
        assert result.status_code == 200
    
    def test_create_failure(self):
        """Test creating failed connection result."""
        result = ConnectionTestResult(
            success=False,
            message="Connection failed"
        )
        
        assert result.success is False
        assert result.message == "Connection failed"
        assert result.status_code is None
