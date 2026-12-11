"""Shared CSV schema constants for splitter data."""

from __future__ import annotations

from typing import Dict, List

COLUMN_ID = "ID"
COLUMN_FILENAME = "ファイル名"
COLUMN_TITLE = "タイトル"
COLUMN_END_TIME = "終了時刻"
COLUMN_COMMENT = "コメント"
COLUMN_CONFIDENCE = "confidence"

REQUIRED_COLUMN_NAMES: List[str] = [
    COLUMN_ID,
    COLUMN_FILENAME,
    COLUMN_TITLE,
    COLUMN_END_TIME,
    COLUMN_COMMENT,
]

OPTIONAL_COLUMN_NAMES: List[str] = [COLUMN_CONFIDENCE]

COLUMN_NAMES: List[str] = [*REQUIRED_COLUMN_NAMES, *OPTIONAL_COLUMN_NAMES]

CONTEXT_COLUMN_NAMES: List[str] = list(REQUIRED_COLUMN_NAMES)


def build_empty_split_row() -> Dict[str, str]:
    """Return a blank row compatible with the splitter CSV schema."""
    return {column: "" for column in COLUMN_NAMES}
