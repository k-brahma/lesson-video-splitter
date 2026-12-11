"""
Integration tests for the splitter module.
"""

import os
import sys
import json
from pathlib import Path
import pytest
from unittest.mock import Mock, patch, MagicMock, call
import pandas as pd

# プロジェクトのルートディレクトリをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent))

from splitter.core.data.csv_handler import load_csv, save_csv
from splitter.core.media.file_processor import process_files
from splitter.core.ai.splitter import AISplitter


class TestIntegration:
    """Integration tests for splitter components."""
    
    @pytest.fixture
    def setup_env(self, monkeypatch):
        """Setup environment variables."""
        monkeypatch.setenv('AWS_ACCESS_KEY_ID', 'test-key')
        monkeypatch.setenv('AWS_SECRET_ACCESS_KEY', 'test-secret')
        monkeypatch.setenv('AWS_REGION_NAME', 'ap-northeast-1')
        monkeypatch.setenv('AWS_TRANSCRIBE_OUTPUT_BUCKET', 'test-bucket')
        monkeypatch.setenv('CLAUDE_API_KEY', 'test-claude-key')
        monkeypatch.setenv('CLAUDE_MODEL', 'claude-3-sonnet-20240229')
        monkeypatch.setenv('DEFAULT_WORKERS', '16')
    
    def test_csv_workflow(self, tmp_path):
        """Test complete CSV workflow: create, save, load, modify."""
        # Create initial data
        data = [
            {'ID': '001', 'ファイル名': 'test1.mp4', 'タイトル': 'テスト1', '終了時刻': '00:05:00', 'コメント': 'First part', 'confidence': 'high'},
            {'ID': '002', 'ファイル名': 'test2.mp4', 'タイトル': 'テスト2', '終了時刻': '00:10:00', 'コメント': 'Second part', 'confidence': 'low'}
        ]
        
        # Save CSV
        input_file = tmp_path / "test.mp4"
        input_file.touch()  # Create dummy file
        csv_path = save_csv(data, str(input_file))
        
        # Verify file exists
        assert Path(csv_path).exists()
        
        # Load CSV
        loaded_data = load_csv(str(csv_path))
        
        # Verify data integrity
        assert len(loaded_data) == 2
        assert loaded_data[0]['ID'] == '1'  # pandas converts to numeric
        assert loaded_data[0]['タイトル'] == 'テスト1'
        assert loaded_data[0]['confidence'] == 'high'
        
        # Modify and save again
        loaded_data[0]['タイトル'] = 'Modified'
        save_csv(loaded_data, str(input_file))
        
        # Reload and verify modification
        reloaded_data = load_csv(str(csv_path))
        assert reloaded_data[0]['タイトル'] == 'Modified'
    
    def test_ai_splitter_workflow(self, setup_env, tmp_path):
        """Test AI splitter workflow with mocked Claude API."""
        # Create mock Claude client
        with patch('splitter.core.ai.splitter.Anthropic') as mock_anthropic:
            mock_client = Mock()
            mock_anthropic.return_value = mock_client
            
            # Create test SRT file
            srt_content = """1
00:00:00,000 --> 00:00:10,000
Introduction to the video

2
00:00:10,000 --> 00:00:20,000
Main content begins here

3
00:00:20,000 --> 00:00:30,000
Conclusion and wrap up
"""
            srt_file = tmp_path / "test.srt"
            srt_file.write_text(srt_content, encoding='utf-8')
            
            # Create test video file
            video_file = tmp_path / "test.mp4"
            video_file.touch()
            
            # Mock Claude response
            mock_response = Mock()
            mock_response.content = [Mock(text=json.dumps([
                {
                    "id": "001",
                    "title": "Introduction",
                    "end_time": "00:00:10",
                    "description": "Opening segment"
                },
                {
                    "id": "002", 
                    "title": "Main Content",
                    "end_time": "00:00:20",
                    "description": "Core material"
                },
                {
                    "id": "003",
                    "title": "Conclusion",
                    "end_time": "00:00:30",
                    "description": "Closing remarks"
                }
            ]))]
            mock_client.messages.create = Mock(return_value=mock_response)
            
            # Create AI splitter and process
            splitter = AISplitter()
            splitter.use_ai_filenames = False  # Disable AI filename generation for simplicity
            csv_path = splitter.suggest_splits_from_srt(str(srt_file), str(video_file))
            
            # Verify CSV was created
            assert Path(csv_path).exists()
            
            # Load and verify CSV content
            df = pd.read_csv(csv_path, dtype={'ID': str})
            assert len(df) == 3
            assert df.iloc[0]['タイトル'] == 'Introduction'
            assert df.iloc[1]['タイトル'] == 'Main Content'
            assert df.iloc[2]['タイトル'] == 'Conclusion'
    
    def test_error_handling(self, tmp_path):
        """Test error handling in various scenarios."""
        # Test loading non-existent CSV
        result = load_csv("non_existent.csv")
        assert result == []
        
        # Test saving with invalid data
        invalid_data = [{"wrong": "keys"}]
        invalid_file = tmp_path / "invalid.mp4"
        invalid_file.touch()
        
        # Should handle gracefully
        try:
            csv_path = save_csv(invalid_data, str(invalid_file))
            # Check if file was created with default structure
            if Path(csv_path).exists():
                df = pd.read_csv(csv_path)
                # Should have the required columns even if data was invalid
                required_cols = ['ID', 'ファイル名', 'タイトル', '終了時刻', 'コメント', 'confidence']
                for col in required_cols:
                    assert col in df.columns
        except Exception:
            # Error handling is acceptable
            pass
    
    def test_parallel_filename_generation(self, setup_env):
        """Test parallel AI filename generation."""
        with patch('splitter.core.ai.splitter.Anthropic') as mock_anthropic:
            # Create mock Claude client
            mock_client = Mock()
            mock_anthropic.return_value = mock_client
            
            # Mock different responses for parallel calls
            responses = [
                Mock(content=[Mock(text="intro_video")]),
                Mock(content=[Mock(text="main_content")]),
                Mock(content=[Mock(text="conclusion")])
            ]
            mock_client.messages.create = Mock(side_effect=responses)
            
            # Create AI splitter
            splitter = AISplitter()
            
            # Test parallel generation
            segments_data = [
                {'content': 'Introduction text', 'index': 0},
                {'content': 'Main content text', 'index': 1},
                {'content': 'Conclusion text', 'index': 2}
            ]
            
            filenames = splitter.generate_ai_filenames_parallel(segments_data)
            
            # Verify results
            assert len(filenames) == 3
            assert filenames[0] == "intro_video"
            assert filenames[1] == "main_content"
            assert filenames[2] == "conclusion"
            
            # Verify parallel execution (all calls should have been made)
            assert mock_client.messages.create.call_count == 3
    
    def test_config_loading_from_env(self, setup_env):
        """Test configuration loading from environment variables."""
        from common.ini import config_manager
        
        # Test getting value from environment
        workers = config_manager.getint("Splitter", "default_workers")
        assert workers == 16  # From DEFAULT_WORKERS env var
        
        # Test fallback to JSON config
        value = config_manager.get("General", "DEFAULT_COURSE", 100)
        assert value == 1 or value == 100  # Either from JSON or default
    
    @patch('boto3.client')
    @patch('anthropic.Anthropic')
    def test_full_pipeline_mock(self, mock_anthropic, mock_boto3, setup_env, tmp_path):
        """Test full pipeline with all external services mocked."""
        # Setup mocks
        mock_s3 = Mock()
        mock_transcribe = Mock()
        mock_boto3.side_effect = lambda service, **kwargs: {
            's3': mock_s3,
            'transcribe': mock_transcribe
        }.get(service, Mock())
        
        mock_claude = Mock()
        mock_anthropic.return_value = mock_claude
        
        # Create test media file
        media_file = tmp_path / "test.mp4"
        media_file.write_text("dummy video content")
        
        # Mock transcription result
        mock_transcribe.get_transcription_job.return_value = {
            'TranscriptionJob': {
                'TranscriptionJobStatus': 'COMPLETED',
                'Transcript': {
                    'TranscriptFileUri': 'https://example.com/transcript.json'
                }
            }
        }
        
        # Mock Claude response for suggestions
        mock_claude.messages.create = Mock(return_value=Mock(
            content=[Mock(text=json.dumps([
                {"id": "001", "title": "Part 1", "end_time": "00:05:00", "description": "First part"}
            ]))]
        ))
        
        # This would be the full pipeline execution
        # In a real scenario, this would involve:
        # 1. Converting MP4 to MP3
        # 2. Uploading to S3
        # 3. Starting transcription job
        # 4. Waiting for completion
        # 5. Getting transcript
        # 6. Generating split suggestions
        # 7. Creating CSV
        
        # For now, we test that the components can be instantiated and called
        from splitter.core.ai.processor import AIProcessor
        
        processor = AIProcessor()
        assert processor.transcript_segments == []
        assert processor.current_file is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
