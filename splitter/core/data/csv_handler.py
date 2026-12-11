"""
CSV file handling for splitter application.
"""

import os
import csv
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import logging

from .models import SplitInfo, SplitDataset
from .schema import COLUMN_NAMES, REQUIRED_COLUMN_NAMES

logger = logging.getLogger(__name__)


def load_csv(input_file: str) -> List[Dict[str, Any]]:
    """
    Load data from CSV file with the same stem name as input file.
    
    Args:
        input_file: Path to the input video/audio file
    
    Returns:
        List of dictionaries containing split information
    """
    try:
        if not input_file:
            return []
        
        # Get CSV file path (same stem as input file)
        csv_file = os.path.splitext(input_file)[0] + ".csv"
        
        if not os.path.exists(csv_file):
            logger.info(f"CSV file not found: {csv_file}")
            return []
        
        try:
            df = pd.read_csv(csv_file)
            
            # Return empty list if dataframe is empty
            if df.empty:
                return []
            
            # Ensure all CSV columns exist
            for col in COLUMN_NAMES:
                if col not in df.columns:
                    df[col] = ""
            
            # Convert NaN to empty strings
            df = df.fillna("")
            
            # Convert numeric ID back to string
            if 'ID' in df.columns:
                df['ID'] = df['ID'].astype(str)
            
            return df.to_dict('records')
            
        except pd.errors.EmptyDataError:
            logger.warning(f"CSV file is empty: {csv_file}")
            return []
            
    except Exception as e:
        logger.error(f"Error loading CSV: {e}")
        raise


def save_csv(data_list: List[Dict[str, Any]], input_file: str) -> str:
    """
    Save data to CSV file.
    
    Args:
        data_list: List of dictionaries containing split information
        input_file: Path to the input video/audio file (used to determine output path)
    
    Returns:
        Path to the saved CSV file
    
    Raises:
        ValueError: If input_file is not specified
    """
    if not input_file:
        raise ValueError("input_file must be specified")
    
    # Get output path
    dir_name = os.path.dirname(input_file)
    base_name = os.path.splitext(os.path.basename(input_file))[0]
    filename = os.path.join(dir_name, f"{base_name}.csv")
    
    # Create directory if it doesn't exist
    os.makedirs(dir_name, exist_ok=True)
    
    # Convert to DataFrame and save
    df = pd.DataFrame(data_list)
    
    # Ensure all columns are present
    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = ""
    
    # Reorder columns
    df = df[COLUMN_NAMES]
    
    # Ensure ID column is string type to prevent automatic numeric conversion
    if 'ID' in df.columns:
        df['ID'] = df['ID'].astype(str)
    
    # Save to CSV
    df.to_csv(filename, index=False, encoding='utf-8')
    
    logger.info(f"CSV saved to: {filename}")
    return filename


def get_split_info_list(csv_path: str) -> List[Tuple[str, int]]:
    """
    Read split timing information from CSV file.
    
    Args:
        csv_path: Path to the CSV file
    
    Returns:
        List of tuples containing (filename, end_time_in_seconds)
    """
    name_time_list = []
    
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if i == 0:
                continue  # Skip header row
            
            if len(row) < 4:
                logger.warning(f"Skipping invalid row {i+1}: insufficient columns")
                continue
            
            filename = row[1].strip()  # Filename (without extension)
            
            # Convert time string (HH:MM:SS) to seconds
            try:
                time_parts = row[3].split(":")
                if len(time_parts) != 3:
                    logger.warning(f"Skipping row {i+1}: invalid time format '{row[3]}'")
                    continue
                
                hours, minutes, seconds = map(int, time_parts)
                end_time = hours * 3600 + minutes * 60 + seconds
                
                name_time_list.append((filename, end_time))
                
            except (ValueError, IndexError) as e:
                logger.warning(f"Skipping row {i+1}: error parsing time '{row[3]}' - {e}")
                continue
    
    return name_time_list


def get_audio_split_info_list(csv_path: str) -> List[Tuple[str, str, int]]:
    """
    Read audio split timing information from CSV file.

    Returns:
        List of tuples containing (filename, title, end_time_in_seconds)
    """
    audio_split_info_list = []

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if i == 0:
                continue  # Skip header row

            if len(row) < 4:
                logger.warning(f"Skipping invalid row {i+1}: insufficient columns")
                continue

            filename = row[1].strip()
            title = row[2].strip() if len(row) > 2 else ""

            try:
                time_parts = row[3].split(":")
                if len(time_parts) != 3:
                    logger.warning(f"Skipping row {i+1}: invalid time format '{row[3]}'")
                    continue

                hours, minutes, seconds = map(int, time_parts)
                end_time = hours * 3600 + minutes * 60 + seconds
                audio_split_info_list.append((filename, title, end_time))

            except (ValueError, IndexError) as e:
                logger.warning(f"Skipping row {i+1}: error parsing time '{row[3]}' - {e}")
                continue

    return audio_split_info_list


def load_split_dataset(input_file: str) -> SplitDataset:
    """
    Load split dataset from CSV file.
    
    Args:
        input_file: Path to the input video/audio file
    
    Returns:
        SplitDataset instance
    """
    data_list = load_csv(input_file)
    return SplitDataset.from_list(data_list)


def save_split_dataset(dataset: SplitDataset, input_file: str) -> str:
    """
    Save split dataset to CSV file.
    
    Args:
        dataset: SplitDataset instance to save
        input_file: Path to the input video/audio file
    
    Returns:
        Path to the saved CSV file
    """
    data_list = dataset.to_list()
    return save_csv(data_list, input_file)


def validate_csv_structure(csv_path: str) -> Tuple[bool, Optional[str]]:
    """
    Validate CSV file structure.
    
    Args:
        csv_path: Path to the CSV file
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        if not os.path.exists(csv_path):
            return False, f"CSV file not found: {csv_path}"
        
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            rows = list(reader)
            
            if len(rows) == 0:
                return False, "CSV file is empty"
            
            # Check header
            header = rows[0]
            missing_columns = []
            for col in REQUIRED_COLUMN_NAMES:
                if col not in header:
                    missing_columns.append(col)
            
            if missing_columns:
                return False, f"Missing columns: {', '.join(missing_columns)}"
            
            # Check if there's at least one data row (skip empty rows)
            data_rows = [row for row in rows[1:] if any(cell.strip() for cell in row)]
            if len(data_rows) == 0:
                return False, "CSV file has no data rows"
            
            return True, None
            
    except Exception as e:
        return False, f"Error reading CSV file: {str(e)}"
