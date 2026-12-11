"""Backward-compatible CLI facade for uploader operations."""

from __future__ import annotations

import logging
import multiprocessing
import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from uploader.core.upload_service import (
    UploadProgressTracker,
    get_connection_result as core_get_connection_result,
    get_progress_log_interval,
    get_request_timeout,
    perform_upload as core_perform_upload,
    prepare_upload_fields,
    start_upload_progress_logger,
    validate_file_extensions,
    validate_file_paths,
)

load_dotenv()

logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).parent.resolve()
ROOT_DIR = SCRIPT_DIR.parent
UPLOAD_URL = os.getenv("UPLOAD_URL")
SESSION_VALUE = os.getenv("SESSION_VALUE")


def get_connection_result(upload_url=None, session_value=None):
    """CLI-compatible wrapper for connection tests."""
    return core_get_connection_result(
        upload_url if upload_url is not None else UPLOAD_URL,
        session_value if session_value is not None else SESSION_VALUE,
    )


def perform_upload(fields: dict, upload_url: str, title: str) -> tuple[bool, str]:
    """CLI-compatible wrapper for the upload HTTP request."""
    return core_perform_upload(fields, upload_url, title)


def copy_files_to_temp(movie_path: Path, thumbnail_path: Path) -> tuple[bool, Path, Path, str]:
    """CLI-compatible wrapper using the legacy temp directory location."""
    temp_dir = SCRIPT_DIR / "tmp"
    temp_dir.mkdir(exist_ok=True)
    temp_movie = temp_dir / movie_path.name
    temp_thumbnail = temp_dir / thumbnail_path.name

    try:
        shutil.copy2(str(movie_path), str(temp_movie))
        shutil.copy2(str(thumbnail_path), str(temp_thumbnail))
        if not temp_movie.exists() or not temp_thumbnail.exists():
            return False, Path(), Path(), "Failed to copy files to temporary directory"
        return True, temp_movie, temp_thumbnail, ""
    except Exception as exc:
        logger.error("Error copying files: %s", exc)
        return False, Path(), Path(), str(exc)


def upload_movie(row_data, url=None, session_value=None):
    """CLI-compatible wrapper for single-item upload."""
    upload_url = url if url is not None else UPLOAD_URL
    session = session_value if session_value is not None else SESSION_VALUE
    title = row_data.get("title", "Unknown")

    movie_path = Path(row_data["movie"])
    thumbnail_path = Path(row_data["thumbnail"])

    valid, error_msg = validate_file_paths(movie_path, thumbnail_path)
    if not valid:
        return False, title, error_msg

    valid, error_msg = validate_file_extensions(movie_path, thumbnail_path)
    if not valid:
        return False, title, error_msg

    success, temp_movie, temp_thumbnail, error_msg = copy_files_to_temp(movie_path, thumbnail_path)
    if not success:
        return False, title, error_msg

    try:
        movie_data = temp_movie.read_bytes()
        thumbnail_data = temp_thumbnail.read_bytes()
        fields = prepare_upload_fields(
            row_data,
            str(session),
            movie_data,
            thumbnail_data,
            movie_path.name,
            thumbnail_path.name,
        )
        success, message = perform_upload(fields, str(upload_url), str(title))
        return success, title, message
    except IOError as exc:
        return False, title, f"IOError occurred: {str(exc)}"
    except Exception as exc:
        return False, title, f"Unexpected error occurred: {str(exc)}"
    finally:
        for path in (temp_movie, temp_thumbnail):
            try:
                if path.exists():
                    path.unlink()
            except Exception as exc:
                logger.warning("Failed to remove temp file %s: %s", path, exc)


def upload_all(data_list, upload_url=None, session_value=None):
    """Upload items in parallel for legacy CLI callers."""
    active_url = upload_url if upload_url is not None else UPLOAD_URL
    active_session = session_value if session_value is not None else SESSION_VALUE

    success, message = get_connection_result(active_url, active_session)
    if not success:
        logger.error("Connection test failed: %s", message)
        return [(False, "Connection Test", message)]

    logger.info("マルチプロセスアップロード開始: %s件", len(data_list))
    with ProcessPoolExecutor(max_workers=multiprocessing.cpu_count()) as executor:
        futures = [
            executor.submit(upload_movie, row, active_url, active_session)
            for row in data_list
        ]
        return [future.result() for future in futures]


if __name__ == "__main__":
    logger.info("Script started")
