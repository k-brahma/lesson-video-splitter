"""
Core package for video/audio splitter functionality.

This package contains the core business logic separated from UI concerns.
"""

from .data.models import SplitInfo, SplitDataset
from .data.validators import validate_unique_fields, validate_time_order
from .data.csv_handler import load_csv, save_csv, get_split_info_list
from .media.file_processor import process_files, split_media_file
from .media.thumbnail import generate_thumbnails

__all__ = [
    'SplitInfo',
    'SplitDataset',
    'validate_unique_fields',
    'validate_time_order',
    'load_csv',
    'save_csv',
    'get_split_info_list',
    'process_files',
    'split_media_file',
    'generate_thumbnails',
]