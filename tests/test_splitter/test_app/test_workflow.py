"""Tests for splitter application workflows."""

from unittest.mock import MagicMock, patch

from splitter.app.workflow import SplitterWorkflowService, TranscriptBundle


@patch("splitter.app.workflow.AISplitter")
@patch("splitter.app.workflow.TranscribeService")
def test_generate_suggestions_uses_existing_transcript(mock_transcribe_service, mock_splitter_class):
    service = SplitterWorkflowService()
    transcript = TranscriptBundle(
        srt_path="/tmp/test.srt",
        srt_content="dummy",
        segments=[{"start_time": 0, "end_time": 10, "text": "hello"}],
    )

    mock_splitter = mock_splitter_class.return_value
    mock_splitter.suggest_splits_from_segments.return_value = "/tmp/test.csv"
    mock_splitter.last_generation_used_fallback = False
    mock_splitter.last_generation_message = "AI分割案を作成しました: 1件"

    result = service.generate_suggestions("/tmp/test.mp4", prefix="demo", transcript=transcript)

    assert result.csv_path == "/tmp/test.csv"
    assert result.transcript is transcript
    assert result.used_fallback is False
    assert result.generation_message == "AI分割案を作成しました: 1件"
    mock_splitter.set_filename_prefix.assert_called_once_with("demo")
    mock_splitter.suggest_splits_from_segments.assert_called_once_with(transcript.segments, "/tmp/test.mp4")


@patch("splitter.app.workflow.AISplitter")
@patch("splitter.app.workflow.TranscribeService")
def test_generate_suggestions_passes_provider(mock_transcribe_service, mock_splitter_class):
    service = SplitterWorkflowService()
    transcript = TranscriptBundle(
        srt_path="/tmp/test.srt",
        srt_content="dummy",
        segments=[{"start_time": 0, "end_time": 10, "text": "hello"}],
    )

    mock_splitter = mock_splitter_class.return_value
    mock_splitter.suggest_splits_from_segments.return_value = "/tmp/test.csv"
    mock_splitter.last_generation_used_fallback = False
    mock_splitter.last_generation_message = None

    service.generate_suggestions(
        "/tmp/test.mp4",
        prefix="demo",
        provider="gemini",
        transcript=transcript,
    )

    mock_splitter_class.assert_called_once_with(provider="gemini")


@patch("splitter.app.workflow.TranscribeService")
def test_run_all_steps_returns_transcript_and_suggestions(mock_transcribe_service):
    transcribe_instance = mock_transcribe_service.return_value
    transcribe_instance.convert_to_mp3.return_value = "/tmp/test.mp3"

    service = SplitterWorkflowService()
    service.generate_srt = MagicMock(return_value=TranscriptBundle("/tmp/test.srt", "body", [{"start_time": 0, "end_time": 10, "text": "hello"}]))
    service.generate_suggestions = MagicMock(return_value=MagicMock(csv_path="/tmp/test.csv", transcript=service.generate_srt.return_value))

    result = service.run_all_steps("/tmp/test.mp4", prefix="demo")

    assert result.mp3_path == "/tmp/test.mp3"
    assert result.suggestion.csv_path == "/tmp/test.csv"


@patch("splitter.app.workflow.TranscribeService")
def test_run_all_steps_passes_progress_callback(mock_transcribe_service):
    transcribe_instance = mock_transcribe_service.return_value
    transcribe_instance.convert_to_mp3.return_value = "/tmp/test.mp3"

    service = SplitterWorkflowService()
    progress = MagicMock()
    transcript = TranscriptBundle("/tmp/test.srt", "body", [{"start_time": 0, "end_time": 10, "text": "hello"}])
    suggestion = MagicMock(csv_path="/tmp/test.csv", transcript=transcript)
    service.generate_srt = MagicMock(return_value=transcript)
    service.generate_suggestions = MagicMock(return_value=suggestion)

    service.run_all_steps("/tmp/test.mp4", prefix="demo", progress_callback=progress)

    service.generate_srt.assert_called_once_with(
        "/tmp/test.mp3",
        keep_mp3=True,
        progress_callback=progress,
    )
    service.generate_suggestions.assert_called_once_with(
        "/tmp/test.mp4",
        prefix="demo",
        provider=None,
        transcript=transcript,
        progress_callback=progress,
    )
    progress.assert_any_call("ステップ1/3: 音声ファイルの準備を開始します...")
    progress.assert_any_call("ステップ2/3: AWS TranscribeでSRTを生成しています...")
    progress.assert_any_call("ステップ3/3: AI分割提案を生成しています...")
