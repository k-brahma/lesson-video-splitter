"""prepare_upload_fields関数のテスト"""

import pytest

from uploader.cli.uploader import prepare_upload_fields


class TestPrepareUploadFields:
    """prepare_upload_fields関数のテストクラス"""

    @pytest.fixture
    def sample_row_data(self):
        """テスト用の行データ"""
        return {
            "course": "123",
            "title": "テスト動画",
            "list_comment": "リストコメント",
            "free_comment": "フリーコメント",
            "detail_comment": "詳細コメント",
            "admin_memo": "管理者メモ",
            "is_free": "True",
            "view_order": "1",
            "is_active": "True",
            "reviewed": "False"
        }

    def test_all_fields_present(self, sample_row_data):
        """全てのフィールドが存在する場合のテスト"""
        session = "test-session-id"
        movie_data = b"movie binary data"
        thumbnail_data = b"thumbnail binary data"
        movie_filename = "test_movie.mp4"
        thumbnail_filename = "test_thumbnail.png"
        
        fields = prepare_upload_fields(
            sample_row_data,
            session,
            movie_data,
            thumbnail_data,
            movie_filename,
            thumbnail_filename
        )
        
        # 基本フィールドの確認
        assert fields["session_value"] == "test-session-id"
        assert fields["course"] == "123"
        assert fields["title"] == "テスト動画"
        assert fields["list_comment"] == "リストコメント"
        assert fields["free_comment"] == "フリーコメント"
        assert fields["detail_comment"] == "詳細コメント"
        assert fields["admin_memo"] == "管理者メモ"
        assert fields["is_free"] == "True"
        assert fields["view_order"] == "1"
        assert fields["is_active"] == "True"
        assert fields["reviewed"] == "False"
        
        # ファイルフィールドの確認
        movie_tuple = fields["movie"]
        assert movie_tuple[0] == "test_movie.mp4"
        assert movie_tuple[1] == b"movie binary data"
        assert movie_tuple[2] == "video/mp4"
        
        thumbnail_tuple = fields["thumbnail"]
        assert thumbnail_tuple[0] == "test_thumbnail.png"
        assert thumbnail_tuple[1] == b"thumbnail binary data"
        assert thumbnail_tuple[2] == "image/jpeg"

    def test_missing_fields(self):
        """一部のフィールドが欠けている場合のテスト"""
        row_data = {
            "title": "テスト動画",
            "course": "123"
            # 他のフィールドは意図的に省略
        }
        
        fields = prepare_upload_fields(
            row_data,
            "session-id",
            b"movie",
            b"thumbnail",
            "movie.mp4",
            "thumbnail.png"
        )
        
        # 欠けているフィールドは空文字列になる
        assert fields["list_comment"] == ""
        assert fields["free_comment"] == ""
        assert fields["detail_comment"] == ""
        assert fields["admin_memo"] == ""
        assert fields["is_free"] == ""
        assert fields["view_order"] == ""
        assert fields["is_active"] == ""
        assert fields["reviewed"] == ""

    def test_type_conversion(self):
        """型変換のテスト"""
        row_data = {
            "course": 123,  # 数値
            "title": "テスト",
            "is_free": True,  # ブール値
            "view_order": 1  # 数値
        }
        
        fields = prepare_upload_fields(
            row_data,
            "session",
            b"movie",
            b"thumb",
            "m.mp4",
            "t.png"
        )
        
        # 全て文字列に変換される
        assert fields["course"] == "123"
        assert fields["is_free"] == "True"
        assert fields["view_order"] == "1"
        assert isinstance(fields["course"], str)
        assert isinstance(fields["is_free"], str)
        assert isinstance(fields["view_order"], str)

    def test_unicode_handling(self, sample_row_data):
        """Unicode文字の処理テスト"""
        sample_row_data["title"] = "テスト動画🎬"
        sample_row_data["detail_comment"] = "詳細コメント\n改行あり"
        
        fields = prepare_upload_fields(
            sample_row_data,
            "session",
            b"movie",
            b"thumb",
            "movie.mp4",
            "thumb.png"
        )
        
        assert fields["title"] == "テスト動画🎬"
        assert fields["detail_comment"] == "詳細コメント\n改行あり"