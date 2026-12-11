import os
import tempfile
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch, call
import pytest
import cv2
import numpy as np

from splitter.core.media.processor import (
    generate_thumbnails_by_opencv,
    split_video,
    process_single_video,
    process_mp4_files,
    split_audio,
    process_mp3_files
)


class TestGenerateThumbnailsByOpenCV:
    """generate_thumbnails_by_opencv関数のテストクラス"""

    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path

    def test_generate_thumbnails_success(self, video_path):
        """正常にサムネイルが生成される場合のテスト"""
        with tempfile.TemporaryDirectory() as temp_dir:
            # テスト実行 - 実際のビデオファイルを使用
            # filenameには名前のみ、output_mp4_nameには実際のパスを指定
            result = generate_thumbnails_by_opencv(
                output_dir=temp_dir,
                filename="movie-sample.mp4",
                output_mp4_name=str(video_path),
                thumbnail_interval=5,
                overwrite_thumbnails=True
            )

            # 検証 - 実際にサムネイルが生成されたかチェック
            thumbnail_dir = Path(temp_dir) / "movie-sample" / "candidates"
            assert thumbnail_dir.exists(), "Thumbnail directory should be created"
            
            thumbnail_files = list(thumbnail_dir.glob("*.png"))
            assert len(thumbnail_files) > 0, "At least one thumbnail should be generated"
            
            # 各サムネイルファイルが実際に存在し、サイズが0より大きいことを確認
            for thumb_file in thumbnail_files:
                assert thumb_file.stat().st_size > 0, f"Thumbnail {thumb_file} should not be empty"

    def test_generate_thumbnails_zero_interval(self, video_path):
        """thumbnail_intervalが0の場合のテスト"""
        with tempfile.TemporaryDirectory() as temp_dir:
            # thumbnail_intervalが0の場合は何もしない
            generate_thumbnails_by_opencv(
                output_dir=temp_dir,
                filename="movie-sample.mp4",
                output_mp4_name=str(video_path),
                thumbnail_interval=0,
                overwrite_thumbnails=True
            )

            # サムネイルディレクトリが作成されないことを確認
            thumbnail_dir = Path(temp_dir) / "movie-sample" / "candidates"
            assert not thumbnail_dir.exists(), "Thumbnail directory should not be created when interval is 0"

    def test_generate_thumbnails_video_open_failure(self):
        """動画ファイルが開けない場合のテスト"""
        with tempfile.TemporaryDirectory() as temp_dir:
            # 存在しない動画ファイルでテスト実行
            generate_thumbnails_by_opencv(
                output_dir=temp_dir,
                filename="nonexistent_video.mp4",
                output_mp4_name="nonexistent.mp4",
                thumbnail_interval=5,
                overwrite_thumbnails=True
            )

            # サムネイルディレクトリが作成されないことを確認
            thumbnail_dir = Path(temp_dir) / "nonexistent" / "candidates"
            assert not thumbnail_dir.exists(), "Thumbnail directory should not be created for invalid video"

    # Note: Detailed error handling tests are removed in favor of integration tests
    # that use actual video files. This provides more realistic testing.


class TestSplitVideo:
    """split_video関数のテストクラス"""

    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path

    def test_split_video_success(self, video_path):
        """動画分割が正常に動作する場合のテスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "split_output.mp4"
            
            # 最初の3秒を分割
            split_video(str(video_path), str(output_path), 0, 3)
            
            # 出力ファイルが作成されたことを確認
            assert output_path.exists()
            assert output_path.stat().st_size > 0

    def test_split_video_middle_segment(self, video_path):
        """動画の中間部分を分割する場合のテスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "middle_split.mp4"
            
            # 2秒から5秒までを分割
            split_video(str(video_path), str(output_path), 2, 5)
            
            # 出力ファイルが作成されたことを確認
            assert output_path.exists()


class TestProcessSingleVideo:
    """process_single_video関数のテストクラス"""

    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path

    @patch('splitter.core.media.processor.generate_thumbnails_by_opencv')
    def test_process_single_video_with_thumbnails(self, mock_generate_thumbnails, video_path):
        """サムネイル生成ありでの単一動画処理テスト"""
        
        # サムネイル生成をモック化
        mock_generate_thumbnails.return_value = None
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_single_video(
                file_name_base="test_video",
                end_time=3,
                base_video_path=str(video_path),
                output_dir=temp_dir,
                start_time=0,
                thumbnail_interval=7,  # 7秒間隔で1枚だけ生成
                overwrite_thumbnails=True
            )
            
            # 分割された動画ファイルが作成されたことを確認
            output_video = Path(temp_dir) / "test_video.mp4"
            assert output_video.exists()
            
            # サムネイル生成関数が呼ばれたことを確認
            # 実際の呼び出しパラメータを取得して検証
            assert mock_generate_thumbnails.called
            call_args = mock_generate_thumbnails.call_args[0]
            assert call_args[0] == temp_dir
            assert call_args[1] == "test_video"
            assert "test_video.mp4" in call_args[2]
            assert call_args[3] == 7
            assert call_args[4] == True

    def test_process_single_video_without_thumbnails(self, video_path):
        """サムネイル生成なしでの単一動画処理テスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_single_video(
                file_name_base="test_no_thumb",
                end_time=2,
                base_video_path=str(video_path),
                output_dir=temp_dir,
                start_time=0,
                thumbnail_interval=0,  # サムネイル生成なし
                overwrite_thumbnails=True
            )
            
            # 分割された動画ファイルが作成されたことを確認
            output_video = Path(temp_dir) / "test_no_thumb.mp4"
            assert output_video.exists()
            
            # サムネイルディレクトリが作成されていないことを確認
            thumbnail_dir = Path(temp_dir) / "test_no_thumb" / "candidates"
            assert not thumbnail_dir.exists()


class TestProcessMp4Files:
    """process_mp4_files関数のテストクラス"""

    @pytest.fixture
    def video_path(self):
        """Path to test video file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "movie-sample.mp4"
        if not path.exists():
            pytest.skip("Test video file not found")
        return path

    def test_process_mp4_files_multiple_segments(self, video_path):
        """複数セグメントの動画処理テスト"""
        
        split_info_list = [
            ("segment1", 3),
            ("segment2", 6),
            ("segment3", 9)
        ]
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_mp4_files(
                split_info_list=split_info_list,
                base_video_path=str(video_path),
                output_dir=temp_dir,
                thumbnail_interval=0,  # サムネイル生成なしで高速化
                overwrite_thumbnails=True,
                max_workers=2
            )
            
            # 各セグメントが作成されたことを確認
            for filename, _ in split_info_list:
                output_file = Path(temp_dir) / f"{filename}.mp4"
                assert output_file.exists()
                assert output_file.stat().st_size > 0

    @patch('splitter.core.media.processor.generate_thumbnails_by_opencv')
    def test_process_mp4_files_with_thumbnails(self, mock_generate_thumbnails, video_path):
        """サムネイル生成ありの動画処理テスト"""
        
        # サムネイル生成をモック化
        mock_generate_thumbnails.return_value = None
        
        # 25秒の動画から12秒と13秒のセグメントを作成
        split_info_list = [
            ("segment_12sec", 12),
            ("segment_13sec", 13)
        ]
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_mp4_files(
                split_info_list=split_info_list,
                base_video_path=str(video_path),
                output_dir=temp_dir,
                thumbnail_interval=7,  # 7秒間隔でサムネイル生成
                overwrite_thumbnails=True,
                max_workers=1
            )
            
            # 各セグメントのファイルが作成されたことを確認
            for filename, _ in split_info_list:
                # 動画ファイルが作成されたことを確認
                output_file = Path(temp_dir) / f"{filename}.mp4"
                assert output_file.exists()
                assert output_file.stat().st_size > 0
            
            # サムネイル生成関数が各セグメントに対して呼ばれたことを確認
            assert mock_generate_thumbnails.call_count == len(split_info_list)


class TestSplitAudio:
    """split_audio関数のテストクラス"""

    @pytest.fixture
    def audio_path(self):
        """Path to test audio file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "audio-sample.mp3"
        if not path.exists():
            pytest.skip("Test audio file not found")
        return path

    def test_split_audio_basic(self, audio_path):
        """基本的な音声分割テスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "split_audio.mp3"
            
            result = split_audio(
                base_audio_path=str(audio_path),
                output_file_name=str(output_path),
                start_time=0,
                end_time=3,
                track_number=1,
                artist="Test Artist",
                album="Test Album"
            )
            
            assert result is True
            assert output_path.exists()
            assert output_path.stat().st_size > 0

    def test_split_audio_with_all_metadata(self, audio_path):
        """全メタデータ付きの音声分割テスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "metadata_audio.mp3"
            
            result = split_audio(
                base_audio_path=str(audio_path),
                output_file_name=str(output_path),
                start_time=1,
                end_time=4,
                track_number=5,
                artist="Full Artist",
                album="Full Album",
                album_artist="Album Artist",
                composer="Composer Name",
                genre="Test Genre",
                year="2024",
                comment="Test Comment"
            )
            
            assert result is True
            assert output_path.exists()

    def test_split_audio_minimal_metadata(self, audio_path):
        """最小メタデータでの音声分割テスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "minimal_audio.mp3"
            
            result = split_audio(
                base_audio_path=str(audio_path),
                output_file_name=str(output_path),
                start_time=0,
                end_time=2
            )
            
            assert result is True
            assert output_path.exists()

    def test_split_audio_uses_explicit_title_for_metadata(self, audio_path):
        """CSVのタイトル列をメタデータtitleに使うテスト"""

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "title_audio.mp3"

            with patch('splitter.core.media.processor.build_metadata_command') as mock_build:
                mock_build.return_value = [
                    'ffmpeg', '-y', '-i', str(audio_path), '-ss', '0', '-to', '2', str(output_path)
                ]
                with patch('splitter.core.media.processor.resolve_ffmpeg_executable', return_value='ffmpeg'):
                    with patch('splitter.core.media.processor.convert_runtime_path_for_ffmpeg', side_effect=lambda p, _: p):
                        with patch('subprocess.call', return_value=0):
                            output_path.write_bytes(b'fake mp3 data')
                            result = split_audio(
                                base_audio_path=str(audio_path),
                                output_file_name=str(output_path),
                                start_time=0,
                                end_time=2,
                                title='Desired Title'
                            )

            assert result is True
            metadata = mock_build.call_args.args[4]
            assert metadata['title'] == 'Desired Title'

    def test_split_audio_invalid_input(self):
        """無効な入力ファイルでの音声分割テスト"""
        
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "invalid_audio.mp3"
            
            result = split_audio(
                base_audio_path="/nonexistent/audio.mp3",
                output_file_name=str(output_path),
                start_time=0,
                end_time=5
            )
            
            assert result is False
            assert not output_path.exists()


class TestProcessMp3Files:
    """process_mp3_files関数のテストクラス"""

    @pytest.fixture
    def audio_path(self):
        """Path to test audio file."""
        path = Path(__file__).parent.parent.parent / "fixtures" / "audio-sample.mp3"
        if not path.exists():
            pytest.skip("Test audio file not found")
        return path

    def test_process_mp3_files_multiple_tracks(self, audio_path):
        """複数トラックのMP3処理テスト"""
        
        split_info_list = [
            ("track1", 2),
            ("track2", 4),
            ("track3", 6)
        ]
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_mp3_files(
                split_info_list=split_info_list,
                base_audio_path=str(audio_path),
                output_dir=temp_dir,
                max_workers=2,
                update_track_numbers=True,
                artist="Album Artist",
                album="Test Album"
            )
            
            # 各トラックが作成されたことを確認
            for filename, _ in split_info_list:
                output_file = Path(temp_dir) / f"{filename}.mp3"
                assert output_file.exists()
                assert output_file.stat().st_size > 0

    def test_process_mp3_files_with_full_metadata(self, audio_path):
        """完全メタデータでのMP3処理テスト"""
        
        split_info_list = [("full_meta", 3)]
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_mp3_files(
                split_info_list=split_info_list,
                base_audio_path=str(audio_path),
                output_dir=temp_dir,
                max_workers=1,
                update_track_numbers=False,
                artist="Test Artist",
                album="Test Album", 
                album_artist="Album Artist",
                composer="Test Composer",
                genre="Rock",
                year="2024",
                comment="Full metadata test"
            )
            
            output_file = Path(temp_dir) / "full_meta.mp3"
            assert output_file.exists()

    def test_process_mp3_files_single_worker(self, audio_path):
        """単一ワーカーでのMP3処理テスト"""
        
        split_info_list = [("single_worker", 2)]
        
        with tempfile.TemporaryDirectory() as temp_dir:
            process_mp3_files(
                split_info_list=split_info_list,
                base_audio_path=str(audio_path),
                output_dir=temp_dir,
                max_workers=1
            )
            
            output_file = Path(temp_dir) / "single_worker.mp3"
            assert output_file.exists()