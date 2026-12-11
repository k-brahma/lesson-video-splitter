"""
File validation functionality for upload data.
"""
import os
import glob
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from collections import defaultdict

from ..data.models import UploadDataInfo, FileValidationResult

logger = logging.getLogger(__name__)


class FileValidator:
    """Validates files for upload data."""
    
    def __init__(self, data_list: List[UploadDataInfo]):
        """Initialize validator with data list."""
        self.data_list = data_list
        self.movie_files: Dict[str, List[int]] = defaultdict(list)
        self.thumbnail_files: Dict[str, List[int]] = defaultdict(list)
        self._collect_file_references()
    
    def _collect_file_references(self) -> None:
        """Collect all file references from data list."""
        for i, item in enumerate(self.data_list):
            if item.movie:
                self.movie_files[item.movie].append(i)
            if item.thumbnail:
                self.thumbnail_files[item.thumbnail].append(i)
    
    def validate_all(self) -> FileValidationResult:
        """Perform all validation checks."""
        result = FileValidationResult()
        
        # Check for duplicates
        result.duplicates = self._check_duplicates()
        
        # Check for missing files
        result.missing = self._check_file_existence()
        
        # Check required fields
        result.required_fields = self._check_required_fields()
        
        return result
    
    def _check_duplicates(self) -> List[str]:
        """Check for duplicate file references."""
        duplicates = []
        
        # Check movie duplicates
        for file_path, indices in self.movie_files.items():
            if len(indices) > 1:
                row_nums = ', '.join(str(i + 1) for i in indices)
                duplicates.append(f"Movie file '{file_path}' is used in rows: {row_nums}")
        
        # Check thumbnail duplicates
        for file_path, indices in self.thumbnail_files.items():
            if len(indices) > 1:
                row_nums = ', '.join(str(i + 1) for i in indices)
                duplicates.append(f"Thumbnail file '{file_path}' is used in rows: {row_nums}")
        
        return duplicates
    
    def _check_file_existence(self) -> List[str]:
        """Check if all referenced files exist."""
        missing = []
        
        for i, item in enumerate(self.data_list):
            # Check movie file
            if item.movie:
                exists, alt_path = self._check_path_exists(item.movie, "Movie")
                if not exists:
                    missing.append(f"Movie file not found (row {i + 1}): {item.movie}")
                elif alt_path:
                    # Update path if alternative found
                    item.movie = alt_path
            
            # Check thumbnail file
            if item.thumbnail:
                exists, alt_path = self._check_thumbnail_with_alternatives(
                    item.thumbnail, item.movie, i
                )
                if not exists:
                    missing.append(f"Thumbnail file not found (row {i + 1}): {item.thumbnail}")
                elif alt_path:
                    # Update path if alternative found
                    item.thumbnail = alt_path
        
        return missing
    
    def _check_required_fields(self) -> List[str]:
        """Check if all required fields are present."""
        missing_fields = []
        
        for i, item in enumerate(self.data_list):
            # Check view_order
            if not item.view_order:
                missing_fields.append(
                    f"view_order is required (row {i + 1}): タイトル={item.title or '不明'}"
                )
            
            # Check title
            if not item.title:
                missing_fields.append(f"title is required (row {i + 1})")
            
            # Check course
            if not item.course:
                missing_fields.append(
                    f"course is required (row {i + 1}): タイトル={item.title or '不明'}"
                )
            
            # Check upload files
            if not item.movie:
                missing_fields.append(
                    f"movie is required (row {i + 1}): タイトル={item.title or '不明'}"
                )
            if not item.thumbnail:
                missing_fields.append(
                    f"thumbnail is required (row {i + 1}): タイトル={item.title or '不明'}"
                )
        
        return missing_fields
    
    def _check_path_exists(self, path: str, file_type: str) -> Tuple[bool, Optional[str]]:
        """Check if a path exists, trying various normalization methods."""
        logger.debug(f"Checking {file_type} path: {path}")
        
        # Try different path formats
        if os.name == "nt":
            unified_path = path.replace("/", "\\")
        else:
            unified_path = path.replace("\\", "/")
        
        norm_path = os.path.normpath(unified_path)
        abs_path = os.path.abspath(norm_path)
        
        # Check existence with different formats
        for test_path in [path, unified_path, norm_path, abs_path]:
            if os.path.isfile(test_path):
                logger.debug(f"{file_type} file found: {test_path}")
                return True, None if test_path == path else test_path
        
        # Try pattern matching as last resort
        file_name = os.path.basename(unified_path)
        dir_name = os.path.dirname(unified_path)
        
        if os.path.exists(dir_name):
            pattern = os.path.join(dir_name, f"*{file_name}*")
            matches = glob.glob(pattern)
            if matches:
                logger.debug(f"Found {file_type} via pattern match: {matches[0]}")
                return True, matches[0]
        
        logger.debug(f"{file_type} file not found: {path}")
        return False, None
    
    def _check_thumbnail_with_alternatives(self, thumbnail_path: str, 
                                         movie_path: Optional[str], 
                                         row_index: int) -> Tuple[bool, Optional[str]]:
        """Check thumbnail path with alternative search strategies."""
        # First try standard check
        exists, alt_path = self._check_path_exists(thumbnail_path, "Thumbnail")
        if exists:
            return True, alt_path
        
        logger.debug(f"Searching for alternative thumbnail: {thumbnail_path}")
        
        # Try alternative search based on movie path
        if movie_path:
            movie_dir = os.path.dirname(movie_path)
            if movie_dir and os.path.exists(movie_dir):
                movie_name = os.path.basename(movie_dir)
                parent_dir = os.path.dirname(movie_dir)
                
                # Search in potential directories
                potential_dirs = []
                
                # Look in results folders
                results_pattern = os.path.join(parent_dir, "*results*", movie_name)
                potential_dirs.extend(glob.glob(results_pattern))
                
                # Look in direct folders
                direct_pattern = os.path.join(parent_dir, movie_name)
                potential_dirs.extend(glob.glob(direct_pattern))
                
                # Search for images in potential directories
                for potential_dir in potential_dirs:
                    if os.path.isdir(potential_dir):
                        for ext in ["png", "jpg", "jpeg"]:
                            img_pattern = os.path.join(potential_dir, f"*.{ext}")
                            img_files = glob.glob(img_pattern)
                            if img_files:
                                alt_path = img_files[0]
                                logger.debug(f"Found alternative thumbnail: {alt_path}")
                                return True, alt_path
        
        return False, None
    
    def check_single_item_duplicates(self, item: UploadDataInfo, 
                                   exclude_index: Optional[int] = None) -> List[str]:
        """Check if a single item would create duplicates."""
        duplicates = []
        
        # Check movie duplicates
        if item.movie:
            for i, existing_item in enumerate(self.data_list):
                if i != exclude_index and existing_item.movie == item.movie:
                    duplicates.append(
                        f"Movie file '{item.movie}' is already used in row {i + 1}"
                    )
                    break
        
        # Check thumbnail duplicates
        if item.thumbnail:
            for i, existing_item in enumerate(self.data_list):
                if i != exclude_index and existing_item.thumbnail == item.thumbnail:
                    duplicates.append(
                        f"Thumbnail file '{item.thumbnail}' is already used in row {i + 1}"
                    )
                    break
        
        return duplicates
