"""
Data management functionality for CSV operations.
"""
import csv
import os
import pandas as pd
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime
import logging

from .models import UploadDataInfo

logger = logging.getLogger(__name__)


# Column names definition
COLUMN_NAMES = [
    "updated",
    "course",
    "title",
    "list_comment",
    "free_comment",
    "detail_comment",
    "admin_memo",
    "is_free",
    "view_order",
    "is_active",
    "reviewed",
    "movie",
    "thumbnail",
    "status",
    "result_detail",
]


class DataManager:
    """Manages CSV data operations for upload information."""
    
    def __init__(self, csv_path: Optional[str] = None):
        """Initialize DataManager with optional CSV file path."""
        self.csv_path = csv_path
        self.data_list: List[UploadDataInfo] = []
        if csv_path:
            self.load_csv(csv_path)
    
    def load_csv(self, filename: str) -> List[Dict[str, Any]]:
        """Load data from CSV file."""
        self.csv_path = filename
        logger.info(f"Loading CSV from: {filename}")
        
        if os.path.exists(filename):
            try:
                df = pd.read_csv(filename, encoding="utf-8")
                # Convert DataFrame to list of dictionaries
                dict_list = df.to_dict('records')
                
                # Convert to UploadDataInfo objects
                self.data_list = []
                for row_dict in dict_list:
                    try:
                        # Handle NaN values
                        for key, value in row_dict.items():
                            if pd.isna(value):
                                row_dict[key] = '' if key in ['status', 'result_detail', 'updated'] else None
                        
                        # Handle empty course - use DEFAULT_COURSE from environment or 'default'
                        if not row_dict.get('course'):
                            row_dict['course'] = os.getenv('DEFAULT_COURSE', 'default')
                            logger.info(f"Empty course replaced with: {row_dict['course']}")
                        
                        upload_info = UploadDataInfo.from_dict(row_dict)
                        self.data_list.append(upload_info)
                    except ValueError as e:
                        logger.warning(f"Skipping invalid row: {e}")
                        logger.info(f"Row data: {row_dict}")
                        continue
                
                logger.info(f"Loaded {len(self.data_list)} records from {filename}")
            except Exception as e:
                logger.error(f"Error loading CSV: {e}")
                self.data_list = []
        else:
            # Create empty data structure
            logger.info(f"CSV file not found, creating empty data list: {filename}")
            self.data_list = []
        
        return self.get_dict_list()
    
    def save_csv(self, filename: Optional[str] = None) -> None:
        """Save data to CSV file."""
        if filename:
            self.csv_path = filename
        
        if not self.csv_path:
            raise ValueError("No CSV file path specified")
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        
        # Convert to DataFrame and save
        dict_list = [item.to_dict() for item in self.data_list]
        df = pd.DataFrame(dict_list, columns=COLUMN_NAMES)
        
        # Ensure required columns exist
        for col in ['status', 'result_detail', 'updated']:
            if col not in df.columns:
                df[col] = ''
        
        df.to_csv(self.csv_path, index=False, encoding='utf-8')
        logger.info(f"Saved {len(self.data_list)} records to {self.csv_path}")
    
    def add_item(self, item: UploadDataInfo) -> int:
        """Add new item and return its index."""
        self.data_list.append(item)
        return len(self.data_list) - 1
    
    def update_item(self, index: int, item: UploadDataInfo) -> None:
        """Update item at specified index."""
        if 0 <= index < len(self.data_list):
            self.data_list[index] = item
        else:
            raise IndexError(f"Index {index} out of range")
    
    def delete_item(self, index: int) -> None:
        """Delete item at specified index."""
        if 0 <= index < len(self.data_list):
            del self.data_list[index]
        else:
            raise IndexError(f"Index {index} out of range")
    
    def clear_all(self) -> None:
        """Clear all data."""
        self.data_list.clear()
    
    def get_item(self, index: int) -> Optional[UploadDataInfo]:
        """Get item at specified index."""
        if 0 <= index < len(self.data_list):
            return self.data_list[index]
        return None
    
    def get_dict_list(self) -> List[Dict[str, Any]]:
        """Get data as list of dictionaries."""
        return [item.to_dict() for item in self.data_list]
    
    def sort_by_view_order(self) -> None:
        """Sort data by view_order and movie name."""
        self.data_list.sort(
            key=lambda x: (x.view_order, x.movie or '')
        )
    
    def filter_for_upload(self) -> List[UploadDataInfo]:
        """Get items that haven't been successfully uploaded."""
        return [item for item in self.data_list if item.status != "成功"]
    
    def update_upload_status(self, title: str, success: bool, message: str) -> None:
        """Update upload status for an item by title."""
        for item in self.data_list:
            if item.title == title:
                item.status = "成功" if success else "失敗"
                item.result_detail = message
                item.updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                break
    
    def import_from_csv(self, csv_path: str, default_course: str, 
                       base_view_order: int, view_order_interval: int,
                       row_offset: int = 0) -> List[UploadDataInfo]:
        """Import data from external CSV file."""
        imported_items = []
        
        try:
            # Read CSV
            df = pd.read_csv(csv_path, encoding="utf-8", engine="python")
            df = df.fillna("")
            
            # Get results directory
            results_dir = Path(csv_path).parent / "results"
            if not results_dir.exists():
                logger.error(f"Results directory not found: {results_dir}")
                return []
            
            # Process each row
            for i, (_, row) in enumerate(df.iterrows()):
                view_order = base_view_order + ((row_offset + i) * view_order_interval)
                
                # Find movie file
                movie_file = results_dir / row.get("ファイル名", "")
                if not movie_file.suffix == ".mp4":
                    movie_file = movie_file.with_suffix(".mp4")
                
                # Find thumbnail
                thumbnail_dir = results_dir / movie_file.stem
                thumbnail_files = sorted(thumbnail_dir.glob("*.png"))
                thumbnail_file = None
                
                if thumbnail_files:
                    # Rename first thumbnail to match movie name
                    thumbnail_file = thumbnail_dir / f"{movie_file.stem}.png"
                    if not thumbnail_file.exists() and thumbnail_files[0].exists():
                        thumbnail_files[0].rename(thumbnail_file)
                
                # Create UploadDataInfo
                item = UploadDataInfo(
                    title=row.get("タイトル", ""),
                    course=default_course,
                    view_order=view_order,
                    movie=str(movie_file) if movie_file.exists() else None,
                    thumbnail=str(thumbnail_file) if thumbnail_file and thumbnail_file.exists() else None,
                    list_comment=row.get("コメント", ""),
                    free_comment=row.get("コメント", ""),
                    detail_comment=row.get("コメント", ""),
                    updated=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                )
                
                imported_items.append(item)
                
        except Exception as e:
            logger.error(f"Error importing CSV {csv_path}: {e}")
        
        return imported_items
    
    def __len__(self) -> int:
        """Return number of items."""
        return len(self.data_list)
    
    def __getitem__(self, index: int) -> UploadDataInfo:
        """Get item by index."""
        return self.data_list[index]