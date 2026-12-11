import json
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from typing import Any, Dict

# Load .env file (will automatically find it in project root)
load_dotenv()

logger = logging.getLogger(__name__)


class ConfigManager:
    """
    設定ファイルを管理するクラス。
    JSON形式の設定ファイルから各種設定値を取得する機能を提供します。
    """

    def __init__(self, config_file_path=None, sample_file_path=None):
        """
        コンフィグマネージャーを初期化します。

        :param config_file_path: 設定ファイルのパス。Noneの場合は、デフォルトのパスを使用します。
        """
        if config_file_path is None:
            # プロジェクトのルートディレクトリを取得
            root_dir = Path(__file__).parent.parent
            config_file_path = root_dir / "common" / "config.json"

        self.config_file_path = Path(config_file_path)
        if sample_file_path is None:
            self.sample_file_path = self.config_file_path.with_name("config-sample.json")
        else:
            self.sample_file_path = Path(sample_file_path)
        self.config_data = self._load_config()

    @staticmethod
    def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
        """Merge nested dictionaries without losing unspecified defaults."""
        merged = dict(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = ConfigManager._deep_merge(merged[key], value)
            else:
                merged[key] = value
        return merged

    def _load_json_file(self, file_path: Path) -> Dict[str, Any]:
        """Load a JSON config file and return an empty dict on failure."""
        try:
            if file_path.exists():
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
                logger.warning("設定ファイルの形式が不正です: %s", file_path)
        except Exception as e:
            logger.error(f"設定ファイルの読み込み中にエラーが発生しました: {file_path} / {e}")
        return {}

    def _load_config(self):
        """
        設定ファイルを読み込みます。

        :return: 設定データを含む辞書
        """
        sample_config = self._load_json_file(self.sample_file_path)
        local_config = self._load_json_file(self.config_file_path)
        return self._deep_merge(sample_config, local_config)

    def save(self):
        """
        現在の設定データを JSON ファイルへ保存します。
        """
        try:
            config_path = Path(self.config_file_path)
            config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(self.config_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"設定ファイルの保存中にエラーが発生しました: {e}")
            raise

    def set(self, section, key, value, persist=True):
        """
        指定されたセクションとキーに設定値を保存します。

        :param section: セクション名
        :param key: キー名
        :param value: 保存する値
        :param persist: True の場合は即座に JSON ファイルへ保存
        """
        if section not in self.config_data or not isinstance(self.config_data.get(section), dict):
            self.config_data[section] = {}
        self.config_data[section][key] = value

        if persist:
            self.save()

    def get(self, section, key, default=None):
        """
        指定されたセクションとキーの設定値を取得します。
        まず環境変数から検索し、なければJSONファイルから取得します。

        :param section: セクション名
        :param key: キー名
        :param default: 設定値が見つからない場合のデフォルト値
        :return: 設定値、または見つからない場合はデフォルト値
        """
        # Map config keys to environment variable names
        env_mapping = {
            ("Splitter", "default_workers"): "DEFAULT_WORKERS",
            ("Splitter", "default_thumbnail_interval"): "DEFAULT_THUMBNAIL_INTERVAL",
            ("Splitter", "ai_suggestion_enabled"): "AI_SUGGESTION_ENABLED",
            ("Splitter", "max_transcribe_wait_time"): "TRANSCRIBE_MAX_WAIT_TIME",
            ("Uploader", "upload_timeout"): "UPLOAD_TIMEOUT",
            ("Uploader", "retry_count"): "RETRY_COUNT",
        }
        
        # First try to get from environment variable
        env_key = env_mapping.get((section, key))
        if env_key:
            env_value = os.getenv(env_key)
            if env_value is not None:
                # Convert string values to appropriate types
                if env_value.lower() in ['true', 'false']:
                    return env_value.lower() == 'true'
                return env_value
        
        # Fall back to JSON config
        try:
            return self.config_data.get(section, {}).get(key, default)
        except Exception:
            return default

    def getint(self, section, key, default=0):
        """
        指定されたセクションとキーの設定値を整数として取得します。
        まず環境変数から検索し、なければJSONファイルから取得します。

        :param section: セクション名
        :param key: キー名
        :param default: 設定値が見つからない場合のデフォルト値
        :return: 整数の設定値、または見つからない場合はデフォルト値
        """
        try:
            value = self.get(section, key)
            if value is None:
                return default
            return int(value)
        except (ValueError, TypeError):
            return default
    
    def getbool(self, section, key, default=False):
        """
        指定されたセクションとキーの設定値をブール値として取得します。
        
        :param section: セクション名
        :param key: キー名
        :param default: 設定値が見つからない場合のデフォルト値
        :return: ブール値の設定値、または見つからない場合はデフォルト値
        """
        value = self.get(section, key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ['true', '1', 'yes', 'on']
        return bool(value)


# シングルトンインスタンスの作成
config_manager = ConfigManager()
