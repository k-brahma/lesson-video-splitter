"""
Tests for splitter.core.csv_handler module.
"""

import os
import csv
import tempfile
import pytest
import pandas as pd
from pathlib import Path

from splitter.core.data.csv_handler import (
    load_csv,
    save_csv,
    get_split_info_list,
    load_split_dataset,
    save_split_dataset,
    validate_csv_structure,
    COLUMN_NAMES
)
from splitter.core.data.models import SplitInfo, SplitDataset


class TestLoadCsv:
    """Tests for load_csv function."""
    
    def test_load_csv_empty_input_file(self):
        """Test loading CSV with empty input file path."""
        result = load_csv("")
        assert result == []
    
    def test_load_csv_file_not_exists(self):
        """Test loading CSV when file doesn't exist."""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=True) as tmp:
            # File exists but corresponding CSV doesn't
            result = load_csv(tmp.name)
            assert result == []
    
    def test_load_csv_valid_file(self):
        """Test loading valid CSV file."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            # Write test data
            writer = csv.DictWriter(csv_file, fieldnames=COLUMN_NAMES)
            writer.writeheader()
            writer.writerow({
                "ID": "1",
                "ファイル名": "test_file",
                "タイトル": "Test Title",
                "終了時刻": "00:01:30",
                "コメント": "Test comment",
                "confidence": "high",
            })
            csv_path = csv_file.name
        
        try:
            # Create matching video file path
            video_path = os.path.splitext(csv_path)[0] + ".mp4"
            
            result = load_csv(video_path)
            
            assert len(result) == 1
            assert result[0]["ID"] == "1"
            assert result[0]["ファイル名"] == "test_file"
            assert result[0]["タイトル"] == "Test Title"
            assert result[0]["終了時刻"] == "00:01:30"
            assert result[0]["コメント"] == "Test comment"
            assert result[0]["confidence"] == "high"
            
        finally:
            os.unlink(csv_path)
    
    def test_load_csv_empty_dataframe(self):
        """Test loading CSV with empty dataframe."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            # Write only header
            writer = csv.DictWriter(csv_file, fieldnames=COLUMN_NAMES)
            writer.writeheader()
            csv_path = csv_file.name
        
        try:
            video_path = os.path.splitext(csv_path)[0] + ".mp4"
            result = load_csv(video_path)
            assert result == []
            
        finally:
            os.unlink(csv_path)
    
    def test_load_csv_missing_columns(self):
        """Test loading CSV with missing columns."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            # Write data with only some columns
            writer = csv.DictWriter(csv_file, fieldnames=["ID", "ファイル名"])
            writer.writeheader()
            writer.writerow({"ID": "1", "ファイル名": "test_file"})
            csv_path = csv_file.name
        
        try:
            video_path = os.path.splitext(csv_path)[0] + ".mp4"
            result = load_csv(video_path)
            
            assert len(result) == 1
            assert result[0]["ID"] == "1"
            assert result[0]["ファイル名"] == "test_file"
            assert result[0]["タイトル"] == ""  # Missing columns filled with empty string
            assert result[0]["終了時刻"] == ""
            assert result[0]["コメント"] == ""
            assert result[0]["confidence"] == ""
            
        finally:
            os.unlink(csv_path)


class TestSaveCsv:
    """Tests for save_csv function."""
    
    def test_save_csv_empty_input_file(self):
        """Test saving CSV with empty input file path."""
        with pytest.raises(ValueError, match="input_file must be specified"):
            save_csv([], "")
    
    def test_save_csv_valid_data(self):
        """Test saving valid data to CSV."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_file = os.path.join(tmp_dir, "test_video.mp4")
            
            data_list = [
                {
                    "ID": "1",
                    "ファイル名": "test_file1",
                    "タイトル": "Test Title 1",
                    "終了時刻": "00:01:30",
                    "コメント": "Comment 1",
                    "confidence": "high",
                },
                {
                    "ID": "2",
                    "ファイル名": "test_file2",
                    "タイトル": "Test Title 2",
                    "終了時刻": "00:03:00",
                    "コメント": "Comment 2",
                    "confidence": "low",
                }
            ]
            
            csv_path = save_csv(data_list, input_file)
            
            assert csv_path == os.path.join(tmp_dir, "test_video.csv")
            assert os.path.exists(csv_path)
            
            # Verify content
            df = pd.read_csv(csv_path)
            assert len(df) == 2
            assert list(df.columns) == COLUMN_NAMES
            assert str(df.iloc[0]["ID"]) == "1"
            assert str(df.iloc[1]["ID"]) == "2"
            assert df.iloc[0]["confidence"] == "high"
            assert df.iloc[1]["confidence"] == "low"
    
    def test_save_csv_missing_columns(self):
        """Test saving data with missing columns."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_file = os.path.join(tmp_dir, "test_video.mp4")
            
            data_list = [
                {
                    "ID": "1",
                    "ファイル名": "test_file1"
                    # Missing other columns
                }
            ]
            
            csv_path = save_csv(data_list, input_file)
            
            # Verify all columns are present
            df = pd.read_csv(csv_path)
            assert list(df.columns) == COLUMN_NAMES
            # Check for NaN or empty string
            assert pd.isna(df.iloc[0]["タイトル"]) or df.iloc[0]["タイトル"] == ""
            assert pd.isna(df.iloc[0]["終了時刻"]) or df.iloc[0]["終了時刻"] == ""
            assert pd.isna(df.iloc[0]["コメント"]) or df.iloc[0]["コメント"] == ""
            assert pd.isna(df.iloc[0]["confidence"]) or df.iloc[0]["confidence"] == ""


class TestGetSplitInfoList:
    """Tests for get_split_info_list function."""
    
    def test_get_split_info_list_valid(self):
        """Test reading valid split info from CSV."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(COLUMN_NAMES)  # Header
            writer.writerow(["1", "file1", "Title1", "00:01:30", "Comment1", "high"])
            writer.writerow(["2", "file2", "Title2", "00:03:00", "Comment2", "medium"])
            writer.writerow(["3", "file3", "Title3", "00:04:30", "Comment3", "low"])
            csv_path = csv_file.name
        
        try:
            result = get_split_info_list(csv_path)
            
            assert len(result) == 3
            assert result[0] == ("file1", 90)  # 1:30 = 90 seconds
            assert result[1] == ("file2", 180)  # 3:00 = 180 seconds
            assert result[2] == ("file3", 270)  # 4:30 = 270 seconds
            
        finally:
            os.unlink(csv_path)
    
    def test_get_split_info_list_skip_invalid_rows(self):
        """Test that invalid rows are skipped."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(COLUMN_NAMES)  # Header
            writer.writerow(["1", "file1", "Title1", "00:01:30", "Comment1", "high"])  # Valid
            writer.writerow(["2", "file2"])  # Insufficient columns
            writer.writerow(["3", "file3", "Title3", "invalid_time", "Comment3", "low"])  # Invalid time
            writer.writerow(["4", "file4", "Title4", "00:02:00", "Comment4", "medium"])  # Valid
            csv_path = csv_file.name
        
        try:
            result = get_split_info_list(csv_path)
            
            assert len(result) == 2
            assert result[0] == ("file1", 90)
            assert result[1] == ("file4", 120)
            
        finally:
            os.unlink(csv_path)


class TestSplitDatasetIntegration:
    """Tests for load_split_dataset and save_split_dataset functions."""
    
    def test_load_save_split_dataset(self):
        """Test loading and saving split dataset."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_file = os.path.join(tmp_dir, "test_video.mp4")
            
            # Create original dataset
            original_dataset = SplitDataset()
            original_dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:30", "Comment1"))
            original_dataset.add_split(SplitInfo("2", "file2", "Title2", "00:03:00", "Comment2"))
            
            # Save dataset
            csv_path = save_split_dataset(original_dataset, input_file)
            
            # Load dataset
            loaded_dataset = load_split_dataset(input_file)
            
            assert len(loaded_dataset.splits) == 2
            assert loaded_dataset.splits[0].id == "1"
            assert loaded_dataset.splits[0].filename == "file1"
            assert loaded_dataset.splits[1].id == "2"
            assert loaded_dataset.splits[1].filename == "file2"


class TestValidateCsvStructure:
    """Tests for validate_csv_structure function."""
    
    def test_validate_csv_not_exists(self):
        """Test validation when CSV file doesn't exist."""
        is_valid, error = validate_csv_structure("/nonexistent/file.csv")
        assert is_valid is False
        assert "CSV file not found" in error
    
    def test_validate_csv_empty_file(self):
        """Test validation with empty CSV file."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as csv_file:
            csv_path = csv_file.name
        
        try:
            is_valid, error = validate_csv_structure(csv_path)
            assert is_valid is False
            assert "CSV file is empty" in error
            
        finally:
            os.unlink(csv_path)
    
    def test_validate_csv_missing_columns(self):
        """Test validation with missing columns."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(["ID", "ファイル名"])  # Missing columns
            csv_path = csv_file.name
        
        try:
            is_valid, error = validate_csv_structure(csv_path)
            assert is_valid is False
            assert "Missing columns" in error
            assert "タイトル" in error
            assert "終了時刻" in error
            assert "コメント" in error
            
        finally:
            os.unlink(csv_path)
    
    def test_validate_csv_no_data_rows(self):
        """Test validation with only header row."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(COLUMN_NAMES)  # Only header
            csv_path = csv_file.name
        
        try:
            is_valid, error = validate_csv_structure(csv_path)
            assert is_valid is False
            assert "CSV file has no data rows" in error
            
        finally:
            os.unlink(csv_path)
    
    def test_validate_csv_valid_structure(self):
        """Test validation with valid CSV structure."""
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode='w', encoding='utf-8') as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(COLUMN_NAMES)
            writer.writerow(["1", "file1", "Title1", "00:01:30", "Comment1"])
            csv_path = csv_file.name
        
        try:
            is_valid, error = validate_csv_structure(csv_path)
            assert is_valid is True
            assert error is None
            
        finally:
            os.unlink(csv_path)
