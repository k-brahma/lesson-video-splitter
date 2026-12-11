"""
Validation functions for splitter data.
"""

from typing import List, Tuple, Optional, Dict, Any


def validate_unique_fields(data_list: List[Dict[str, Any]], row_index: int) -> Tuple[bool, Optional[str]]:
    """
    Check uniqueness of ID, filename, and title fields.
    
    Args:
        data_list: List of dictionaries containing split information
        row_index: Index of the row to validate
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not data_list or row_index < 0 or row_index >= len(data_list):
        return True, None
    
    current_row = data_list[row_index]
    other_rows = [row for i, row in enumerate(data_list) if i != row_index]
    
    # Skip validation if ID is empty
    if not current_row.get("ID"):
        return True, None
    
    errors = []
    
    # Check for duplicates in ID, filename, and title
    for field in ["ID", "ファイル名", "タイトル"]:
        current_value = current_row.get(field, "")
        if current_value and any(row.get(field, "") == current_value for row in other_rows):
            errors.append(f"{field}が重複しています")
    
    if errors:
        return False, "\n".join(errors)
    
    return True, None


def validate_time_order(data_list: List[Dict[str, Any]]) -> Tuple[bool, Optional[str]]:
    """
    Check if times are in correct order.
    
    Args:
        data_list: List of dictionaries containing split information
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    # Return True for empty list
    if not data_list:
        return True, None
    
    # Extract and parse times
    times = []
    for i, row in enumerate(data_list):
        end_time = row.get("終了時刻", "")
        if not end_time:
            continue
        
        try:
            # Parse HH:MM:SS format
            parts = end_time.split(":")
            if len(parts) != 3:
                return False, f"行 {i + 1}: 無効な時刻形式です: {end_time}"
            
            h, m, s = map(int, parts)
            
            # Validate ranges
            if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
                return False, f"行 {i + 1}: 無効な時刻値です: {end_time}"
            
            seconds = h * 3600 + m * 60 + s
            times.append((i + 1, seconds, end_time))
            
        except (ValueError, AttributeError):
            return False, f"行 {i + 1}: 無効な時刻形式です: {row.get('終了時刻', '')}"
    
    # Check if times are sorted
    sorted_times = sorted(times, key=lambda x: x[1])
    
    # Compare original order with sorted order
    if times != sorted_times:
        # Find first mismatch
        for i, (orig, sorted_) in enumerate(zip(times, sorted_times)):
            if orig != sorted_:
                return (
                    False,
                    f"時刻が正しくソートされていません。\n"
                    f"行 {orig[0]}: {orig[2]} と 行 {sorted_[0]}: {sorted_[2]} の順序が逆です。"
                )
    
    return True, None


def validate_time_format(time_str: str) -> Tuple[bool, Optional[str]]:
    """
    Validate time string format.
    
    Args:
        time_str: Time string in HH:MM:SS format
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not time_str:
        return False, "時刻が空です"
    
    parts = time_str.split(":")
    if len(parts) != 3:
        return False, f"無効な時刻形式です: {time_str} (HH:MM:SS形式である必要があります)"
    
    try:
        h, m, s = map(int, parts)
        
        if not (0 <= h <= 23):
            return False, f"無効な時間値です: {h} (0-23の範囲である必要があります)"
        
        if not (0 <= m <= 59):
            return False, f"無効な分値です: {m} (0-59の範囲である必要があります)"
        
        if not (0 <= s <= 59):
            return False, f"無効な秒値です: {s} (0-59の範囲である必要があります)"
        
        return True, None
        
    except ValueError:
        return False, f"時刻に数値以外が含まれています: {time_str}"


def validate_required_fields(data: Dict[str, Any]) -> List[str]:
    """
    Validate that required fields are present and non-empty.
    
    Args:
        data: Dictionary containing split information
    
    Returns:
        List of error messages
    """
    errors = []
    
    required_fields = {
        "ID": "IDが必要です",
        "ファイル名": "ファイル名が必要です",
        "終了時刻": "終了時刻が必要です"
    }
    
    for field, error_msg in required_fields.items():
        if not data.get(field):
            errors.append(error_msg)
    
    return errors


def validate_split_data(data: Dict[str, Any]) -> List[str]:
    """
    Comprehensive validation of split data.
    
    Args:
        data: Dictionary containing split information
    
    Returns:
        List of error messages
    """
    errors = validate_required_fields(data)
    
    # Validate time format if end_time is present
    end_time = data.get("終了時刻")
    if end_time:
        is_valid, error_msg = validate_time_format(end_time)
        if not is_valid:
            errors.append(error_msg)
    
    return errors