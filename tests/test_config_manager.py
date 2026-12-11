import json
import os
import tempfile
from pathlib import Path

import pytest

from common.ini import ConfigManager


class TestConfigManager:
    """ConfigManagerクラスのテストクラス"""

    def test_init_with_default_path(self):
        """デフォルトパスでの初期化テスト"""
        config_manager = ConfigManager()
        expected_path = Path(config_manager.config_file_path)
        assert expected_path.name == "config.json"
        assert "common" in str(expected_path)

    def test_init_with_custom_path(self):
        """カスタムパスでの初期化テスト"""
        custom_path = Path("custom_config.json")
        config_manager = ConfigManager(custom_path)
        assert config_manager.config_file_path == custom_path

    def test_load_config_with_valid_file(self):
        """有効な設定ファイルの読み込みテスト"""
        # テスト用の一時ファイルを作成
        test_config = {"TestSection": {"test_key": "test_value", "test_int": 42}}

        with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".json") as temp:
            json.dump(test_config, temp)
            temp_path = temp.name

        try:
            # テスト用の設定ファイルでConfigManagerを初期化
            config_manager = ConfigManager(temp_path)

            # 設定が正しく読み込まれたことを確認
            assert config_manager.config_data == test_config
        finally:
            # テスト後に一時ファイルを削除
            os.unlink(temp_path)

    def test_load_config_with_nonexistent_file(self):
        """存在しないファイルの読み込みテスト"""
        non_existent_path = Path("non_existent_config.json")
        config_manager = ConfigManager(non_existent_path)
        assert config_manager.config_data == {}

    def test_load_config_falls_back_to_sample_file(self, monkeypatch):
        """ローカル設定がなくても sample 設定を読み込めることをテスト"""
        monkeypatch.delenv("DEFAULT_WORKERS", raising=False)
        monkeypatch.delenv("DEFAULT_THUMBNAIL_INTERVAL", raising=False)
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            sample_path = Path(temp_dir) / "config-sample.json"
            sample_path.write_text(
                json.dumps({"General": {"input_dir": "data"}, "Splitter": {"default_workers": 4}}),
                encoding="utf-8",
            )

            config_manager = ConfigManager(config_path, sample_path)

            assert config_manager.get("General", "input_dir") == "data"
            assert config_manager.getint("Splitter", "default_workers") == 4

    def test_load_config_overlays_local_values_on_sample(self, monkeypatch):
        """sample 設定を保持したまま local 設定で上書きすることをテスト"""
        monkeypatch.delenv("DEFAULT_WORKERS", raising=False)
        monkeypatch.delenv("DEFAULT_THUMBNAIL_INTERVAL", raising=False)
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            sample_path = Path(temp_dir) / "config-sample.json"
            sample_path.write_text(
                json.dumps(
                    {
                        "General": {"input_dir": "data", "splitter_ai_provider": "anthropic"},
                        "Splitter": {"default_workers": 4, "default_thumbnail_interval": 5},
                    }
                ),
                encoding="utf-8",
            )
            config_path.write_text(
                json.dumps(
                    {
                        "General": {"input_dir": "/tmp/override"},
                        "Splitter": {"default_workers": 8},
                    }
                ),
                encoding="utf-8",
            )

            config_manager = ConfigManager(config_path, sample_path)

            assert config_manager.get("General", "input_dir") == "/tmp/override"
            assert config_manager.get("General", "splitter_ai_provider") == "anthropic"
            assert config_manager.getint("Splitter", "default_workers") == 8
            assert config_manager.getint("Splitter", "default_thumbnail_interval") == 5

    def test_get_existing_value(self):
        """存在する設定値の取得テスト"""
        # テスト用の設定データ
        test_config = {"TestSection": {"test_key": "test_value"}}

        # モックのConfigManagerを作成
        config_manager = ConfigManager()
        config_manager.config_data = test_config

        # 存在する設定値を取得できることを確認
        assert config_manager.get("TestSection", "test_key") == "test_value"

    def test_get_nonexistent_value(self):
        """存在しない設定値の取得テスト"""
        config_manager = ConfigManager()
        config_manager.config_data = {}

        # 存在しない設定値を取得すると、デフォルト値が返されることを確認
        assert config_manager.get("NonExistentSection", "non_existent_key") is None
        assert config_manager.get("NonExistentSection", "non_existent_key", "default") == "default"

    def test_getint_with_valid_int(self):
        """getintメソッドが整数値を正しく取得できることをテスト"""
        # テスト用の設定データ
        test_config = {"TestSection": {"test_int": 42}}

        # モックのConfigManagerを作成
        config_manager = ConfigManager()
        config_manager.config_data = test_config

        # 整数値を取得できることを確認
        assert config_manager.getint("TestSection", "test_int") == 42

    def test_getint_with_string_int(self):
        """getintメソッドが文字列の整数を正しく変換できることをテスト"""
        # テスト用の設定データ
        test_config = {"TestSection": {"test_string_int": "42"}}

        # モックのConfigManagerを作成
        config_manager = ConfigManager()
        config_manager.config_data = test_config

        # 文字列の整数値を変換できることを確認
        assert config_manager.getint("TestSection", "test_string_int") == 42

    def test_getint_with_invalid_value(self):
        """getintメソッドが無効な値に対してデフォルト値を返すことをテスト"""
        # テスト用の設定データ
        test_config = {"TestSection": {"test_invalid": "not_an_int"}}

        # モックのConfigManagerを作成
        config_manager = ConfigManager()
        config_manager.config_data = test_config

        # 無効な値を変換しようとすると、デフォルト値が返されることを確認
        assert config_manager.getint("TestSection", "test_invalid") == 0
        assert config_manager.getint("TestSection", "test_invalid", 999) == 999

    def test_getint_with_nonexistent_value(self):
        """getintメソッドが存在しない値に対してデフォルト値を返すことをテスト"""
        config_manager = ConfigManager()
        config_manager.config_data = {}

        # 存在しない値を取得しようとすると、デフォルト値が返されることを確認
        assert config_manager.getint("NonExistentSection", "non_existent_key") == 0
        assert config_manager.getint("NonExistentSection", "non_existent_key", 999) == 999

    def test_set_updates_config_data(self):
        """setメソッドがメモリ上の設定値を更新することをテスト"""
        config_manager = ConfigManager()
        config_manager.config_data = {}

        config_manager.set("General", "input_dir", "/tmp/demo", persist=False)

        assert config_manager.config_data["General"]["input_dir"] == "/tmp/demo"

    def test_set_persists_to_file(self):
        """setメソッドが設定ファイルへ保存することをテスト"""
        with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".json") as temp:
            json.dump({}, temp)
            temp_path = temp.name

        try:
            config_manager = ConfigManager(temp_path)
            config_manager.set("General", "input_dir", "/tmp/demo", persist=True)

            with open(temp_path, "r", encoding="utf-8") as f:
                saved = json.load(f)

            assert saved["General"]["input_dir"] == "/tmp/demo"
        finally:
            os.unlink(temp_path)
