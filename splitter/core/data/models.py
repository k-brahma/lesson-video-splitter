"""
Data models for the splitter application.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any

from .schema import (
    COLUMN_COMMENT,
    COLUMN_CONFIDENCE,
    COLUMN_END_TIME,
    COLUMN_FILENAME,
    COLUMN_ID,
    COLUMN_TITLE,
)


@dataclass
class SplitInfo:
    """Information about a single split segment."""
    
    id: str
    filename: str
    title: str
    end_time: str
    comment: str = ""
    confidence: str = ""
    
    def to_dict(self) -> Dict[str, str]:
        """Convert to dictionary representation."""
        return {
            COLUMN_ID: self.id,
            COLUMN_FILENAME: self.filename,
            COLUMN_TITLE: self.title,
            COLUMN_END_TIME: self.end_time,
            COLUMN_COMMENT: self.comment,
            COLUMN_CONFIDENCE: self.confidence,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, str]) -> 'SplitInfo':
        """Create instance from dictionary."""
        return cls(
            id=data.get(COLUMN_ID, ""),
            filename=data.get(COLUMN_FILENAME, ""),
            title=data.get(COLUMN_TITLE, ""),
            end_time=data.get(COLUMN_END_TIME, ""),
            comment=data.get(COLUMN_COMMENT, ""),
            confidence=data.get(COLUMN_CONFIDENCE, ""),
        )
    
    def validate(self) -> List[str]:
        """Validate the split info and return list of errors."""
        errors = []
        
        if not self.id:
            errors.append("IDが必要です")
        
        if not self.filename:
            errors.append("ファイル名が必要です")
        
        if not self.end_time:
            errors.append("終了時刻が必要です")
        else:
            # Validate time format
            try:
                self.parse_time()
            except ValueError:
                errors.append(f"無効な時刻形式です: {self.end_time}")
        
        return errors
    
    def parse_time(self) -> int:
        """Parse time string to seconds."""
        parts = self.end_time.split(":")
        if len(parts) != 3:
            raise ValueError(f"Invalid time format: {self.end_time}")
        
        try:
            hours, minutes, seconds = map(int, parts)
            
            # Validate time values
            if not (0 <= minutes <= 59):
                raise ValueError(f"Invalid minutes: {minutes}")
            if not (0 <= seconds <= 59):
                raise ValueError(f"Invalid seconds: {seconds}")
            
            return hours * 3600 + minutes * 60 + seconds
        except ValueError as e:
            if "invalid literal" in str(e):
                raise ValueError(f"Invalid time format: {self.end_time}")
            raise


@dataclass
class SplitDataset:
    """Collection of split information."""
    
    splits: List[SplitInfo] = field(default_factory=list)
    
    def add_split(self, split_info: SplitInfo) -> None:
        """Add a split to the dataset."""
        self.splits.append(split_info)
    
    def remove_split(self, index: int) -> None:
        """Remove a split by index."""
        if 0 <= index < len(self.splits):
            del self.splits[index]
    
    def get_split(self, index: int) -> SplitInfo:
        """Get a split by index."""
        if 0 <= index < len(self.splits):
            return self.splits[index]
        raise IndexError(f"Index {index} out of range")
    
    def update_split(self, index: int, split_info: SplitInfo) -> None:
        """Update a split at given index."""
        if 0 <= index < len(self.splits):
            self.splits[index] = split_info
        else:
            raise IndexError(f"Index {index} out of range")
    
    def to_list(self) -> List[Dict[str, str]]:
        """Convert to list of dictionaries."""
        return [split.to_dict() for split in self.splits]
    
    @classmethod
    def from_list(cls, data_list: List[Dict[str, str]]) -> 'SplitDataset':
        """Create instance from list of dictionaries."""
        dataset = cls()
        for data in data_list:
            dataset.add_split(SplitInfo.from_dict(data))
        return dataset
    
    def validate_all(self) -> Dict[int, List[str]]:
        """Validate all splits and return errors by index."""
        errors = {}
        for i, split in enumerate(self.splits):
            split_errors = split.validate()
            if split_errors:
                errors[i] = split_errors
        return errors
