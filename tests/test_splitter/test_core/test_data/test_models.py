"""
Tests for splitter.core.models module.
"""

import pytest
from splitter.core.data.models import SplitInfo, SplitDataset


class TestSplitInfo:
    """Tests for SplitInfo class."""
    
    def test_creation(self):
        """Test basic creation of SplitInfo."""
        split = SplitInfo(
            id="1",
            filename="test_file",
            title="Test Title",
            end_time="00:01:30",
            comment="Test comment"
        )
        
        assert split.id == "1"
        assert split.filename == "test_file"
        assert split.title == "Test Title"
        assert split.end_time == "00:01:30"
        assert split.comment == "Test comment"
        assert split.confidence == ""
    
    def test_to_dict(self):
        """Test conversion to dictionary."""
        split = SplitInfo(
            id="1",
            filename="test_file",
            title="Test Title",
            end_time="00:01:30",
            comment="Test comment"
        )
        
        result = split.to_dict()
        
        assert result == {
            "ID": "1",
            "ファイル名": "test_file",
            "タイトル": "Test Title",
            "終了時刻": "00:01:30",
            "コメント": "Test comment",
            "confidence": "",
        }
    
    def test_from_dict(self):
        """Test creation from dictionary."""
        data = {
            "ID": "1",
            "ファイル名": "test_file",
            "タイトル": "Test Title",
            "終了時刻": "00:01:30",
            "コメント": "Test comment",
            "confidence": "high",
        }
        
        split = SplitInfo.from_dict(data)
        
        assert split.id == "1"
        assert split.filename == "test_file"
        assert split.title == "Test Title"
        assert split.end_time == "00:01:30"
        assert split.comment == "Test comment"
        assert split.confidence == "high"
    
    def test_from_dict_with_missing_fields(self):
        """Test creation from dictionary with missing fields."""
        data = {
            "ID": "1",
            "ファイル名": "test_file",
            "終了時刻": "00:01:30"
        }
        
        split = SplitInfo.from_dict(data)
        
        assert split.id == "1"
        assert split.filename == "test_file"
        assert split.title == ""
        assert split.end_time == "00:01:30"
        assert split.comment == ""
        assert split.confidence == ""
    
    def test_parse_time_valid(self):
        """Test parsing valid time strings."""
        test_cases = [
            ("00:00:00", 0),
            ("00:01:00", 60),
            ("01:00:00", 3600),
            ("01:02:03", 3723),
            ("10:30:45", 37845)
        ]
        
        for time_str, expected_seconds in test_cases:
            split = SplitInfo(
                id="1",
                filename="test",
                title="Test",
                end_time=time_str
            )
            assert split.parse_time() == expected_seconds
    
    def test_parse_time_invalid(self):
        """Test parsing invalid time strings."""
        invalid_times = [
            "1:30",  # Missing seconds
            "01:60:00",  # Invalid minutes
            "01:00:60",  # Invalid seconds
            "invalid",  # Not a time
            "01:02:03:04",  # Too many parts
            "",  # Empty string
        ]
        
        for time_str in invalid_times:
            split = SplitInfo(
                id="1",
                filename="test",
                title="Test",
                end_time=time_str
            )
            with pytest.raises(ValueError):
                split.parse_time()
    
    def test_validate_valid(self):
        """Test validation of valid SplitInfo."""
        split = SplitInfo(
            id="1",
            filename="test_file",
            title="Test Title",
            end_time="00:01:30"
        )
        
        errors = split.validate()
        assert len(errors) == 0
    
    def test_validate_missing_required_fields(self):
        """Test validation with missing required fields."""
        # Missing ID
        split = SplitInfo(id="", filename="test", title="Test", end_time="00:01:00")
        errors = split.validate()
        assert "IDが必要です" in errors
        
        # Missing filename
        split = SplitInfo(id="1", filename="", title="Test", end_time="00:01:00")
        errors = split.validate()
        assert "ファイル名が必要です" in errors
        
        # Missing end_time
        split = SplitInfo(id="1", filename="test", title="Test", end_time="")
        errors = split.validate()
        assert "終了時刻が必要です" in errors
    
    def test_validate_invalid_time_format(self):
        """Test validation with invalid time format."""
        split = SplitInfo(
            id="1",
            filename="test",
            title="Test",
            end_time="invalid_time"
        )
        
        errors = split.validate()
        assert any("無効な時刻形式です" in error for error in errors)


class TestSplitDataset:
    """Tests for SplitDataset class."""
    
    def test_creation(self):
        """Test basic creation of SplitDataset."""
        dataset = SplitDataset()
        assert dataset.splits == []
    
    def test_add_split(self):
        """Test adding splits to dataset."""
        dataset = SplitDataset()
        split1 = SplitInfo("1", "file1", "Title1", "00:01:00")
        split2 = SplitInfo("2", "file2", "Title2", "00:02:00")
        
        dataset.add_split(split1)
        dataset.add_split(split2)
        
        assert len(dataset.splits) == 2
        assert dataset.splits[0] == split1
        assert dataset.splits[1] == split2
    
    def test_remove_split(self):
        """Test removing splits from dataset."""
        dataset = SplitDataset()
        split1 = SplitInfo("1", "file1", "Title1", "00:01:00")
        split2 = SplitInfo("2", "file2", "Title2", "00:02:00")
        
        dataset.add_split(split1)
        dataset.add_split(split2)
        dataset.remove_split(0)
        
        assert len(dataset.splits) == 1
        assert dataset.splits[0] == split2
    
    def test_remove_split_invalid_index(self):
        """Test removing split with invalid index."""
        dataset = SplitDataset()
        dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:00"))
        
        # Should not raise exception
        dataset.remove_split(5)
        dataset.remove_split(-1)
        
        # Original split should still be there
        assert len(dataset.splits) == 1
    
    def test_get_split(self):
        """Test getting split by index."""
        dataset = SplitDataset()
        split1 = SplitInfo("1", "file1", "Title1", "00:01:00")
        split2 = SplitInfo("2", "file2", "Title2", "00:02:00")
        
        dataset.add_split(split1)
        dataset.add_split(split2)
        
        assert dataset.get_split(0) == split1
        assert dataset.get_split(1) == split2
    
    def test_get_split_invalid_index(self):
        """Test getting split with invalid index."""
        dataset = SplitDataset()
        dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:00"))
        
        with pytest.raises(IndexError):
            dataset.get_split(5)
        
        with pytest.raises(IndexError):
            dataset.get_split(-1)
    
    def test_update_split(self):
        """Test updating split at index."""
        dataset = SplitDataset()
        split1 = SplitInfo("1", "file1", "Title1", "00:01:00")
        split2 = SplitInfo("2", "file2", "Title2", "00:02:00")
        split3 = SplitInfo("3", "file3", "Title3", "00:03:00")
        
        dataset.add_split(split1)
        dataset.add_split(split2)
        
        dataset.update_split(1, split3)
        
        assert dataset.splits[0] == split1
        assert dataset.splits[1] == split3
    
    def test_update_split_invalid_index(self):
        """Test updating split with invalid index."""
        dataset = SplitDataset()
        dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:00"))
        
        with pytest.raises(IndexError):
            dataset.update_split(5, SplitInfo("2", "file2", "Title2", "00:02:00"))
    
    def test_to_list(self):
        """Test conversion to list of dictionaries."""
        dataset = SplitDataset()
        dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:00", "Comment1"))
        dataset.add_split(SplitInfo("2", "file2", "Title2", "00:02:00", "Comment2"))
        
        result = dataset.to_list()
        
        assert result == [
            {
                "ID": "1",
                "ファイル名": "file1",
                "タイトル": "Title1",
                "終了時刻": "00:01:00",
                "コメント": "Comment1",
                "confidence": "",
            },
            {
                "ID": "2",
                "ファイル名": "file2",
                "タイトル": "Title2",
                "終了時刻": "00:02:00",
                "コメント": "Comment2",
                "confidence": "",
            }
        ]
    
    def test_from_list(self):
        """Test creation from list of dictionaries."""
        data_list = [
            {
                "ID": "1",
                "ファイル名": "file1",
                "タイトル": "Title1",
                "終了時刻": "00:01:00",
                "コメント": "Comment1",
                "confidence": "medium",
            },
            {
                "ID": "2",
                "ファイル名": "file2",
                "タイトル": "Title2",
                "終了時刻": "00:02:00",
                "コメント": "Comment2",
                "confidence": "low",
            }
        ]
        
        dataset = SplitDataset.from_list(data_list)
        
        assert len(dataset.splits) == 2
        assert dataset.splits[0].id == "1"
        assert dataset.splits[0].filename == "file1"
        assert dataset.splits[0].confidence == "medium"
        assert dataset.splits[1].id == "2"
        assert dataset.splits[1].filename == "file2"
        assert dataset.splits[1].confidence == "low"
    
    def test_validate_all(self):
        """Test validation of all splits."""
        dataset = SplitDataset()
        dataset.add_split(SplitInfo("1", "file1", "Title1", "00:01:00"))  # Valid
        dataset.add_split(SplitInfo("", "file2", "Title2", "00:02:00"))   # Missing ID
        dataset.add_split(SplitInfo("3", "", "Title3", "00:03:00"))       # Missing filename
        dataset.add_split(SplitInfo("4", "file4", "Title4", "invalid"))   # Invalid time
        
        errors = dataset.validate_all()
        
        assert 0 not in errors  # First split is valid
        assert 1 in errors and "IDが必要です" in errors[1]
        assert 2 in errors and "ファイル名が必要です" in errors[2]
        assert 3 in errors and any("無効な時刻形式です" in e for e in errors[3])
