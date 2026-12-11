"""
Tests for splitter.core.validators module.
"""

import pytest
from splitter.core.data.validators import (
    validate_unique_fields,
    validate_time_order,
    validate_time_format,
    validate_required_fields,
    validate_split_data
)


class TestValidateUniqueFields:
    """Tests for validate_unique_fields function."""
    
    def test_empty_list(self):
        """Test validation with empty list."""
        is_valid, error = validate_unique_fields([], 0)
        assert is_valid is True
        assert error is None
    
    def test_invalid_index(self):
        """Test validation with invalid index."""
        data = [{"ID": "1", "ファイル名": "file1", "タイトル": "Title1"}]
        
        # Negative index
        is_valid, error = validate_unique_fields(data, -1)
        assert is_valid is True
        assert error is None
        
        # Index out of range
        is_valid, error = validate_unique_fields(data, 5)
        assert is_valid is True
        assert error is None
    
    def test_empty_id_skips_validation(self):
        """Test that empty ID skips validation."""
        data = [
            {"ID": "", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"}
        ]
        
        is_valid, error = validate_unique_fields(data, 0)
        assert is_valid is True
        assert error is None
    
    def test_no_duplicates(self):
        """Test validation with no duplicates."""
        data = [
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "2", "ファイル名": "file2", "タイトル": "Title2"},
            {"ID": "3", "ファイル名": "file3", "タイトル": "Title3"}
        ]
        
        for i in range(len(data)):
            is_valid, error = validate_unique_fields(data, i)
            assert is_valid is True
            assert error is None
    
    def test_duplicate_id(self):
        """Test validation with duplicate ID."""
        data = [
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "1", "ファイル名": "file2", "タイトル": "Title2"}
        ]
        
        is_valid, error = validate_unique_fields(data, 1)
        assert is_valid is False
        assert "IDが重複しています" in error
    
    def test_duplicate_filename(self):
        """Test validation with duplicate filename."""
        data = [
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "2", "ファイル名": "file1", "タイトル": "Title2"}
        ]
        
        is_valid, error = validate_unique_fields(data, 1)
        assert is_valid is False
        assert "ファイル名が重複しています" in error
    
    def test_duplicate_title(self):
        """Test validation with duplicate title."""
        data = [
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "2", "ファイル名": "file2", "タイトル": "Title1"}
        ]
        
        is_valid, error = validate_unique_fields(data, 1)
        assert is_valid is False
        assert "タイトルが重複しています" in error
    
    def test_multiple_duplicates(self):
        """Test validation with multiple duplicate fields."""
        data = [
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"},
            {"ID": "1", "ファイル名": "file1", "タイトル": "Title1"}
        ]
        
        is_valid, error = validate_unique_fields(data, 1)
        assert is_valid is False
        assert "IDが重複しています" in error
        assert "ファイル名が重複しています" in error
        assert "タイトルが重複しています" in error


class TestValidateTimeOrder:
    """Tests for validate_time_order function."""
    
    def test_empty_list(self):
        """Test validation with empty list."""
        is_valid, error = validate_time_order([])
        assert is_valid is True
        assert error is None
    
    def test_single_item(self):
        """Test validation with single item."""
        data = [{"終了時刻": "00:01:00"}]
        is_valid, error = validate_time_order(data)
        assert is_valid is True
        assert error is None
    
    def test_correctly_ordered(self):
        """Test validation with correctly ordered times."""
        data = [
            {"終了時刻": "00:01:00"},
            {"終了時刻": "00:02:00"},
            {"終了時刻": "00:03:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is True
        assert error is None
    
    def test_incorrectly_ordered(self):
        """Test validation with incorrectly ordered times."""
        data = [
            {"終了時刻": "00:02:00"},
            {"終了時刻": "00:01:00"},
            {"終了時刻": "00:03:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is False
        assert "時刻が正しくソートされていません" in error
        assert "行 1: 00:02:00 と 行 2: 00:01:00 の順序が逆です" in error
    
    def test_missing_time(self):
        """Test validation with missing time values."""
        data = [
            {"終了時刻": "00:01:00"},
            {"終了時刻": ""},
            {"終了時刻": "00:03:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is True
        assert error is None
    
    def test_invalid_time_format(self):
        """Test validation with invalid time format."""
        data = [
            {"終了時刻": "00:01:00"},
            {"終了時刻": "invalid"},
            {"終了時刻": "00:03:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is False
        assert "無効な時刻形式です" in error
    
    def test_invalid_time_values(self):
        """Test validation with invalid time values."""
        data = [
            {"終了時刻": "00:01:00"},
            {"終了時刻": "00:60:00"},  # Invalid minutes
            {"終了時刻": "00:03:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is False
        assert "無効な時刻値です" in error
    
    def test_equal_times_allowed(self):
        """Test that equal times are allowed."""
        data = [
            {"終了時刻": "00:01:00"},
            {"終了時刻": "00:01:00"},
            {"終了時刻": "00:02:00"}
        ]
        
        is_valid, error = validate_time_order(data)
        assert is_valid is True
        assert error is None


class TestValidateTimeFormat:
    """Tests for validate_time_format function."""
    
    def test_valid_formats(self):
        """Test validation with valid time formats."""
        valid_times = [
            "00:00:00",
            "23:59:59",
            "12:30:45",
            "01:02:03"
        ]
        
        for time_str in valid_times:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is True
            assert error is None
    
    def test_empty_string(self):
        """Test validation with empty string."""
        is_valid, error = validate_time_format("")
        assert is_valid is False
        assert "時刻が空です" in error
    
    def test_invalid_format(self):
        """Test validation with invalid format."""
        invalid_formats = [
            "1:30",  # Missing seconds
            "01:02:03:04",  # Too many parts
            "invalid",  # Not a time
            "12:30",  # Missing seconds
            "12",  # Only hours
        ]
        
        for time_str in invalid_formats:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is False
            assert "無効な時刻形式です" in error or "HH:MM:SS形式である必要があります" in error
    
    def test_invalid_hour(self):
        """Test validation with invalid hour values."""
        invalid_hours = ["24:00:00", "25:30:45", "-1:00:00"]
        
        for time_str in invalid_hours:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is False
            assert "無効な時間値です" in error
    
    def test_invalid_minute(self):
        """Test validation with invalid minute values."""
        invalid_minutes = ["12:60:00", "12:61:30", "12:-1:00"]
        
        for time_str in invalid_minutes:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is False
            assert "無効な分値です" in error
    
    def test_invalid_second(self):
        """Test validation with invalid second values."""
        invalid_seconds = ["12:30:60", "12:30:61", "12:30:-1"]
        
        for time_str in invalid_seconds:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is False
            assert "無効な秒値です" in error
    
    def test_non_numeric_values(self):
        """Test validation with non-numeric values."""
        non_numeric = ["aa:bb:cc", "12:30:ss", "hh:30:45"]
        
        for time_str in non_numeric:
            is_valid, error = validate_time_format(time_str)
            assert is_valid is False
            assert "時刻に数値以外が含まれています" in error


class TestValidateRequiredFields:
    """Tests for validate_required_fields function."""
    
    def test_all_fields_present(self):
        """Test validation with all required fields present."""
        data = {
            "ID": "1",
            "ファイル名": "file1",
            "終了時刻": "00:01:00"
        }
        
        errors = validate_required_fields(data)
        assert len(errors) == 0
    
    def test_missing_id(self):
        """Test validation with missing ID."""
        data = {
            "ファイル名": "file1",
            "終了時刻": "00:01:00"
        }
        
        errors = validate_required_fields(data)
        assert "IDが必要です" in errors
    
    def test_missing_filename(self):
        """Test validation with missing filename."""
        data = {
            "ID": "1",
            "終了時刻": "00:01:00"
        }
        
        errors = validate_required_fields(data)
        assert "ファイル名が必要です" in errors
    
    def test_missing_end_time(self):
        """Test validation with missing end time."""
        data = {
            "ID": "1",
            "ファイル名": "file1"
        }
        
        errors = validate_required_fields(data)
        assert "終了時刻が必要です" in errors
    
    def test_empty_values(self):
        """Test validation with empty values."""
        data = {
            "ID": "",
            "ファイル名": "",
            "終了時刻": ""
        }
        
        errors = validate_required_fields(data)
        assert len(errors) == 3
        assert "IDが必要です" in errors
        assert "ファイル名が必要です" in errors
        assert "終了時刻が必要です" in errors


class TestValidateSplitData:
    """Tests for validate_split_data function."""
    
    def test_valid_data(self):
        """Test validation with valid data."""
        data = {
            "ID": "1",
            "ファイル名": "file1",
            "終了時刻": "00:01:00"
        }
        
        errors = validate_split_data(data)
        assert len(errors) == 0
    
    def test_missing_required_fields(self):
        """Test validation with missing required fields."""
        data = {
            "タイトル": "Title1"
        }
        
        errors = validate_split_data(data)
        assert "IDが必要です" in errors
        assert "ファイル名が必要です" in errors
        assert "終了時刻が必要です" in errors
    
    def test_invalid_time_format(self):
        """Test validation with invalid time format."""
        data = {
            "ID": "1",
            "ファイル名": "file1",
            "終了時刻": "invalid_time"
        }
        
        errors = validate_split_data(data)
        assert any("無効な時刻形式です" in error for error in errors)
    
    def test_valid_data_with_optional_fields(self):
        """Test validation with valid data including optional fields."""
        data = {
            "ID": "1",
            "ファイル名": "file1",
            "タイトル": "Title1",
            "終了時刻": "00:01:00",
            "コメント": "Test comment"
        }
        
        errors = validate_split_data(data)
        assert len(errors) == 0