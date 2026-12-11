"""Tests for uploader application workflows."""

from unittest.mock import Mock, patch

from uploader.app.workflow import UploaderWorkflowService
from uploader.core.data.models import ConnectionTestResult, UploadDataInfo


def test_test_connection_returns_ip_details():
    service = UploaderWorkflowService()
    with patch.object(service, "build_course_api") as mock_build_api:
        api = Mock()
        api.test_connection.return_value = ConnectionTestResult(success=True, message="ok")
        mock_build_api.return_value = api
        with patch("uploader.app.workflow.resolve_domain_ip", return_value=("example.local", "192.168.0.10")):
            result = service.test_connection("https://example.local", "session", "value")

    assert result.result.success is True
    assert result.hostname == "example.local"
    assert result.ip_address == "192.168.0.10"


def test_execute_upload_batch_updates_data_manager_and_reports_progress():
    service = UploaderWorkflowService()
    data_manager = Mock()
    items = [
        UploadDataInfo(title="A", course="c1", view_order=1, movie="a.mp4", thumbnail="a.png"),
        UploadDataInfo(title="B", course="c1", view_order=2, movie="b.mp4", thumbnail="b.png"),
    ]
    progress_messages = []

    with patch.object(service, "build_course_api") as mock_build_api:
        api = Mock()
        api.build_url.return_value = "https://example.com/upload"
        mock_build_api.return_value = api
        with patch("uploader.app.workflow.upload_movie", side_effect=[
            (True, "A", "ok"),
            (False, "B", "bad"),
        ]):
            result = service.execute_upload_batch(
                data_manager=data_manager,
                upload_items=items,
                domain="https://example.com",
                session_id="session",
                session_value="value",
                max_workers=2,
                per_item_timeout=30,
                progress_callback=lambda completed, total, status: progress_messages.append((completed, total, status)),
                is_cancelled=lambda: False,
            )

    assert result.success_count == 1
    assert result.failure_count == 1
    assert result.cancelled is False
    assert len(progress_messages) == 2
    data_manager.update_upload_status.assert_any_call("A", True, "ok")
    data_manager.update_upload_status.assert_any_call("B", False, "bad")
    data_manager.save_csv.assert_called_once()
