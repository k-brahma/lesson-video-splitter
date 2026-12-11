"""
Data models for the uploader application.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path


@dataclass
class UploadDataInfo:
    """Data model for upload information."""
    
    # Basic information
    title: str
    course: str
    view_order: int
    
    # File paths
    movie: Optional[str] = None
    thumbnail: Optional[str] = None
    
    # Comments
    list_comment: str = ""
    free_comment: str = ""
    detail_comment: str = ""
    admin_memo: str = ""
    
    # Flags
    is_free: bool = False
    is_active: bool = True
    reviewed: bool = False
    
    # Status
    status: str = ""
    result_detail: str = ""
    updated: Optional[str] = None
    
    def __post_init__(self):
        """Validate and normalize data after initialization."""
        # Ensure view_order is an integer
        if isinstance(self.view_order, str):
            try:
                self.view_order = int(self.view_order)
            except ValueError:
                raise ValueError(f"view_order must be a valid integer, got: {self.view_order}")
        
        # Normalize boolean values
        for attr in ['is_free', 'is_active', 'reviewed']:
            value = getattr(self, attr)
            if isinstance(value, str):
                setattr(self, attr, value.lower() in ['true', '1', 'yes'])
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for CSV export."""
        return {
            'title': self.title,
            'course': self.course,
            'view_order': self.view_order,
            'movie': self.movie or '',
            'thumbnail': self.thumbnail or '',
            'list_comment': self.list_comment,
            'free_comment': self.free_comment,
            'detail_comment': self.detail_comment,
            'admin_memo': self.admin_memo,
            'is_free': str(self.is_free),
            'is_active': str(self.is_active),
            'reviewed': str(self.reviewed),
            'status': self.status,
            'result_detail': self.result_detail,
            'updated': self.updated or ''
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'UploadDataInfo':
        """Create instance from dictionary."""
        # Handle missing required fields
        if 'title' not in data or not data['title']:
            raise ValueError("title is required")
        if 'course' not in data or not data['course']:
            raise ValueError("course is required")
        if 'view_order' not in data or data['view_order'] == '':
            raise ValueError("view_order is required")
        
        # Convert empty strings to None for optional fields
        for field_name in ['movie', 'thumbnail', 'updated']:
            if field_name in data and data[field_name] == '':
                data[field_name] = None
        
        return cls(**data)
    
    def validate_files(self) -> List[str]:
        """Validate file paths exist."""
        errors = []
        
        if not self.movie:
            errors.append("Movie file is required")
        else:
            movie_path = Path(self.movie)
            if not movie_path.is_file():
                errors.append(f"Movie file not found: {self.movie}")
        
        if not self.thumbnail:
            errors.append("Thumbnail file is required")
        else:
            thumbnail_path = Path(self.thumbnail)
            if not thumbnail_path.is_file():
                errors.append(f"Thumbnail file not found: {self.thumbnail}")
        
        return errors


@dataclass
class FileValidationResult:
    """Result of file validation checks."""
    duplicates: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    required_fields: List[str] = field(default_factory=list)
    
    @property
    def has_errors(self) -> bool:
        """Check if any errors exist."""
        return bool(self.duplicates or self.missing or self.required_fields)
    
    def format_message(self, is_upload: bool = False) -> str:
        """Format validation results as a user-friendly message."""
        message = "以下の問題が見つかりました:\n\n" if is_upload else ""
        
        if self.duplicates:
            prefix = "重複ファイル" if is_upload else "重複ファイルが見つかりました"
            message += f"{prefix}:\n" + "\n".join(self.duplicates) + "\n\n"
        
        if self.missing:
            prefix = "存在しないファイル" if is_upload else "ファイルが見つかりません"
            message += f"{prefix}:\n" + "\n".join(self.missing) + "\n\n"
        
        if self.required_fields:
            prefix = "必須フィールドが入力されていません"
            message += f"{prefix}:\n" + "\n".join(self.required_fields)
            if is_upload:
                message += "\n\n"
        
        if is_upload:
            message += "アップロードを続行しますか？"
        
        return message


@dataclass
class CourseInfo:
    """Course information from API."""
    course_id: str
    course_title: str
    max_page_view_order: int
    max_page_title: str
    
    @property
    def next_view_order(self) -> int:
        """Get the next available view order."""
        return self.max_page_view_order + 1


@dataclass
class ConnectionTestResult:
    """Result of connection test."""
    success: bool
    message: str
    status_code: Optional[int] = None
