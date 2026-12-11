"""
Tests for splitter.core.ai.processor module.
"""

import os
import tempfile
import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock

from splitter.core.ai.processor import AIProcessor


class TestAIProcessorInit:
    """Test AIProcessor initialization."""
    
    def test_init_default(self):
        """Test default initialization."""
        processor = AIProcessor()
        
        assert processor.transcript_segments == []
        assert processor.current_file is None

    def test_extract_explicit_end_times(self):
        """明示された終了時刻を抽出できる"""
        processor = AIProcessor()

        result = processor._extract_explicit_end_times("全体で3本。\n09:31\n31:23\n44:51")

        assert result == [571, 1883, 2691]

    def test_build_explicit_end_time_instruction_keeps_times_without_guessing_count(self):
        """明示時刻は固定するが、件数から分割本数を推測しない"""
        processor = AIProcessor()

        result = processor._build_explicit_end_time_instruction([425, 1032, 1203])

        assert "end_time の変更・追加・削除は禁止" in result
        assert "必ず 3 個のセグメント" not in result

    def test_build_chat_context_filters_boilerplate_regeneration_messages(self):
        """再提案完了の定型文や引用ノイズを文脈から外す"""
        processor = AIProcessor()

        result = processor.build_chat_context(
            [
                {"sender": "user", "message": "4本で見たい"},
                {
                    "sender": "ai",
                    "message": "再提案を生成しました。「4本で見たい」に基づいて新しい分割案を作成しました。",
                },
                {
                    "sender": "user",
                    "message": "> 再提案を生成しました。\n\nちゃんと反映されてないじゃん。",
                },
            ]
        )

        assert "4本で見たい" in result
        assert "ちゃんと反映されてないじゃん。" in result
        assert "再提案を生成しました" not in result


class TestConvertToMp3:
    """Test convert_to_mp3 method."""
    
    def test_convert_to_mp3_success(self):
        """Test successful MP3 conversion."""
        processor = AIProcessor()
        
        with patch('splitter.core.ai.processor.TranscribeService') as mock_service:
            mock_instance = mock_service.return_value
            mock_instance.convert_to_mp3.return_value = "/path/to/output.mp3"
            
            result = processor.convert_to_mp3("/path/to/video.mp4")
            
            assert result == "/path/to/output.mp3"
            mock_service.assert_called_once()
            mock_instance.convert_to_mp3.assert_called_once_with("/path/to/video.mp4")
    
    def test_convert_to_mp3_with_callback(self):
        """Test MP3 conversion with callback."""
        processor = AIProcessor()
        callback = Mock()
        
        with patch('splitter.core.ai.processor.TranscribeService') as mock_service:
            mock_instance = mock_service.return_value
            mock_instance.convert_to_mp3.return_value = "/path/to/output.mp3"
            
            result = processor.convert_to_mp3("/path/to/video.mp4", callback)
            
            assert result == "/path/to/output.mp3"
            assert callback.call_count >= 2  # Start and completion messages
            callback.assert_any_call("MP3生成中...")
            callback.assert_any_call("MP3生成完了: output.mp3")
    
    def test_convert_to_mp3_error(self):
        """Test MP3 conversion error handling."""
        processor = AIProcessor()
        callback = Mock()
        
        with patch('splitter.core.ai.processor.TranscribeService') as mock_service:
            mock_instance = mock_service.return_value
            mock_instance.convert_to_mp3.side_effect = Exception("Conversion failed")
            
            with pytest.raises(Exception, match="Conversion failed"):
                processor.convert_to_mp3("/path/to/video.mp4", callback)
            
            callback.assert_any_call("MP3生成中...")
            callback.assert_any_call("エラー: Conversion failed")


class TestGenerateSrt:
    """Test generate_srt method."""
    
    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.TranscribeService')
    def test_generate_srt_mp4_success(self, mock_service, mock_exists):
        """Test successful SRT generation from MP4."""
        processor = AIProcessor()
        mock_exists.return_value = False  # MP3 doesn't exist
        
        mock_instance = mock_service.return_value
        mock_instance.convert_to_mp3.return_value = "/path/to/test.mp3"
        mock_instance.upload_to_s3.return_value = "s3://bucket/test.mp3"
        mock_instance.start_transcription.return_value = "job_123"
        mock_instance.wait_for_transcription.return_value = {"transcript": "test"}
        mock_instance.parse_aws_transcript.return_value = [{"text": "test", "start_time": 0}]
        mock_instance.generate_srt_from_segments.return_value = "1\n00:00:00,000 --> 00:00:05,000\ntest"
        
        with tempfile.TemporaryDirectory() as temp_dir:
            video_path = Path(temp_dir) / "test.mp4"
            video_path.touch()
            
            with patch('builtins.open', create=True) as mock_open:
                result = processor.generate_srt(str(video_path))
                
                expected_srt_path = str(video_path.with_suffix('.srt'))
                assert result == expected_srt_path
                assert processor.transcript_segments == [{"text": "test", "start_time": 0}]
                
                mock_open.assert_called_with(expected_srt_path, 'w', encoding='utf-8')
    
    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.TranscribeService')
    def test_generate_srt_mp3_existing(self, mock_service, mock_exists):
        """Test SRT generation when MP3 already exists."""
        processor = AIProcessor()
        mock_exists.return_value = True  # MP3 exists
        
        mock_instance = mock_service.return_value
        mock_instance.upload_to_s3.return_value = "s3://bucket/test.mp3"
        mock_instance.start_transcription.return_value = "job_123"
        mock_instance.wait_for_transcription.return_value = {"transcript": "test"}
        mock_instance.parse_aws_transcript.return_value = [{"text": "test", "start_time": 0}]
        mock_instance.generate_srt_from_segments.return_value = "1\n00:00:00,000 --> 00:00:05,000\ntest"
        
        with tempfile.TemporaryDirectory() as temp_dir:
            audio_path = Path(temp_dir) / "test.mp3"
            audio_path.touch()
            
            with patch('builtins.open', create=True) as mock_open:
                result = processor.generate_srt(str(audio_path))
                
                expected_srt_path = str(audio_path.with_suffix('.srt'))
                assert result == expected_srt_path
                # Should not call convert_to_mp3 since MP3 exists
                mock_instance.convert_to_mp3.assert_not_called()
    
    def test_generate_srt_error(self):
        """Test SRT generation error handling."""
        processor = AIProcessor()
        callback = Mock()
        
        with patch('splitter.core.ai.processor.TranscribeService') as mock_service:
            mock_instance = mock_service.return_value
            mock_instance.upload_to_s3.side_effect = Exception("Upload failed")
            
            with pytest.raises(Exception, match="Upload failed"):
                processor.generate_srt("/path/to/test.mp4", callback)
            
            callback.assert_any_call("エラー: Upload failed")


class TestGenerateAiSuggestion:
    """Test generate_ai_suggestion method."""
    
    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_generate_ai_suggestion_with_existing_srt(self, mock_splitter_class, mock_exists):
        """Test AI suggestion generation with existing SRT."""
        processor = AIProcessor()
        mock_exists.return_value = True  # SRT exists
        
        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test", "start_time": 0}]
        mock_splitter.generate_split_suggestions.return_value = [{"filename": "part1", "end_time": "00:05:00"}]
        mock_splitter.last_generation_used_fallback = False
        
        with tempfile.TemporaryDirectory() as temp_dir:
            video_path = Path(temp_dir) / "test.mp4"
            srt_path = video_path.with_suffix('.srt')
            csv_path = video_path.with_suffix('.csv')
            
            result = processor.generate_ai_suggestion(str(video_path), "prefix_")
            
            assert result == str(csv_path)
            mock_splitter.set_filename_prefix.assert_called_once_with("prefix_")
            mock_splitter.create_csv_from_suggestions.assert_called_once()
    
    @patch('os.path.exists')
    def test_generate_ai_suggestion_without_srt(self, mock_exists):
        """Test AI suggestion generation without existing SRT."""
        processor = AIProcessor()
        mock_exists.return_value = False  # SRT doesn't exist
        
        with patch.object(processor, 'generate_srt') as mock_generate_srt:
            mock_generate_srt.return_value = "/path/to/test.srt"
            
            with patch('splitter.core.ai.processor.AISplitter') as mock_splitter_class:
                mock_splitter = mock_splitter_class.return_value
                mock_splitter.generate_split_suggestions.return_value = [{"filename": "part1"}]
                mock_splitter.last_generation_used_fallback = False
                
                result = processor.generate_ai_suggestion("/path/to/test.mp4")
                
                mock_generate_srt.assert_called_once_with("/path/to/test.mp4", None)
    
    @patch('os.path.exists')
    def test_generate_ai_suggestion_error(self, mock_exists):
        """Test AI suggestion generation error handling."""
        processor = AIProcessor()
        callback = Mock()
        mock_exists.return_value = True  # SRT exists
        
        with patch('splitter.core.ai.processor.AISplitter') as mock_splitter_class:
            mock_splitter_class.side_effect = Exception("AI error")
            
            with pytest.raises(Exception, match="AI error"):
                processor.generate_ai_suggestion("/path/to/test.mp4", callback=callback)
            
            callback.assert_any_call("エラー: AI error")


class TestRegenerateSuggestion:
    """Test regenerate_suggestion method."""
    
    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.AISplitter')
    @patch('pandas.read_csv')
    def test_regenerate_suggestion_success(self, mock_read_csv, mock_splitter_class, mock_exists):
        """Test successful suggestion regeneration."""
        processor = AIProcessor()
        mock_exists.return_value = True  # SRT and CSV exist
        mock_df = MagicMock()
        mock_df.columns = ["ID", "ファイル名", "タイトル", "終了時刻", "コメント"]
        mock_df.__getitem__.return_value = mock_df
        mock_df.fillna.return_value = mock_df
        mock_df.to_string.return_value = "ID,タイトル,終了時刻\n001,既存案,00:05:00"
        mock_df.to_csv.return_value = "ID,ファイル名,タイトル,終了時刻,コメント\n001,part1,既存案,00:05:00,説明\n"
        mock_read_csv.return_value = mock_df
        
        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test", "start_time": 0}]
        mock_splitter.generate_split_suggestions.return_value = [{"filename": "part1"}]
        mock_splitter.last_generation_used_fallback = False
        
        with patch.object(processor, '_parse_feedback') as mock_parse:
            mock_parse.return_value = "5個のセグメントに分割"
            
            result = processor.regenerate_suggestion(
                "/path/to/test.mp4",
                "5本に分けて",
                "前回の提案",
                "prefix_"
            )
            
            # Use Path to normalize path separators
            assert Path(result) == Path("/path/to/test.csv")
            mock_parse.assert_called_once_with("5本に分けて")
            mock_splitter.set_filename_prefix.assert_called_once_with("prefix_")
            args, kwargs = mock_splitter.generate_split_suggestions.call_args
            assert args == ([{"text": "test", "start_time": 0}], "test")
            assert kwargs["conversation_context"] == "前回の提案"
            assert "現在の分割案（CSV）" in kwargs["additional_instruction"]
            assert "ユーザーからの最新の要望:\n5個のセグメントに分割" in kwargs["additional_instruction"]
            assert kwargs["progress_callback"] is None
            mock_splitter.generate_split_suggestions_from_csv.assert_not_called()

    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_regenerate_suggestion_rejects_fallback(self, mock_splitter_class, mock_exists):
        """Fallback での再提案は既存CSVを上書きしないことを確認"""
        processor = AIProcessor()
        mock_exists.return_value = True

        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test", "start_time": 0}]
        mock_splitter.generate_split_suggestions.return_value = [{"filename": "fallback"}]
        mock_splitter.last_generation_used_fallback = True
        mock_splitter.last_generation_error_detail = "Anthropic 400 / prompt is too long"
        mock_splitter.provider_label = "Anthropic"
        mock_splitter.model = "claude-sonnet-4-20250514"

        with pytest.raises(RuntimeError, match="使用AI: Anthropic claude-sonnet-4-20250514.*Anthropic 400 / prompt is too long"):
            processor.regenerate_suggestion("/path/to/test.mp4", "8-9本にして")

        mock_splitter.create_csv_from_suggestions.assert_not_called()

    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_generate_ai_suggestion_does_not_overwrite_existing_csv_with_fallback(
        self, mock_splitter_class, mock_exists
    ):
        """通常のAI提案でもfallbackが既存CSVを上書きしないことを確認"""
        processor = AIProcessor()
        mock_exists.return_value = True

        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test", "start_time": 0}]
        mock_splitter.generate_split_suggestions.return_value = [{"filename": "fallback"}]
        mock_splitter.last_generation_used_fallback = True
        mock_splitter.last_generation_error_detail = "Anthropic response did not contain a text block."

        with pytest.raises(RuntimeError, match="既存CSVは更新していません"):
            processor.generate_ai_suggestion("/path/to/test.mp4")

        mock_splitter.create_csv_from_suggestions.assert_not_called()

    @patch('os.path.exists')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_regenerate_suggestion_uses_fixed_time_path_with_explicit_times(self, mock_splitter_class, mock_exists):
        """明示時刻がある場合はAIに分割点を選ばせない"""
        processor = AIProcessor()
        mock_exists.return_value = True

        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [
            {"text": "intro", "start_time": 0, "end_time": 60},
            {"text": "main", "start_time": 60, "end_time": 120},
            {"text": "end", "start_time": 120, "end_time": 180},
        ]
        mock_splitter.generate_fixed_time_suggestions.return_value = [{"filename": "part1"}]
        mock_splitter.last_generation_used_fallback = False

        result = processor.regenerate_suggestion("/path/to/test.mp4", "全体で2本\n01:00")

        assert Path(result) == Path("/path/to/test.csv")
        mock_splitter.generate_split_suggestions.assert_not_called()
        args, kwargs = mock_splitter.generate_fixed_time_suggestions.call_args
        assert args == (
            [
                {"text": "intro", "start_time": 0, "end_time": 60},
                {"text": "main", "start_time": 60, "end_time": 120},
                {"text": "end", "start_time": 120, "end_time": 180},
            ],
            [60],
            "test",
        )
        assert "以下の end_time をそのまま採用してください" in kwargs["instruction"]
        assert "必ず 1 個のセグメントに分割してください" not in kwargs["instruction"]
        assert "end_time の変更・追加・削除は禁止です" in kwargs["instruction"]
        mock_splitter.create_csv_from_suggestions.assert_called_once()
    
    @patch('os.path.exists')
    def test_regenerate_suggestion_no_srt(self, mock_exists):
        """Test regeneration when SRT doesn't exist."""
        processor = AIProcessor()
        mock_exists.return_value = False  # SRT doesn't exist
        
        with pytest.raises(ValueError, match="SRTファイルが見つかりません"):
            processor.regenerate_suggestion("/path/to/test.mp4", "feedback")


class TestParseFeedback:
    """Test _parse_feedback method."""
    
    def test_parse_feedback_segment_count(self):
        """Test parsing segment count feedback."""
        processor = AIProcessor()
        
        result = processor._parse_feedback("5本に分けて")
        assert "5本に分けて" in result
        assert "話の区切りを優先" in result
        assert "均等に分割" not in result
    
    def test_parse_feedback_time_interval(self):
        """Test parsing time interval feedback."""
        processor = AIProcessor()
        
        result = processor._parse_feedback("3分ごとに分けて")
        assert "3分ごとに分けて" in result
        assert "時間間隔は目安" in result
    
    def test_parse_feedback_specific_time(self):
        """Test parsing specific time feedback."""
        processor = AIProcessor()
        
        result = processor._parse_feedback("5:30まで")
        assert "5:30まで" in result
        assert "指定された時刻は優先" in result
    
    def test_parse_feedback_shorter(self):
        """Test parsing 'shorter' feedback."""
        processor = AIProcessor()
        
        result = processor._parse_feedback("もっと短く")
        assert "もっと短く" in result
    
    def test_parse_feedback_longer(self):
        """Test parsing 'longer' feedback."""
        processor = AIProcessor()
        
        result = processor._parse_feedback("もっと長く")
        assert "もっと長く" in result

    def test_parse_feedback_segment_count_range_and_title_guidance(self):
        """本数レンジとタイトル品質の要望を補強することを確認"""
        processor = AIProcessor()

        result = processor._parse_feedback("8-9本くらいまで。タイトルはパート1みたいにしないで")
        assert "8-9本くらいまで" in result
        assert "指定された本数の範囲内に収めてください" in result
        assert "『パート1』のような連番だけの題名は禁止" in result

    def test_parse_feedback_does_not_treat_ordinal_honme_as_count(self):
        """1本目/2本目のような序数を分割本数指定に変換しない"""
        processor = AIProcessor()

        result = processor._parse_feedback(
            "1本目は 00:07:05 まで。\n"
            "2本目は 00:17:12 まで。\n"
            "タイトルとコメントしっかり書いてね。"
        )

        assert "1個のセグメントに分割" not in result
        assert "2個のセグメントに分割" not in result
        assert "1本目は 00:07:05 まで" in result
        assert "2本目は 00:17:12 まで" in result
        assert "各タイトルは内容が分かる具体的な日本語" in result


class TestFormatFullTranscript:
    """Test format_full_transcript method."""
    
    def test_format_full_transcript_success(self):
        """Test successful transcript formatting."""
        processor = AIProcessor()
        
        segments = [
            {"start_time": 0, "text": "Hello world"},
            {"start_time": 65, "text": "This is a test"},
            {"start_time": 3665, "text": "Final segment"}
        ]
        
        result = processor.format_full_transcript(segments)
        
        expected = "[00:00:00] Hello world\n[00:01:05] This is a test\n[01:01:05] Final segment"
        assert result == expected
    
    def test_format_full_transcript_empty(self):
        """Test formatting empty transcript."""
        processor = AIProcessor()
        
        result = processor.format_full_transcript([])
        assert result == "No transcript available"
    
    def test_format_full_transcript_missing_fields(self):
        """Test formatting with missing fields."""
        processor = AIProcessor()
        
        segments = [
            {"start_time": 0},  # Missing text
            {"text": "No time"}  # Missing start_time
        ]
        
        result = processor.format_full_transcript(segments)
        assert "[00:00:00] " in result
        assert "[00:00:00] No time" in result


class TestSecondsToTimestamp:
    """Test _seconds_to_timestamp method."""
    
    def test_seconds_to_timestamp_zero(self):
        """Test converting zero seconds."""
        processor = AIProcessor()
        
        result = processor._seconds_to_timestamp(0)
        assert result == "00:00:00"
    
    def test_seconds_to_timestamp_minutes(self):
        """Test converting minutes."""
        processor = AIProcessor()
        
        result = processor._seconds_to_timestamp(125)  # 2:05
        assert result == "00:02:05"
    
    def test_seconds_to_timestamp_hours(self):
        """Test converting hours."""
        processor = AIProcessor()
        
        result = processor._seconds_to_timestamp(3661)  # 1:01:01
        assert result == "01:01:01"
    
    def test_seconds_to_timestamp_float(self):
        """Test converting float seconds."""
        processor = AIProcessor()
        
        result = processor._seconds_to_timestamp(65.7)  # 1:05.7 -> 1:05
        assert result == "00:01:05"


class TestGetPlainTextInRange:
    """Test get_plain_text_in_range method."""
    
    def test_get_plain_text_in_range_success(self):
        """Test getting text in range."""
        processor = AIProcessor()
        processor.transcript_segments = [
            {"start_time": 0, "end_time": 5, "text": "First segment"},
            {"start_time": 5, "end_time": 10, "text": "Second segment"},
            {"start_time": 10, "end_time": 15, "text": "Third segment"},
            {"start_time": 15, "end_time": 20, "text": "Fourth segment"}
        ]
        
        result = processor.get_plain_text_in_range(3, 12)
        assert result == "Second segment Third segment"
    
    def test_get_plain_text_in_range_no_segments(self):
        """Test getting text when no segments exist."""
        processor = AIProcessor()
        processor.transcript_segments = []
        
        result = processor.get_plain_text_in_range(0, 10)
        assert result == ""
    
    def test_get_plain_text_in_range_no_match(self):
        """Test getting text when no segments match range."""
        processor = AIProcessor()
        processor.transcript_segments = [
            {"start_time": 0, "end_time": 5, "text": "First segment"},
            {"start_time": 5, "end_time": 10, "text": "Second segment"}
        ]
        
        result = processor.get_plain_text_in_range(20, 30)
        assert result == ""


class TestProcessConsultation:
    """Test process_consultation method."""
    
    @patch('os.path.exists')
    def test_process_consultation_no_srt(self, mock_exists):
        """Test consultation when SRT doesn't exist."""
        processor = AIProcessor()
        mock_exists.return_value = False
        
        result = processor.process_consultation("What is this about?", "/path/to/test.srt")
        
        assert "まず動画ファイルを選択して" in result
    
    @patch('os.path.exists')
    @patch('os.getenv')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_process_consultation_no_api_key(self, mock_splitter_class, mock_getenv, mock_exists):
        """Test consultation without API key."""
        processor = AIProcessor()
        mock_exists.return_value = True
        mock_getenv.return_value = None  # No API key
        
        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test", "start_time": 0}]
        
        result = processor.process_consultation("Question?", "/path/to/test.srt")
        
        assert "Claude APIキーが設定されていません" in result
    
    @patch('os.path.exists')
    @patch('os.getenv')
    @patch('splitter.core.ai.processor.AISplitter')
    @patch('pandas.read_csv')
    def test_process_consultation_success(self, mock_read_csv, mock_splitter_class, mock_getenv, mock_exists):
        """Test successful consultation."""
        processor = AIProcessor()
        mock_exists.return_value = True
        mock_getenv.side_effect = lambda key, default=None: {
            'CLAUDE_API_KEY': 'test-key',
            'CLAUDE_MODEL': 'claude-3-sonnet-20240229'
        }.get(key, default)
        
        # Mock CSV data
        mock_df = Mock()
        mock_df.to_string.return_value = "ID,ファイル名,終了時刻\n1,part1,00:05:00"
        mock_read_csv.return_value = mock_df
        
        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test content", "start_time": 0}]
        
        # Mock Anthropic client
        with patch('splitter.core.ai.processor.Anthropic') as mock_anthropic:
            mock_client = mock_anthropic.return_value
            mock_response = Mock()
            mock_response.content = [Mock(text="This is about testing.")]
            mock_client.messages.create.return_value = mock_response
            
            result = processor.process_consultation(
                "What is this video about?",
                "/path/to/test.srt",
                "/path/to/test.csv"
            )
            
            assert result == "This is about testing."
            mock_client.messages.create.assert_called_once()

    @patch('os.path.exists')
    @patch('os.getenv')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_process_consultation_includes_conversation_history(
        self,
        mock_splitter_class,
        mock_getenv,
        mock_exists,
    ):
        """Test consultation sends prior turns to the model."""
        processor = AIProcessor()
        mock_exists.return_value = True
        mock_getenv.side_effect = lambda key, default=None: {
            'CLAUDE_API_KEY': 'test-key',
            'CLAUDE_MODEL': 'claude-3-sonnet-20240229'
        }.get(key, default)

        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test content", "start_time": 0}]

        with patch('splitter.core.ai.processor.Anthropic') as mock_anthropic:
            mock_client = mock_anthropic.return_value
            mock_response = Mock()
            mock_response.content = [Mock(text="history aware response")]
            mock_client.messages.create.return_value = mock_response

            result = processor.process_consultation(
                "最後は短めにしたい？",
                "/path/to/test.srt",
                conversation_history=[
                    {"sender": "user", "message": "前半は細かく分けて"},
                    {"sender": "ai", "message": "前半を細かめに見ます"},
                    {"sender": "user", "message": "最後は短めにしたい？"},
                ],
            )

            assert result == "history aware response"
            _, kwargs = mock_client.messages.create.call_args
            assert kwargs["messages"][0]["content"] == "前半は細かく分けて"
            assert kwargs["messages"][1]["content"] == "前半を細かめに見ます"
            assert kwargs["messages"][-1]["content"] == "ユーザーの最新の質問:\n最後は短めにしたい？"
    
    @patch('os.path.exists')
    @patch('os.getenv')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_process_consultation_error(self, mock_splitter_class, mock_getenv, mock_exists):
        """Test consultation with error."""
        processor = AIProcessor()
        mock_exists.return_value = True
        mock_getenv.side_effect = lambda key, default=None: {
            'CLAUDE_API_KEY': 'test-key'
        }.get(key, default)
        
        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.side_effect = Exception("Parse error")
        
        result = processor.process_consultation("Question?", "/path/to/test.srt")
        
        assert "エラーが発生しました: Parse error" in result

    @patch('os.path.exists')
    @patch('os.getenv')
    @patch('splitter.core.ai.processor.call_provider_text')
    @patch('splitter.core.ai.processor.AISplitter')
    def test_process_consultation_gemini_success(
        self,
        mock_splitter_class,
        mock_call_provider_text,
        mock_getenv,
        mock_exists,
    ):
        """Test successful consultation via non-Anthropic provider."""
        processor = AIProcessor()
        mock_exists.return_value = True
        mock_getenv.side_effect = lambda key, default=None: {
            'GEMINI_API_KEY': 'test-gemini-key',
            'GEMINI_MODEL': 'gemini-2.5-flash'
        }.get(key, default)

        mock_splitter = mock_splitter_class.return_value
        mock_splitter.parse_srt_file.return_value = [{"text": "test content", "start_time": 0}]
        mock_call_provider_text.return_value = "Gemini consultation response"

        result = processor.process_consultation(
            "What is this video about?",
            "/path/to/test.srt",
            provider="gemini",
        )

        assert result == "Gemini consultation response"
        mock_call_provider_text.assert_called_once()
        args, kwargs = mock_call_provider_text.call_args
        assert args[:3] == ('gemini', 'gemini-2.5-flash', 'test-gemini-key')
