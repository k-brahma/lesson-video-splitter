"""Reusable upload operations shared by CLI and GUI."""

from __future__ import annotations

import logging
import os
import shutil
import socket
import threading
from pathlib import Path
from urllib.parse import urlparse

import requests
from requests_toolbelt.multipart.encoder import MultipartEncoder, MultipartEncoderMonitor

logger = logging.getLogger(__name__)

DEFAULT_CONNECT_TIMEOUT = 10
DEFAULT_READ_TIMEOUT = 600
DEFAULT_PROGRESS_LOG_INTERVAL = 15
DEFAULT_TEMP_DIR = Path(__file__).resolve().parent.parent / "cli" / "tmp"
DEFAULT_USER_AGENT = "tsproj-to-llc-uploader/1.0"


def build_request_headers(extra_headers: dict[str, str] | None = None) -> dict[str, str]:
    """Return HTTP headers accepted by upload hosts."""
    headers = {"User-Agent": os.getenv("UPLOADER_USER_AGENT", DEFAULT_USER_AGENT)}
    if extra_headers:
        headers.update(extra_headers)
    return headers


def get_request_timeout() -> tuple[int, int]:
    """Return request timeout settings from environment."""
    connect_timeout = DEFAULT_CONNECT_TIMEOUT
    read_timeout = DEFAULT_READ_TIMEOUT

    env_timeout = os.getenv("UPLOAD_TIMEOUT")
    if env_timeout:
        try:
            read_timeout = max(1, int(env_timeout))
        except ValueError:
            logger.warning("Invalid UPLOAD_TIMEOUT value in environment: %s", env_timeout)

    env_connect_timeout = os.getenv("UPLOAD_CONNECT_TIMEOUT")
    if env_connect_timeout:
        try:
            connect_timeout = max(1, int(env_connect_timeout))
        except ValueError:
            logger.warning(
                "Invalid UPLOAD_CONNECT_TIMEOUT value in environment: %s",
                env_connect_timeout,
            )

    return connect_timeout, read_timeout


def get_progress_log_interval() -> int:
    """Return upload progress log interval in seconds."""
    interval = DEFAULT_PROGRESS_LOG_INTERVAL
    env_interval = os.getenv("UPLOAD_PROGRESS_LOG_INTERVAL")
    if env_interval:
        try:
            interval = max(1, int(env_interval))
        except ValueError:
            logger.warning(
                "Invalid UPLOAD_PROGRESS_LOG_INTERVAL value in environment: %s",
                env_interval,
            )
    return interval


class UploadProgressTracker:
    """Keep upload progress state for periodic logging."""

    def __init__(self, title: str, total_bytes: int):
        self.title = title
        self.total_bytes = max(1, total_bytes)
        self.bytes_read = 0
        self._lock = threading.Lock()

    def update(self, bytes_read: int) -> None:
        with self._lock:
            self.bytes_read = bytes_read

    def snapshot(self) -> tuple[int, int]:
        with self._lock:
            return self.bytes_read, self.total_bytes


def start_upload_progress_logger(tracker: UploadProgressTracker) -> tuple[threading.Event, threading.Thread]:
    """Start a background logger thread for upload progress."""
    stop_event = threading.Event()
    interval = get_progress_log_interval()

    def worker() -> None:
        while not stop_event.wait(interval):
            bytes_read, total_bytes = tracker.snapshot()
            if bytes_read >= total_bytes:
                logger.info(
                    "Waiting for response: %s (%s/%s bytes sent)",
                    tracker.title,
                    total_bytes,
                    total_bytes,
                )
                continue

            percent = (bytes_read / total_bytes) * 100
            logger.info(
                "Uploading: %s (%s/%s bytes, %.1f%%)",
                tracker.title,
                bytes_read,
                total_bytes,
                percent,
            )

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return stop_event, thread


def get_connection_result(upload_url: str | None, session_value: str | None) -> tuple[bool, str]:
    """Test connectivity to the upload endpoint."""
    logger.info("Testing connection")
    logger.info(upload_url)
    logger.info("*" * (len(session_value) if session_value else 0))

    if not upload_url:
        return False, "URLが設定されていません"

    if not session_value:
        return False, "セッション値が設定されていません"

    try:
        headers = build_request_headers({"Cookie": f"session={session_value}"})
        timeout = get_request_timeout()
        logger.debug("リクエストヘッダ: %s", headers)
        logger.debug("リクエスト送信: %s timeout=%s", upload_url, timeout)
        response = requests.get(
            upload_url,
            headers=headers,
            allow_redirects=False,
            timeout=timeout,
        )
        logger.debug("レスポンスステータス: %s", response.status_code)

        if response.status_code == 200:
            logger.info("Connection test successful (Status 200)")
            return True, "接続テスト成功 (ステータス 200)"

        try:
            error_message = response.json().get("errors", ["不明なエラー"])[0]
            logger.warning(
                "Connection test failed. Status code: %s detail: %s",
                response.status_code,
                error_message,
            )
            return False, f"接続テスト失敗 (ステータス {response.status_code}): {error_message}"
        except Exception:
            logger.warning("Connection test failed. Status code: %s", response.status_code)
            return False, f"接続テスト失敗 (ステータス {response.status_code})"
    except requests.RequestException as exc:
        logger.error("Connection test failed: %s", exc, exc_info=True)
        return False, f"接続エラー: {str(exc)}"


def validate_file_paths(movie_path: Path, thumbnail_path: Path) -> tuple[bool, str]:
    """Validate file existence."""
    if not movie_path.is_file():
        return False, "Movie file not found"
    if not thumbnail_path.is_file():
        return False, "Thumbnail file not found"
    return True, ""


def validate_file_extensions(movie_path: Path, thumbnail_path: Path) -> tuple[bool, str]:
    """Validate file extensions."""
    if movie_path.suffix != ".mp4":
        return False, "Invalid movie file extension (must be .mp4)"
    if thumbnail_path.suffix != ".png":
        return False, "Invalid thumbnail file extension (must be .png)"
    return True, ""


def copy_files_to_temp(
    movie_path: Path,
    thumbnail_path: Path,
    temp_dir: Path,
) -> tuple[bool, Path, Path, str]:
    """Copy upload files into a temporary directory."""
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


def prepare_upload_fields(
    row_data: dict,
    session: str,
    movie_file_data: bytes,
    thumbnail_file_data: bytes,
    movie_filename: str,
    thumbnail_filename: str,
) -> dict:
    """Prepare multipart upload fields."""
    fields = {
        "session_value": str(session),
        "movie": (movie_filename, movie_file_data, "video/mp4"),
        "thumbnail": (thumbnail_filename, thumbnail_file_data, "image/jpeg"),
        "course": str(row_data.get("course", "")),
        "title": str(row_data.get("title", "")),
        "list_comment": str(row_data.get("list_comment", "")),
        "free_comment": str(row_data.get("free_comment", "")),
        "detail_comment": str(row_data.get("detail_comment", "")),
        "admin_memo": str(row_data.get("admin_memo", "")),
        "is_free": str(row_data.get("is_free", "")),
        "view_order": str(row_data.get("view_order", "")),
        "is_active": str(row_data.get("is_active", "")),
        "reviewed": str(row_data.get("reviewed", "")),
    }
    return fields


def perform_upload(fields: dict, upload_url: str, title: str) -> tuple[bool, str]:
    """Perform the HTTP upload."""
    if not upload_url:
        return False, "Upload URL is not set"

    try:
        hostname = urlparse(upload_url).hostname
        if hostname:
            addr_info = socket.getaddrinfo(hostname, None)
            ip_address = addr_info[0][4][0]
            logger.info("Upload target IP: %s (%s)", ip_address, hostname)
    except (socket.gaierror, OSError) as exc:
        logger.warning("DNS resolution failed for upload URL: %s", exc)

    try:
        encoder = MultipartEncoder(fields=fields)
        tracker = UploadProgressTracker(title, encoder.len)
        monitor = MultipartEncoderMonitor(encoder, lambda monitor: tracker.update(monitor.bytes_read))
        stop_event, progress_thread = start_upload_progress_logger(tracker)
        headers = build_request_headers({"Content-Type": monitor.content_type})
        timeout = get_request_timeout()

        logger.debug("Sending POST request with timeout=%s", timeout)
        try:
            response = requests.post(
                upload_url,
                data=monitor,
                headers=headers,
                allow_redirects=False,
                timeout=timeout,
            )
        finally:
            stop_event.set()
            progress_thread.join(timeout=1)

        logger.info("Response status code: %s", response.status_code)
        if response.status_code == 201:
            logger.info("Upload successful for %s", title)
            return True, response.text

        error_msg = f"Upload failed with status code: {response.status_code}"
        logger.error("%s for %s", error_msg, title)
        try:
            response_json = response.json()
            if "errors" in response_json and response_json["errors"]:
                logger.error("Response: %s", response_json)
        except ValueError:
            logger.error("Response: %s", response.text)
        return False, error_msg
    except Exception as exc:
        error_msg = f"Upload error: {str(exc)}"
        logger.error(error_msg, exc_info=True)
        return False, error_msg


def upload_movie(
    row_data: dict,
    upload_url: str | None,
    session: str | None,
    temp_dir: Path | None = None,
) -> tuple[bool, str, str]:
    """Upload one movie and thumbnail pair."""
    logger.info("Start uploading movie: %s", row_data.get("title", "Unknown"))
    title = row_data.get("title", "Unknown")
    if not upload_url:
        return False, title, "Upload URL is not set"
    if not session:
        return False, title, "Session value is not set"

    movie_path = Path(row_data.get("movie", ""))
    thumbnail_path = Path(row_data.get("thumbnail", ""))

    valid, error = validate_file_paths(movie_path, thumbnail_path)
    if not valid:
        return False, title, error

    valid, error = validate_file_extensions(movie_path, thumbnail_path)
    if not valid:
        return False, title, error

    active_temp_dir = temp_dir or DEFAULT_TEMP_DIR
    copied, temp_movie, temp_thumbnail, error = copy_files_to_temp(movie_path, thumbnail_path, active_temp_dir)
    if not copied:
        return False, title, error

    try:
        movie_data = temp_movie.read_bytes()
        thumbnail_data = temp_thumbnail.read_bytes()
        fields = prepare_upload_fields(
            row_data,
            session,
            movie_data,
            thumbnail_data,
            movie_path.name,
            thumbnail_path.name,
        )
        success, message = perform_upload(fields, upload_url, title)
        return success, title, message
    finally:
        for path in (temp_movie, temp_thumbnail):
            try:
                if path.exists():
                    path.unlink()
            except Exception as exc:
                logger.warning("Failed to remove temp file %s: %s", path, exc)
