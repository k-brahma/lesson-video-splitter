"""
Tests for uploader.core.data_manager module.
"""
import pytest
import pandas as pd
import os
from pathlib import Path
from datetime import datetime

from uploader.core.data.manager import DataManager, COLUMN_NAMES
from uploader.core.data.models import UploadDataInfo

# Test fixtures path
FIXTURES_DIR = Path(__file__).parent.parent.parent.parent / "fixtures"
MOVIE_FIXTURE = str(FIXTURES_DIR / "movie-sample.mp4")
THUMBNAIL_FIXTURE = str(FIXTURES_DIR / "thumbnail-sample.png")


class TestDataManager:
    """Test cases for DataManager class."""
    
    @pytest.fixture
    def temp_csv(self, tmp_path):
        """Create a temporary CSV file."""
        csv_path = tmp_path / "test_data.csv"
        return str(csv_path)
    
    @pytest.fixture
    def sample_data(self):
        """Create sample UploadDataInfo objects using real fixtures."""
        return [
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
                movie=MOVIE_FIXTURE,  # OK to reuse same file for testing
                thumbnail=THUMBNAIL_FIXTURE,
                status="成功"
            ),
            UploadDataInfo(
                title="Video 3",
                course="test_course",
                view_order=15,
                is_free=True
            )
        ]
    
    def test_init_without_csv(self):
        """Test initialization without CSV file."""
        dm = DataManager()
        
        assert dm.csv_path is None
        assert len(dm.data_list) == 0
        assert len(dm) == 0
    
    def test_init_with_nonexistent_csv(self, temp_csv):
        """Test initialization with non-existent CSV file."""
        dm = DataManager(temp_csv)
        
        assert dm.csv_path == temp_csv
        assert len(dm.data_list) == 0
    
    def test_save_and_load_csv(self, temp_csv, sample_data):
        """Test saving and loading CSV."""
        # Save data
        dm = DataManager()
        dm.data_list = sample_data
        dm.save_csv(temp_csv)
        
        # Verify file exists
        assert Path(temp_csv).exists()
        
        # Load data
        dm2 = DataManager(temp_csv)
        
        assert len(dm2.data_list) == 3
        assert dm2.data_list[0].title == "Video 1"
        assert dm2.data_list[1].status == "成功"
        assert dm2.data_list[2].is_free is True
    
    def test_add_item(self):
        """Test adding an item."""
        dm = DataManager()
        item = UploadDataInfo("Test", "course", 10)
        
        index = dm.add_item(item)
        
        assert index == 0
        assert len(dm) == 1
        assert dm.data_list[0].title == "Test"
    
    def test_update_item(self, sample_data):
        """Test updating an item."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        new_item = UploadDataInfo("Updated Video", "new_course", 30)
        dm.update_item(1, new_item)
        
        assert dm.data_list[1].title == "Updated Video"
        assert dm.data_list[1].course == "new_course"
    
    def test_update_item_invalid_index(self):
        """Test updating with invalid index."""
        dm = DataManager()
        item = UploadDataInfo("Test", "course", 10)
        
        with pytest.raises(IndexError):
            dm.update_item(5, item)
    
    def test_delete_item(self, sample_data):
        """Test deleting an item."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        dm.delete_item(1)
        
        assert len(dm) == 2
        assert dm.data_list[0].title == "Video 1"
        assert dm.data_list[1].title == "Video 3"
    
    def test_delete_item_invalid_index(self):
        """Test deleting with invalid index."""
        dm = DataManager()
        
        with pytest.raises(IndexError):
            dm.delete_item(0)
    
    def test_clear_all(self, sample_data):
        """Test clearing all data."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        dm.clear_all()
        
        assert len(dm) == 0
        assert dm.data_list == []
    
    def test_get_item(self, sample_data):
        """Test getting an item."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        item = dm.get_item(1)
        assert item.title == "Video 2"
        
        # Invalid index
        assert dm.get_item(-1) is None
        assert dm.get_item(10) is None
    
    def test_get_dict_list(self, sample_data):
        """Test getting data as dictionary list."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        dict_list = dm.get_dict_list()
        
        assert len(dict_list) == 3
        assert dict_list[0]['title'] == "Video 1"
        assert dict_list[1]['status'] == "成功"
        assert dict_list[2]['is_free'] == 'True'
    
    def test_sort_by_view_order(self, sample_data):
        """Test sorting by view order."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        dm.sort_by_view_order()
        
        assert dm.data_list[0].view_order == 10
        assert dm.data_list[1].view_order == 15
        assert dm.data_list[2].view_order == 20
    
    def test_filter_for_upload(self, sample_data):
        """Test filtering for upload."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        upload_list = dm.filter_for_upload()
        
        assert len(upload_list) == 2  # Excludes the one with status="成功"
        assert all(item.status != "成功" for item in upload_list)
    
    def test_update_upload_status(self, sample_data):
        """Test updating upload status."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        dm.update_upload_status("Video 1", True, "Upload successful")
        
        assert dm.data_list[0].status == "成功"
        assert dm.data_list[0].result_detail == "Upload successful"
        assert dm.data_list[0].updated is not None
    
    def test_import_from_csv(self, tmp_path):
        """Test importing from external CSV using real fixtures."""
        # Create test structure
        csv_path = tmp_path / "import.csv"
        results_dir = tmp_path / "results"
        results_dir.mkdir()
        
        # Copy real fixtures to test directory
        import shutil
        movie_name = "test_video"
        movie_dir = results_dir / movie_name
        movie_dir.mkdir()
        
        # Copy movie file
        movie_file = results_dir / f"{movie_name}.mp4"
        shutil.copy(MOVIE_FIXTURE, movie_file)
        
        # Copy thumbnail file
        thumb_file = movie_dir / "frame_001.png"
        shutil.copy(THUMBNAIL_FIXTURE, thumb_file)
        
        # Create import CSV
        df = pd.DataFrame({
            'ファイル名': [movie_name],
            'タイトル': ['Test Import Video'],
            'コメント': ['Test comment']
        })
        df.to_csv(csv_path, index=False)
        
        # Import
        dm = DataManager()
        imported = dm.import_from_csv(
            str(csv_path),
            default_course="import_course",
            base_view_order=100,
            view_order_interval=10,
            row_offset=0
        )
        
        assert len(imported) == 1
        assert imported[0].title == "Test Import Video"
        assert imported[0].course == "import_course"
        assert imported[0].view_order == 100
        assert imported[0].list_comment == "Test comment"
        assert str(movie_file) in imported[0].movie
        
        # Verify files exist
        assert Path(imported[0].movie).exists()
        assert Path(imported[0].thumbnail).exists()
    
    def test_column_names_match(self):
        """Test that COLUMN_NAMES matches model fields."""
        # Create a sample item
        item = UploadDataInfo("Test", "course", 10)
        item_dict = item.to_dict()
        
        # All columns should be in the dict
        for col in COLUMN_NAMES:
            assert col in item_dict
    
    def test_getitem_operator(self, sample_data):
        """Test array-like access with [] operator."""
        dm = DataManager()
        dm.data_list = sample_data.copy()
        
        assert dm[0].title == "Video 1"
        assert dm[2].title == "Video 3"
        
        with pytest.raises(IndexError):
            _ = dm[10]
    
    def test_save_csv_without_path(self):
        """Test saving CSV without specifying path."""
        dm = DataManager()
        
        with pytest.raises(ValueError, match="No CSV file path specified"):
            dm.save_csv()
    
    def test_csv_with_invalid_rows(self, tmp_path):
        """Test loading CSV with invalid rows."""
        csv_path = tmp_path / "invalid.csv"
        
        # Create CSV with mix of valid and invalid rows
        df = pd.DataFrame({
            'title': ['Valid', '', 'Another Valid'],  # Empty title
            'course': ['course1', 'course2', 'course3'],
            'view_order': [10, 20, 30]
        })
        # Add other required columns
        for col in COLUMN_NAMES:
            if col not in df.columns:
                df[col] = ''
        
        df.to_csv(csv_path, index=False)
        
        dm = DataManager(str(csv_path))
        
        # Should skip the row with empty title
        assert len(dm) == 2
        assert dm[0].title == "Valid"
        assert dm[1].title == "Another Valid"