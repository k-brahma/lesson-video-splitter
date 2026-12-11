"""Application workflow services for uploader UI."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional

from uploader.core.api.course import CourseAPI, resolve_domain_ip
from uploader.core.data.manager import DataManager
from uploader.core.data.models import ConnectionTestResult, UploadDataInfo
from uploader.core.upload_service import upload_movie

logger = logging.getLogger(__name__)


@dataclass
class ConnectionInfo:
    """Connection test output for the uploader UI."""

    result: ConnectionTestResult
    hostname: Optional[str]
    ip_address: Optional[str]


@dataclass
class UploadBatchResult:
    """Upload summary returned by the application workflow."""

    success_count: int
    failure_count: int
    cancelled: bool
    total_items: int


class UploaderWorkflowService:
    """Thin application layer for uploader workflows."""

    def build_course_api(self, domain: str, session_id: str, session_value: str) -> CourseAPI:
        """Construct a course API client."""
        return CourseAPI(domain, session_id, session_value)

    def test_connection(self, domain: str, session_id: str, session_value: str) -> ConnectionInfo:
        """Run a connection test and include resolved IP details."""
        api = self.build_course_api(domain, session_id, session_value)
        result = api.test_connection()
        hostname, ip_address = resolve_domain_ip(domain)
        return ConnectionInfo(result=result, hostname=hostname, ip_address=ip_address)

    def execute_upload_batch(
        self,
        data_manager: DataManager,
        upload_items: Iterable[UploadDataInfo],
        domain: str,
        session_id: str,
        session_value: str,
        max_workers: int,
        per_item_timeout: int,
        progress_callback: Callable[[int, int, str], None],
        is_cancelled: Callable[[], bool],
    ) -> UploadBatchResult:
        """Upload multiple items while reporting progress through callbacks."""
        items = list(upload_items)
        api = self.build_course_api(domain, session_id, session_value)
        upload_url = api.build_url("upload")

        success_count = 0
        failure_count = 0
        completed_count = 0
        cancelled = False

        logger.info("Starting multi-threaded upload with %s workers", max_workers)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_item = {}
            for item in items:
                if is_cancelled():
                    cancelled = True
                    break
                future = executor.submit(
                    upload_movie,
                    item.to_dict(),
                    upload_url,
                    session_value,
                )
                future_to_item[future] = item

            for future in as_completed(future_to_item):
                if is_cancelled():
                    for pending in future_to_item:
                        pending.cancel()
                    cancelled = True
                    break

                item = future_to_item[future]
                completed_count += 1

                try:
                    success, title, message = future.result(timeout=per_item_timeout)
                    data_manager.update_upload_status(title, success, message)
                    if success:
                        success_count += 1
                        status_msg = f"✅ {title}"
                    else:
                        failure_count += 1
                        status_msg = f"❌ {title}: {message}"
                    progress_callback(completed_count, len(items), status_msg)
                    logger.info("Upload %s: %s", "succeeded" if success else "failed", title)
                except Exception as exc:
                    failure_count += 1
                    data_manager.update_upload_status(item.title, False, str(exc))
                    progress_callback(completed_count, len(items), f"❌ Error: {item.title}")
                    logger.error("Upload error for %s: %s", item.title, exc)

        if cancelled:
            progress_callback(completed_count, len(items), "Cancelled. All running uploads have finished.")

        data_manager.save_csv()
        logger.info(
            "Upload complete: %s success, %s failed out of %s total",
            success_count,
            failure_count,
            len(items),
        )
        return UploadBatchResult(
            success_count=success_count,
            failure_count=failure_count,
            cancelled=cancelled,
            total_items=len(items),
        )
