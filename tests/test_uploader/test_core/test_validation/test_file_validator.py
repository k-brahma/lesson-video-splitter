"""
Tests for uploader.core.file_validator module.
"""
import pytest
import os
from pathlib import Path
from unittest.mock import patch, MagicMock

from uploader.core.validation.file_validator import FileValidator
from uploader.core.data.models import UploadDataInfo, FileValidationResult

# Test fixtures path
FIXTURES_DIR = Path(__file__).parent.parent.parent.parent / "fixtures"
MOVIE_FIXTURE = str(FIXTURES_DIR / "movie-sample.mp4")
THUMBNAIL_FIXTURE = str(FIXTURES_DIR / "thumbnail-sample.png")


class TestFileValidator:
    """Test cases for FileValidator class."""
    
    @pytest.fixture
    def sample_data(self):
        """Create sample UploadDataInfo objects."""
        return [
            UploadDataInfo(
                title="Video 1",
                course="test_course",
                view_order=10,
                movie="/path/to/video1.mp4",
                thumbnail="/path/to/thumb1.png"
            ),
            UploadDataInfo(
                title="Video 2",
                course="test_course",
                view_order=20,
                movie="/path/to/video2.mp4",
                thumbnail="/path/to/thumb2.png"
            ),
            UploadDataInfo(
                title="Video 3",
                course="test_course",
                view_order=30,
                movie="/path/to/video3.mp4",
                thumbnail="/path/to/thumb3.png"
            )
        ]
    
    def test_init(self, sample_data):
        """Test FileValidator initialization."""
        validator = FileValidator(sample_data)
        
        assert len(validator.data_list) == 3
        assert len(validator.movie_files) == 3
        assert len(validator.thumbnail_files) == 3
        assert validator.movie_files["/path/to/video1.mp4"] == [0]
        assert validator.movie_files["/path/to/video2.mp4"] == [1]
        assert validator.movie_files["/path/to/video3.mp4"] == [2]
    
    def test_check_duplicates_no_duplicates(self, sample_data):
        """Test duplicate check with no duplicates."""
        validator = FileValidator(sample_data)
        duplicates = validator._check_duplicates()
        
        assert len(duplicates) == 0
    
    def test_check_duplicates_with_movie_duplicates(self):
        """Test duplicate check with movie duplicates."""
        data = [
            UploadDataInfo("Video 1", "course", 10, movie="/path/movie.mp4"),
            UploadDataInfo("Video 2", "course", 20, movie="/path/movie.mp4"),
            UploadDataInfo("Video 3", "course", 30, movie="/path/movie.mp4")
        ]
        
        validator = FileValidator(data)
        duplicates = validator._check_duplicates()
        
        assert len(duplicates) == 1
        assert "Movie file '/path/movie.mp4' is used in rows: 1, 2, 3" in duplicates[0]
    
    def test_check_duplicates_with_thumbnail_duplicates(self):
        """Test duplicate check with thumbnail duplicates."""
        data = [
            UploadDataInfo(
                "Video 1", "course", 10,
                movie="/path/movie1.mp4",
                thumbnail="/path/thumb.png"
            ),
            UploadDataInfo(
                "Video 2", "course", 20,
                movie="/path/movie2.mp4",
                thumbnail="/path/thumb.png"
            )
        ]
        
        validator = FileValidator(data)
        duplicates = validator._check_duplicates()
        
        assert len(duplicates) == 1
        assert "Thumbnail file '/path/thumb.png' is used in rows: 1, 2" in duplicates[0]
    
    def test_check_file_existence_all_exist(self):
        """Test file existence check when all files exist using real fixtures."""
        # Create data with real fixture files
        data = [
            UploadDataInfo(
                title="Video 1",
                course="test_course",
                view_order=10,
                movie=MOVIE_FIXTURE,
                thumbnail=THUMBNAIL_FIXTURE
            ),
            UploadDataInfo(
                title="Video 2",
                course="test_course",
                view_order=20,
                movie=MOVIE_FIXTURE,
                thumbnail=THUMBNAIL_FIXTURE
            )
        ]
        
        validator = FileValidator(data)
        missing = validator._check_file_existence()
        
        assert len(missing) == 0
    
    def test_check_file_existence_missing_movie(self):
        """Test file existence check with missing movie."""
        data = [
            UploadDataInfo(
                "Video 1", "course", 10,
                movie="/nonexistent/movie.mp4"
            )
        ]
        
        validator = FileValidator(data)
        missing = validator._check_file_existence()
        
        assert len(missing) == 1
        assert "Movie file not found" in missing[0]
    
    def test_check_file_existence_missing_thumbnail(self, tmp_path):
        """Test file existence check with missing thumbnail using real movie fixture."""
        # Copy movie to temp directory to avoid finding fixtures dir thumbnails
        import shutil
        temp_movie = tmp_path / "test_movie.mp4"
        shutil.copy(MOVIE_FIXTURE, temp_movie)
        
        data = [
            UploadDataInfo(
                "Video 1", "course", 10,
                movie=str(temp_movie),  # Movie in temp dir
                thumbnail=str(tmp_path / "nonexistent_thumb.png")  # Non-existent thumbnail in same dir
            )
        ]
        
        validator = FileValidator(data)
        missing = validator._check_file_existence()
        
        assert len(missing) == 1
        assert "Thumbnail file not found" in missing[0]
    
    def test_check_required_fields_all_valid(self, sample_data):
        """Test required fields check with all valid data."""
        validator = FileValidator(sample_data)
        missing = validator._check_required_fields()
        
        assert len(missing) == 0
    
    def test_check_required_fields_missing_title(self):
        """Test required fields check with missing title."""
        data = [
            UploadDataInfo(
                title="",
                course="test_course",
                view_order=10,
                movie="/path/to/video1.mp4",
                thumbnail="/path/to/thumb1.png",
            )
        ]
        
        validator = FileValidator(data)
        missing = validator._check_required_fields()
        
        assert len(missing) == 1
        assert "title is required" in missing[0]
    
    def test_check_required_fields_missing_course(self):
        """Test required fields check with missing course."""
        data = [
            UploadDataInfo(
                title="Video 1",
                course="",
                view_order=10,
                movie="/path/to/video1.mp4",
                thumbnail="/path/to/thumb1.png",
            )
        ]
        
        validator = FileValidator(data)
        missing = validator._check_required_fields()
        
        assert len(missing) == 1
        assert "course is required" in missing[0]
    
    def test_check_required_fields_missing_view_order(self):
        """Test required fields check with missing view_order."""
        data = [MagicMock(
            title="Video 1",
            course="test_course",
            view_order=0,  # 0 is considered falsy
            movie="/path/to/video1.mp4",
            thumbnail="/path/to/thumb1.png",
        )]
        
        validator = FileValidator(data)
        missing = validator._check_required_fields()
        
        assert len(missing) == 1
        assert "view_order is required" in missing[0]

    def test_check_required_fields_missing_movie(self):
        """Test required fields check with missing movie."""
        data = [
            UploadDataInfo(
                title="Video 1",
                course="test_course",
                view_order=10,
                thumbnail="/path/to/thumb1.png",
            )
        ]

        validator = FileValidator(data)
        missing = validator._check_required_fields()

        assert len(missing) == 1
        assert "movie is required" in missing[0]

    def test_check_required_fields_missing_thumbnail(self):
        """Test required fields check with missing thumbnail."""
        data = [
            UploadDataInfo(
                title="Video 1",
                course="test_course",
                view_order=10,
                movie="/path/to/video1.mp4",
            )
        ]

        validator = FileValidator(data)
        missing = validator._check_required_fields()

        assert len(missing) == 1
        assert "thumbnail is required" in missing[0]
    
    def test_check_path_exists_with_real_file(self):
        """Test path checking with real fixture file."""
        validator = FileValidator([])
        
        # Test with existing file
        exists, alt_path = validator._check_path_exists(MOVIE_FIXTURE, "Movie")
        assert exists is True
        assert alt_path is None  # No alternative path needed
        
        # Test with non-existing file
        exists, alt_path = validator._check_path_exists("/nonexistent/file.mp4", "Movie")
        assert exists is False
        assert alt_path is None
    
    @patch('os.path.isfile')
    @patch('os.path.exists')
    def test_check_thumbnail_alternatives_not_found(self, mock_exists, mock_isfile):
        """Test thumbnail alternative search when not found."""
        mock_isfile.return_value = False
        mock_exists.return_value = False
        
        validator = FileValidator([])
        exists, alt_path = validator._check_thumbnail_with_alternatives(
            "/path/thumb.png", "/path/movie.mp4", 0
        )
        
        assert exists is False
        assert alt_path is None
    
    @patch('glob.glob')
    @patch('os.path.isdir')
    @patch('os.path.exists')
    @patch('os.path.isfile')
    def test_check_thumbnail_alternatives_found(self, mock_isfile, mock_exists, mock_isdir, mock_glob):
        """Test thumbnail alternative search when found."""
        mock_isfile.return_value = False
        mock_exists.return_value = True
        mock_isdir.return_value = True
        
        # Set up glob.glob to return directories first, then image files
        def glob_side_effect(pattern):
            if "*results*" in pattern:
                return ["/parent/results/movie_dir"]
            elif pattern == "/parent/movie_dir":
                return []
            elif pattern.endswith("*.png"):
                return ["/parent/results/movie_dir/image.png"]
            else:
                return []
        
        mock_glob.side_effect = glob_side_effect
        
        validator = FileValidator([])
        exists, alt_path = validator._check_thumbnail_with_alternatives(
            "/path/thumb.png", "/parent/movie_dir/movie.mp4", 0
        )
        
        assert exists is True
        assert alt_path == "/parent/results/movie_dir/image.png"
    
    def test_validate_all(self, sample_data):
        """Test validate_all method."""
        with patch.object(FileValidator, '_check_duplicates', return_value=["dup1"]):
            with patch.object(FileValidator, '_check_file_existence', return_value=["miss1", "miss2"]):
                with patch.object(FileValidator, '_check_required_fields', return_value=["req1"]):
                    validator = FileValidator(sample_data)
                    result = validator.validate_all()
                    
                    assert isinstance(result, FileValidationResult)
                    assert result.duplicates == ["dup1"]
                    assert result.missing == ["miss1", "miss2"]
                    assert result.required_fields == ["req1"]
                    assert result.has_errors is True
    
    def test_check_single_item_duplicates_no_duplicates(self, sample_data):
        """Test single item duplicate check with no duplicates."""
        validator = FileValidator(sample_data)
        new_item = UploadDataInfo(
            "New Video", "course", 40,
            movie="/path/new_movie.mp4",
            thumbnail="/path/new_thumb.png"
        )
        
        duplicates = validator.check_single_item_duplicates(new_item)
        assert len(duplicates) == 0
    
    def test_check_single_item_duplicates_with_movie_duplicate(self, sample_data):
        """Test single item duplicate check with movie duplicate."""
        validator = FileValidator(sample_data)
        new_item = UploadDataInfo(
            "New Video", "course", 40,
            movie="/path/to/video1.mp4",  # Duplicate of first item
            thumbnail="/path/new_thumb.png"
        )
        
        duplicates = validator.check_single_item_duplicates(new_item)
        assert len(duplicates) == 1
        assert "Movie file '/path/to/video1.mp4' is already used in row 1" in duplicates[0]
    
    def test_check_single_item_duplicates_exclude_self(self, sample_data):
        """Test single item duplicate check excluding self."""
        validator = FileValidator(sample_data)
        # Check the first item against itself
        duplicates = validator.check_single_item_duplicates(sample_data[0], exclude_index=0)
        
        assert len(duplicates) == 0  # Should not report duplicate of itself
