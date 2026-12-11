"""
AISplitterのテスト
"""

import os
import sys
from pathlib import Path
import pytest
from unittest.mock import Mock, patch, MagicMock
import json
import pandas as pd

# プロジェクトのルートディレクトリをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from splitter.core.ai.splitter import AISplitter


class TestAISplitter:
    """AISplitterのテストクラス"""
    
    @pytest.fixture
    def mock_env(self, monkeypatch):
        """環境変数のモック"""
        monkeypatch.setenv('CLAUDE_API_KEY', 'test-claude-key')
        monkeypatch.setenv('CLAUDE_MODEL', 'claude-3-sonnet-20240229')
    
    @pytest.fixture
    def service(self, mock_env):
        """AISplitterのインスタンス"""
        with patch('anthropic.Anthropic'):
            return AISplitter()
    
    def test_init_without_api_key(self, monkeypatch):
        """APIキーなしでの初期化テスト"""
        monkeypatch.delenv('CLAUDE_API_KEY', raising=False)
        
        with pytest.raises(ValueError, match="CLAUDE_API_KEY"):
            AISplitter()
    
    def test_srt_time_to_seconds(self, service):
        """SRT時刻から秒数への変換テスト"""
        assert service._srt_time_to_seconds("00:00:00,000") == 0
        assert service._srt_time_to_seconds("00:01:00,000") == 60
        assert service._srt_time_to_seconds("01:00:00,000") == 3600
        assert service._srt_time_to_seconds("00:00:01,500") == 1.5
        assert service._srt_time_to_seconds("01:23:45,678") == 5025.678
    
    def test_seconds_to_hhmmss(self, service):
        """秒数からHH:MM:SS形式への変換テスト"""
        assert service._seconds_to_hhmmss(0) == "00:00:00"
        assert service._seconds_to_hhmmss(60) == "00:01:00"
        assert service._seconds_to_hhmmss(3600) == "01:00:00"
        assert service._seconds_to_hhmmss(5025.678) == "01:23:45"
    
    def test_parse_srt_file(self, service, tmp_path):
        """SRTファイル解析のテスト"""
        # テスト用SRTファイルを作成
        srt_content = """1
00:00:00,000 --> 00:00:02,000
こんにちは

2
00:00:02,500 --> 00:00:05,000
これはテストです

3
00:00:05,500 --> 00:00:08,000
SRTファイルの解析テスト
"""
        srt_file = tmp_path / "test.srt"
        srt_file.write_text(srt_content, encoding='utf-8')
        
        # 解析実行
        segments = service.parse_srt_file(str(srt_file))
        
        # 結果を検証
        assert len(segments) == 3
        assert segments[0]['text'] == "こんにちは"
        assert segments[0]['start_time'] == 0
        assert segments[0]['end_time'] == 2
        assert segments[1]['text'] == "これはテストです"
        assert segments[2]['text'] == "SRTファイルの解析テスト"
    
    def test_parse_srt_file_empty(self, service, tmp_path):
        """空のSRTファイル解析のテスト"""
        srt_file = tmp_path / "empty.srt"
        srt_file.write_text("", encoding='utf-8')
        
        segments = service.parse_srt_file(str(srt_file))
        
        assert segments == []
    
    def test_generate_split_suggestions_success(self, service):
        """分割提案生成の成功テスト"""
        # AIファイル名生成を無効化してテスト
        service.use_ai_filenames = False
        
        # モックセグメント
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': 'イントロダクション'},
            {'start_time': 60, 'end_time': 180, 'text': 'メインコンテンツ'},
            {'start_time': 180, 'end_time': 240, 'text': 'まとめ'}
        ]
        
        # Claudeのレスポンスをモック
        mock_response = Mock()
        mock_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "イントロ",
                "end_time": "00:01:00",
                "description": "導入部分"
            },
            {
                "id": "002",
                "title": "メイン",
                "end_time": "00:03:00",
                "description": "主要内容"
            },
            {
                "id": "003",
                "title": "エンディング",
                "end_time": "00:04:00",
                "description": "締めくくり"
            }
        ]))]
        
        service.client.messages.create = Mock(return_value=mock_response)
        
        # 実行
        suggestions = service.generate_split_suggestions(segments, "テスト動画")
        
        # 検証 - 日本語が英語に変換されてサニタイズされる
        assert len(suggestions) == 3
        assert suggestions[0]['id'] == "001"
        assert suggestions[0]['title'] == "イントロ"
        assert suggestions[0]['filename'] == "001_intro"  # 拡張子なし、英語変換
        assert suggestions[0]['comment'] == "導入部分"

    def test_extract_json_list_accepts_markdown_fenced_json(self, service):
        """説明文とコードフェンス付きのAI応答からJSON配列を抽出する"""
        response_text = """以下が分割案です。
```json
[
  {
    "id": "001",
    "title": "イントロ",
    "end_time": "00:01:00",
    "description": "導入部分",
  }
]
```
"""

        suggestions = service._extract_json_list(response_text)

        assert suggestions[0]["title"] == "イントロ"
        assert suggestions[0]["description"] == "導入部分"

    def test_extract_json_list_accepts_wrapped_suggestions(self, service):
        """suggestionsキーで包まれたAI応答も提案配列として扱う"""
        response_text = json.dumps({
            "suggestions": [
                {
                    "id": "001",
                    "title": "メイン",
                    "end_time": "00:03:00",
                    "description": "主要内容",
                }
            ]
        })

        suggestions = service._extract_json_list(response_text)

        assert len(suggestions) == 1
        assert suggestions[0]["title"] == "メイン"
        assert suggestions[0]["description"] == "主要内容"

    def test_generate_split_suggestions_retries_json_parse_failure(self, service):
        """JSON抽出に失敗しても即fallbackせず、再生成した応答を採用する"""
        service.use_ai_filenames = False
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': 'イントロダクション'},
            {'start_time': 60, 'end_time': 180, 'text': 'メインコンテンツ'},
            {'start_time': 180, 'end_time': 240, 'text': 'まとめ'}
        ]

        invalid_response = Mock()
        invalid_response.content = [Mock(text="分割案: イントロ、メイン、まとめ")]
        valid_response = Mock()
        valid_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "イントロ",
                "end_time": "00:01:00",
                "description": "導入部分"
            },
            {
                "id": "002",
                "title": "メイン",
                "end_time": "00:03:00",
                "description": "主要内容"
            },
            {
                "id": "003",
                "title": "エンディング",
                "end_time": "00:04:00",
                "description": "締めくくり"
            }
        ]))]
        service.client.messages.create = Mock(side_effect=[invalid_response, valid_response])

        suggestions = service.generate_split_suggestions(segments, "テスト動画")

        assert [item["title"] for item in suggestions] == ["イントロ", "メイン", "エンディング"]
        assert service.client.messages.create.call_count == 2
        assert service.last_generation_used_fallback is False
    
    def test_generate_split_suggestions_api_error(self, service):
        """API エラー時のデフォルト分割テスト"""
        # モックセグメント
        segments = [
            {'start_time': 0, 'end_time': 600, 'text': 'テストコンテンツ'}
        ]
        
        # APIエラーをモック
        service.client.messages.create = Mock(side_effect=Exception("API Error"))
        
        # 実行
        suggestions = service.generate_split_suggestions(segments, "テスト動画")
        
        # デフォルト分割が返されることを確認
        assert len(suggestions) >= 1
        assert suggestions[0]['title'] == "テストコンテンツ"
        assert suggestions[0]['comment'].startswith("自動分割案:")
        assert service.last_generation_used_fallback is True

    def test_generate_split_suggestions_formats_provider_error(self, service):
        """provider エラー詳細が人間向けに整形されることを確認"""
        segments = [
            {'start_time': 0, 'end_time': 600, 'text': 'テストコンテンツ'}
        ]

        class FakeAnthropicError(Exception):
            __module__ = "anthropic"

        service.client.messages.create = Mock(
            side_effect=FakeAnthropicError(
                "Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'prompt is too long'}}"
            )
        )

        service.generate_split_suggestions(segments, "テスト動画")

        assert service.last_generation_error_detail == "Anthropic 400 / prompt is too long"
        assert "Anthropic 400 / prompt is too long" in (service.last_generation_message or "")
    
    def test_generate_default_suggestions(self, service):
        """デフォルト分割提案のテスト"""
        # 15分相当で、自然な字幕境界が丸時刻から少しずれているセグメント
        segments = [
            {'start_time': 0, 'end_time': 121, 'text': '導入です。'},
            {'start_time': 123, 'end_time': 298, 'text': '最初の説明です。'},
            {'start_time': 301, 'end_time': 487, 'text': '次に具体例を見ます。'},
            {'start_time': 490, 'end_time': 612, 'text': 'ここでポイントを整理します。'},
            {'start_time': 615, 'end_time': 899, 'text': '最後にまとめます。'}
        ]

        # デフォルト分割を生成
        suggestions = service._generate_default_suggestions(segments)

        # 字幕境界ベースで、丸い 5 分刻みではない点を選ぶことを確認
        assert len(suggestions) >= 2
        assert suggestions[-1]['end_time'] == "00:14:59"
        assert suggestions[0]['end_time'] in {"00:04:58", "00:08:07", "00:10:12"}
        assert all(suggestion['end_time'] not in {"00:05:00", "00:10:00", "00:15:00"} for suggestion in suggestions[:-1])
        assert all(not suggestion['title'].startswith("パート ") for suggestion in suggestions)
        assert all(suggestion['comment'].startswith("自動分割案:") for suggestion in suggestions)

    def test_fallback_respects_requested_segment_count(self, service):
        """AI応答が使えず自動分割案になっても、ユーザー指定の本数を守る"""
        segments = [
            {'start_time': index * 60, 'end_time': index * 60 + 58, 'text': f'話題{index}の説明です。'}
            for index in range(90)
        ]

        with patch.object(service, '_call_model', return_value='[{"id": "001", "title": "途中で') as mock_call:
            suggestions = service.generate_split_suggestions(
                segments,
                additional_instruction="4-5本くらいに分割するイメージで。",
            )

        assert service.last_generation_used_fallback is True
        assert 4 <= len(suggestions) <= 5
        assert "目安の分割本数=5" in mock_call.call_args_list[0].args[0]

    def test_call_model_uses_generous_output_budget(self, service):
        """推論トークンで応答が途切れないよう、十分な出力上限で呼び出す"""
        service.provider = "openai"
        service.api_key = "test-key"
        with patch('splitter.core.ai.splitter.call_provider_text', return_value="[]") as mock_call:
            service._call_model("prompt")

        assert mock_call.call_args.kwargs["max_output_tokens"] >= 16000

    def test_generate_default_suggestions_empty(self, service):
        """空のセグメントでのデフォルト分割テスト"""
        suggestions = service._generate_default_suggestions([])
        assert suggestions == []

    def test_build_generation_prompt_compresses_long_inputs(self, service):
        """長尺入力でも prompt が予算内に圧縮されることを確認"""
        segments = []
        current_time = 0.0
        for idx in range(600):
            text = f"セグメント{idx} " + ("長い説明文 " * 40)
            segments.append(
                {
                    "start_time": current_time,
                    "end_time": current_time + 8.0,
                    "text": text,
                }
            )
            current_time += 8.5

        candidates = service._build_boundary_candidates(segments)
        prompt = service._build_generation_prompt(
            segments,
            candidates,
            video_title="長尺テスト",
            total_duration=int(round(segments[-1]["end_time"])),
            conversation_context="なし",
            additional_instruction="8-9本にしてください",
            segment_count_guidance="ユーザー指定レンジは 8〜9 本。この範囲から外れない",
            duration_guidance="明示指定なし",
        )

        assert len(prompt) <= service.PROMPT_CHAR_BUDGET
        assert "候補境界一覧" in prompt
        assert ("長尺動画のため" in prompt) or ("全候補" in prompt)

    def test_build_boundary_candidates(self, service):
        """字幕境界から候補が作られることを確認"""
        segments = [
            {'start_time': 0, 'end_time': 9.2, 'text': '導入を説明します。'},
            {'start_time': 10.8, 'end_time': 23.4, 'text': 'では次の話題です。'},
            {'start_time': 24.0, 'end_time': 33.9, 'text': 'まとめに入ります。'},
        ]

        candidates = service._build_boundary_candidates(segments)

        assert [candidate['timecode'] for candidate in candidates] == ["00:00:09", "00:00:23"]
        assert candidates[0]['gap_to_next'] == 1.6
        assert "導入を説明します。" in candidates[0]['prev_text']
        assert "では次の話題です。" in candidates[0]['next_text']

    def test_generate_split_suggestions_retries_invalid_output(self, service):
        """不正な提案を再生成し、妥当な案を採用することを確認"""
        service.use_ai_filenames = False
        segments = [
            {'start_time': 0, 'end_time': 121, 'text': '導入です。'},
            {'start_time': 123, 'end_time': 298, 'text': '最初の説明です。'},
            {'start_time': 301, 'end_time': 487, 'text': '次に具体例を見ます。'},
            {'start_time': 490, 'end_time': 612, 'text': 'ここでポイントを整理します。'},
            {'start_time': 615, 'end_time': 899, 'text': '最後にまとめます。'}
        ]

        invalid_response = Mock()
        invalid_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "区切り1",
                "end_time": "00:05:00",
                "description": "雑な提案"
            },
            {
                "id": "002",
                "title": "区切り2",
                "end_time": "00:10:00",
                "description": "雑な提案"
            },
            {
                "id": "003",
                "title": "区切り3",
                "end_time": "00:14:59",
                "description": "雑な提案"
            }
        ]))]
        valid_response = Mock()
        valid_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "導入と前半",
                "end_time": "00:04:58",
                "description": "前半のまとまり"
            },
            {
                "id": "002",
                "title": "後半",
                "end_time": "00:10:12",
                "description": "次のまとまり"
            },
            {
                "id": "003",
                "title": "まとめ",
                "end_time": "00:14:59",
                "description": "締め"
            }
        ]))]
        service.client.messages.create = Mock(side_effect=[invalid_response, valid_response])

        suggestions = service.generate_split_suggestions(segments, "テスト動画")

        assert [item['end_time'] for item in suggestions] == ["00:04:58", "00:10:12", "00:14:59"]
        assert service.client.messages.create.call_count == 2

    def test_generate_split_suggestions_snaps_times_to_nearest_boundaries(self, service):
        """候補に近い時刻は字幕境界へ補正して採用する"""
        service.use_ai_filenames = False
        segments = [
            {'start_time': 0, 'end_time': 121, 'text': '導入です。'},
            {'start_time': 123, 'end_time': 298, 'text': '最初の説明です。'},
            {'start_time': 301, 'end_time': 487, 'text': '次に具体例を見ます。'},
            {'start_time': 490, 'end_time': 612, 'text': 'ここでポイントを整理します。'},
            {'start_time': 615, 'end_time': 899, 'text': '最後にまとめます。'}
        ]

        response = Mock()
        response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "導入と前半整理",
                "end_time": "00:05:11",
                "description": "導入から前半の説明までをまとめる"
            },
            {
                "id": "002",
                "title": "具体例と要点整理",
                "end_time": "00:10:09",
                "description": "具体例から要点整理までを扱う"
            },
            {
                "id": "003",
                "title": "最後のまとめ",
                "end_time": "00:14:59",
                "description": "最後のまとめ"
            }
        ]))]
        service.client.messages.create = Mock(return_value=response)

        suggestions = service.generate_split_suggestions(segments, "テスト動画")

        assert [item["end_time"] for item in suggestions] == ["00:04:58", "00:10:12", "00:14:59"]
        assert service.client.messages.create.call_count == 1

    def test_build_suggestions_from_end_times_appends_video_end(self, service):
        """明示された終了時刻から直接提案を組み立てる"""
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': '導入です。'},
            {'start_time': 60, 'end_time': 120, 'text': '本編です。'},
            {'start_time': 120, 'end_time': 180, 'text': 'まとめです。'},
        ]

        suggestions = service.build_suggestions_from_end_times(segments, [90])

        assert [item["end_time"] for item in suggestions] == ["00:01:30", "00:03:00"]
        assert suggestions[0]["comment"].startswith("ユーザー指定区切り:")
        assert suggestions[0]["confidence"] == "high"

    def test_build_suggestions_from_end_times_accepts_final_time_after_transcript_end(self, service):
        """字幕末尾より少し後のユーザー指定終端もCSV終端として採用する"""
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': '導入です。'},
            {'start_time': 60, 'end_time': 120, 'text': '本編です。'},
        ]

        suggestions = service.build_suggestions_from_end_times(segments, [60, 123])

        assert [item["end_time"] for item in suggestions] == ["00:01:00", "00:02:03"]

    def test_generate_fixed_time_suggestions_keeps_ranges_when_ai_returns_wrong_count(self, service):
        """固定時刻ルートではAIが件数を間違えても指定範囲を潰さない"""
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': '導入です。'},
            {'start_time': 60, 'end_time': 120, 'text': '本編です。'},
            {'start_time': 120, 'end_time': 180, 'text': 'まとめです。'},
        ]
        response = Mock()
        response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "全体まとめ",
                "end_time": "00:03:00",
                "description": "全部まとめる"
            }
        ]))]
        service.client.messages.create = Mock(return_value=response)

        suggestions = service.generate_fixed_time_suggestions(
            segments,
            [60, 120, 180],
            "テスト動画",
            instruction="1本目は00:01:00まで。2本目は00:02:00まで。3本目は00:03:00まで。",
        )

        assert [item["end_time"] for item in suggestions] == ["00:01:00", "00:02:00", "00:03:00"]
        assert len(suggestions) == 3
        assert service.last_generation_used_fallback is False
        assert service.last_prompt_text

    def test_generate_split_suggestions_reports_progress(self, service):
        """分割提案生成の進捗が通知されることを確認"""
        service.use_ai_filenames = False
        callback = Mock()
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': 'イントロダクション'},
            {'start_time': 60, 'end_time': 180, 'text': 'メインコンテンツ'},
            {'start_time': 180, 'end_time': 240, 'text': 'まとめ'}
        ]

        mock_response = Mock()
        mock_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "イントロ",
                "end_time": "00:01:00",
                "description": "導入部分"
            },
            {
                "id": "002",
                "title": "メイン",
                "end_time": "00:03:00",
                "description": "主要内容"
            },
            {
                "id": "003",
                "title": "エンディング",
                "end_time": "00:04:00",
                "description": "締めくくり"
            }
        ]))]
        service.client.messages.create = Mock(return_value=mock_response)

        suggestions = service.generate_split_suggestions(
            segments,
            "テスト動画",
            progress_callback=callback,
        )

        assert len(suggestions) == 3
        callback.assert_any_call("字幕を解析しています... (3セグメント)")
        callback.assert_any_call("Anthropicに分割案の生成を依頼しています...")
        callback.assert_any_call("AI分割案を作成しました: 3件")

    def test_generate_split_suggestions_from_csv_uses_simple_prompt(self, service):
        """CSV再提案はCSV・要求・JSONスキーマ中心のプロンプトを使う"""
        csv_text = (
            "ID,ファイル名,タイトル,終了時刻,コメント\n"
            "001,part1,導入,00:02:00,導入説明\n"
            "002,part2,本編,00:05:00,本編説明"
        )
        service._call_model = Mock(
            return_value=json.dumps(
                [
                    {
                        "id": "001",
                        "title": "導入を短く整理",
                        "filename_slug": "short_intro",
                        "end_time": "00:01:30",
                        "description": "導入部分を短めにまとめます。",
                        "confidence": "high",
                    },
                    {
                        "id": "002",
                        "title": "本編の説明",
                        "filename_slug": "main_explanation",
                        "end_time": "00:05:00",
                        "description": "残りの本編を扱います。",
                        "confidence": "medium",
                    },
                ],
                ensure_ascii=False,
            )
        )

        suggestions = service.generate_split_suggestions_from_csv(csv_text, "導入を短くして")

        assert len(suggestions) == 2
        assert suggestions[0]["end_time"] == "00:01:30"
        assert suggestions[1]["end_time"] == "00:05:00"
        prompt = service._call_model.call_args.args[0]
        assert "# 現在のCSV" in prompt
        assert csv_text in prompt
        assert "# ユーザーの要求\n導入を短くして" in prompt
        assert "# JSON出力スキーマ" in prompt
        assert "候補境界一覧" not in prompt
        assert "字幕本文" not in prompt

    def test_duration_bounds_support_strict_less_than(self, service):
        """「10分以上、20分未満」を厳密な秒数制約として解釈する"""
        assert service._extract_requested_duration_bounds(
            "それぞれ10分以上、20分未満"
        ) == (600, 1199)

    @pytest.mark.parametrize(
        ("instruction", "expected"),
        [
            ("３本にするんだってば。", (3, 3)),
            ("2本か3本に分割しよう。", (2, 3)),
        ],
    )
    def test_segment_count_supports_fullwidth_and_or_range(
        self, service, instruction, expected
    ):
        assert service._extract_requested_segment_count_bounds(instruction) == expected

    @pytest.mark.parametrize(
        "text",
        [
            # CSV 表の終了時刻 "00:45:51" とコメント冒頭 "本日の…" が隣接しても本数と誤認しない
            "まとめと質疑応答 00:45:51                本日の要点の総括と、今後の学習ポイント",
            "本日は2025年10月17日です。",
            "この 2 本 目 あたりから",
        ],
    )
    def test_segment_count_ignores_timestamps_and_honjitsu(self, service, text):
        assert service._extract_requested_segment_count_bounds(text) is None

    def test_generate_split_suggestions_reads_count_from_user_request(self, service):
        """CSV 表を含む additional_instruction より user_request の本数指定を優先する"""
        additional_instruction = (
            "現在の分割案（CSV）:\n"
            " ID タイトル 終了時刻 コメント\n"
            "  9 まとめ 00:45:51 本日の要点の総括\n\n"
            "ユーザーからの最新の要望:\n2本で。\n"
        )
        segments = []
        start = 0
        while start < 2751:
            end = min(start + 60, 2751)
            segments.append(
                {"start_time": start, "end_time": end, "text": f"話題{start}を説明します。"}
            )
            start = end

        response = json.dumps([
            {"title": "前半の講義", "end_time": "00:20:00", "description": "前半の説明です。", "confidence": "high"},
            {"title": "後半の質疑", "end_time": "00:45:51", "description": "後半の説明です。", "confidence": "high"},
        ])
        with patch.object(service, "_call_model", return_value=response):
            suggestions = service.generate_split_suggestions(
                segments,
                "テスト動画",
                conversation_context="user: 2本で。",
                additional_instruction=additional_instruction,
                user_request="2本で。",
            )

        assert service.last_generation_used_fallback is False
        assert len(suggestions) == 2
        assert "ユーザー指定は 2 本" in service.last_prompt_text

    def test_csv_validation_rejects_twenty_minutes_when_under_twenty_requested(self, service):
        """20分未満の指定に対して20分ちょうどを通さない"""
        reasons = service._validate_csv_regeneration_suggestions(
            [
                {"title": "前半", "end_time": "00:20:00"},
                {"title": "後半", "end_time": "00:40:00"},
            ],
            total_duration=2400,
            expected_count_bounds=(2, 2),
            expected_duration_bounds=(600, 1199),
        )

        assert any("最長長さを超える" in reason for reason in reasons)

    def test_constraints_are_checked_together(self, service):
        """本数と各尺を同時に満たせない要求はAIへ送る前に拒否する"""
        with pytest.raises(ValueError, match="同時に満たせません"):
            service._ensure_constraints_are_feasible(
                total_duration=3600,
                count_bounds=(4, 4),
                duration_bounds=(1200, 1800),
            )

    def test_validate_suggestions_rejects_too_coarse_plan(self, service):
        """粗すぎる大括り案は検証で落とす"""
        segments = []
        current_start = 0
        for idx in range(12):
            current_end = current_start + 300
            segments.append(
                {
                    "start_time": current_start,
                    "end_time": current_end,
                    "text": f"話題{idx}を説明します。",
                }
            )
            current_start = current_end

        candidates = service._build_boundary_candidates(segments)
        suggestions = [
            {
                "id": "001",
                "title": "講座前半の話題",
                "end_time": "00:20:00",
                "comment": "複数の話題をまとめた案",
                "confidence": "high",
            },
            {
                "id": "002",
                "title": "技術的議論と相談",
                "end_time": "00:40:00",
                "comment": "さらに複数の話題をまとめた案",
                "confidence": "high",
            },
            {
                "id": "003",
                "title": "まとめ",
                "end_time": "01:00:00",
                "comment": "締め",
                "confidence": "high",
            },
        ]

        reasons = service._validate_suggestions(
            suggestions,
            segments,
            candidates,
            expected_count_bounds=(7, 20),
        )

        assert any("セグメント数が少なすぎます" in reason for reason in reasons)

    def test_validate_suggestions_rejects_duration_bound_violations(self, service):
        """ユーザー指定の最短・最長長さを外れる案は落とす"""
        segments = [
            {"start_time": 0, "end_time": 600, "text": "導入"},
            {"start_time": 600, "end_time": 1200, "text": "本編前半"},
            {"start_time": 1200, "end_time": 1800, "text": "本編後半"},
            {"start_time": 1800, "end_time": 2400, "text": "まとめ"},
        ]
        candidates = service._build_boundary_candidates(segments)
        suggestions = [
            {
                "id": "001",
                "title": "前半まとめ",
                "end_time": "00:32:00",
                "comment": "長すぎる",
                "confidence": "high",
            },
            {
                "id": "002",
                "title": "後半まとめ",
                "end_time": "00:40:00",
                "comment": "短すぎる",
                "confidence": "high",
            },
        ]

        reasons = service._validate_suggestions(
            suggestions,
            segments,
            candidates,
            expected_count_bounds=(1, 3),
            expected_duration_bounds=(9 * 60, 25 * 60),
        )

        assert any("最長長さを超える" in reason for reason in reasons)
        assert any("最短長さを下回る" in reason for reason in reasons)
    
    def test_create_csv_from_suggestions(self, service, tmp_path):
        """CSV作成のテスト"""
        # 提案データ
        suggestions = [
            {
                'id': '001',
                'filename': '001_intro.mp4',
                'title': 'Introduction',
                'end_time': '00:01:00',
                'confidence': 'high',
                'comment': 'Opening section'
            },
            {
                'id': '002',
                'filename': '002_main.mp4',
                'title': 'Main Content',
                'end_time': '00:05:00',
                'confidence': 'medium',
                'comment': 'Core material'
            }
        ]
        
        # CSV作成
        csv_path = tmp_path / "output.csv"
        result = service.create_csv_from_suggestions(suggestions, str(csv_path))
        
        # 結果を検証
        assert result == str(csv_path)
        assert csv_path.exists()
        
        # CSVの内容を確認
        df = pd.read_csv(csv_path, dtype={'ID': str})  # IDを文字列として読み込み
        assert len(df) == 2
        assert list(df.columns) == ['ID', 'ファイル名', 'タイトル', '終了時刻', 'コメント', 'confidence']
        assert df.iloc[0]['ID'] == '001'
        assert df.iloc[0]['ファイル名'] == '001_intro.mp4'
        assert df.iloc[0]['タイトル'] == 'Introduction'
        assert df.iloc[0]['コメント'] == 'Opening section'
        assert df.iloc[0]['confidence'] == 'high'
    
    def test_suggest_splits_from_srt(self, service, tmp_path):
        """SRTファイルからの分割提案テスト"""
        # テスト用SRTファイル
        srt_content = """1
00:00:00,000 --> 00:00:10,000
Test content
"""
        srt_file = tmp_path / "test.srt"
        srt_file.write_text(srt_content, encoding='utf-8')
        
        # テスト用動画パス
        video_file = tmp_path / "test.mp4"
        video_file.touch()
        
        # Claudeのレスポンスをモック
        mock_response = Mock()
        mock_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "Test Section",
                "end_time": "00:00:10",
                "description": "Test"
            }
        ]))]
        service.client.messages.create = Mock(return_value=mock_response)
        
        # 実行
        csv_path = service.suggest_splits_from_srt(str(srt_file), str(video_file))
        
        # 結果を検証
        assert Path(csv_path).exists()
        assert Path(csv_path).suffix == '.csv'
    
    def test_suggest_splits_from_srt_empty(self, service, tmp_path):
        """空のSRTファイルでのエラーテスト"""
        # 空のSRTファイル
        srt_file = tmp_path / "empty.srt"
        srt_file.write_text("", encoding='utf-8')
        
        video_file = tmp_path / "test.mp4"
        video_file.touch()
        
        # エラーが発生することを確認
        with pytest.raises(ValueError, match="セグメントを抽出できませんでした"):
            service.suggest_splits_from_srt(str(srt_file), str(video_file))
    
    def test_suggest_splits_from_segments(self, service, tmp_path):
        """セグメントからの分割提案テスト"""
        # テストセグメント
        segments = [
            {'start_time': 0, 'end_time': 60, 'text': 'Test content'}
        ]
        
        # テスト用動画パス
        video_file = tmp_path / "test.mp4"
        video_file.touch()
        
        # Claudeのレスポンスをモック
        mock_response = Mock()
        mock_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "Test",
                "end_time": "00:01:00",
                "description": "Test section"
            }
        ]))]
        service.client.messages.create = Mock(return_value=mock_response)
        
        # 実行
        csv_path = service.suggest_splits_from_segments(segments, str(video_file))
        
        # 結果を検証
        assert Path(csv_path).exists()
        assert Path(csv_path).name == "test.csv"
    
    def test_suggest_splits_from_segments_empty(self, service, tmp_path):
        """空のセグメントでは全編1セグメントのCSVを作成する"""
        video_file = tmp_path / "test.mp4"
        video_file.touch()

        with patch.object(service, "_get_media_duration_seconds", return_value=12):
            csv_path = service.suggest_splits_from_segments([], str(video_file))

        assert Path(csv_path).exists()
        assert service.last_generation_used_fallback is True
        assert service.last_generation_message == "音声が検出されなかったため、全編1セグメントのCSVを保存しました。"

        rows = pd.read_csv(csv_path).fillna("")
        assert len(rows) == 1
        assert rows.iloc[0]["終了時刻"] == "00:00:12"
        assert rows.iloc[0]["ファイル名"] == "001_full"
        assert rows.iloc[0]["タイトル"] == "全編"
    
    def test_filename_sanitization(self, service):
        """ファイル名のサニタイズテスト"""
        segments = [{'start_time': 0, 'end_time': 60, 'text': 'Test'}]
        
        # AIファイル名生成を無効化してタイトルベースのファイル名生成をテスト
        service.use_ai_filenames = False
        
        # 特殊文字を含むタイトルのレスポンスをモック
        mock_response = Mock()
        mock_response.content = [Mock(text=json.dumps([
            {
                "id": "001",
                "title": "Test: <Special> /Characters\\",
                "end_time": "00:01:00",
                "description": "Test"
            }
        ]))]
        service.client.messages.create = Mock(return_value=mock_response)
        
        # 実行
        suggestions = service.generate_split_suggestions(segments)
        
        # ファイル名が適切にサニタイズされていることを確認
        # 新しい実装では、特殊文字がアンダースコアに変換され、小文字になる
        assert suggestions[0]['filename'] == "001_test_special_characters"

    def test_title_based_filename_collapses_model_variants(self, service):
        """表現ゆれがあっても同じタイトル群は同じ slug に寄ることを確認"""
        filename_a = service._generate_title_based_filename(
            {"title": "前回復習と今回の導入"},
            1,
        )
        filename_b = service._generate_title_based_filename(
            {"title": "前回の復習と今回のテーマ紹介"},
            1,
        )
        filename_c = service._generate_title_based_filename(
            {"title": "環境設定とトラブルシューティング"},
            2,
        )
        filename_d = service._generate_title_based_filename(
            {"title": "環境設定とトラブル対応"},
            2,
        )

        assert filename_a == "001_review_intro"
        assert filename_b == "001_review_intro"
        assert filename_c == "002_setup_troubleshooting"
        assert filename_d == "002_setup_troubleshooting"

    def test_generate_title_based_filename_prefers_ai_filename_slug(self, service):
        """AI が具体的な filename_slug を返した場合はそれを優先する"""
        filename = service._generate_title_based_filename(
            {
                "title": "AWSアカウント作成実習",
                "filename_slug": "aws_account_setup",
            },
            2,
        )

        assert filename == "002_aws_account_setup"

    def test_generate_title_based_filename_ignores_generic_ai_filename_slug(self, service):
        """AI slug が汎用的すぎる場合はタイトルベースへ戻す"""
        filename = service._generate_title_based_filename(
            {
                "title": "環境設定とトラブル対応",
                "filename_slug": "segment_005",
            },
            2,
        )

        assert filename == "002_setup_troubleshooting"

    def test_apply_filenames_ignores_ai_filename_generation(self, service):
        """本番経路では AI filename 生成に依存しないことを確認"""
        service.use_ai_filenames = True
        suggestions = [
            {"title": "前回復習と今回の導入", "end_time": "00:07:36"},
            {"title": "環境設定とトラブル対応", "end_time": "00:32:16"},
        ]

        with patch.object(service, "generate_ai_filenames_parallel", side_effect=AssertionError("should not be called")):
            service._apply_filenames(suggestions, [])

        assert suggestions[0]["filename"] == "001_review_intro"
        assert suggestions[1]["filename"] == "002_setup_troubleshooting"

    def test_normalize_suggestions_preserves_long_title(self, service):
        """長いタイトルを語句の途中で切らずに保持する"""
        normalized = service._normalize_suggestions(
            [
                {
                    "title": "これはかなり長いタイトルで一覧表示には少し長すぎる例です",
                    "end_time": "00:01:00",
                    "description": "説明文",
                    "confidence": "high",
                }
            ],
            total_duration=60,
        )

        assert normalized[0]["title"] == "これはかなり長いタイトルで一覧表示には少し長すぎる例です"

    def test_normalize_suggestions_preserves_ai_filename_slug(self, service):
        """AI の filename_slug はサニタイズして保持する"""
        normalized = service._normalize_suggestions(
            [
                {
                    "title": "AWSアカウント作成実習",
                    "filename_slug": "  AWS-Account Setup!! ",
                    "end_time": "00:01:00",
                    "description": "説明文",
                    "confidence": "high",
                }
            ],
            total_duration=60,
        )

        assert normalized[0]["filename_slug"] == "aws_account_setup"
    
    def test_ai_filename_generation(self, service):
        """AIファイル名生成機能のテスト"""
        content = "This is a test content about Python programming"
        
        # AIレスポンスをモック
        mock_response = Mock()
        mock_response.content = [Mock(text="python_programming")]
        service.client.messages.create = Mock(return_value=mock_response)
        
        # 実行
        filename = service.generate_ai_filename(content, 0)
        
        # ファイル名が適切に生成されることを確認
        assert filename == "python_programming"
        
        # API呼び出しが正しく行われたことを確認
        service.client.messages.create.assert_called_once()
        
    def test_ai_filename_generation_with_error(self, service):
        """AIファイル名生成エラー時のフォールバック"""
        content = "Test content"
        
        # APIエラーをシミュレート
        service.client.messages.create = Mock(side_effect=Exception("API Error"))
        
        # 実行
        filename = service.generate_ai_filename(content, 5)
        
        # フォールバックファイル名が返されることを確認
        assert filename == "segment_05"
    
    def test_get_plain_text_in_range(self, service):
        """時間範囲内のプレーンテキスト取得のテスト"""
        segments = [
            {'start_time': 0, 'end_time': 10, 'text': 'First segment'},
            {'start_time': 10, 'end_time': 20, 'text': 'Second segment'},
            {'start_time': 20, 'end_time': 30, 'text': 'Third segment'},
            {'start_time': 30, 'end_time': 40, 'text': 'Fourth segment'}
        ]
        
        # 10秒から30秒の範囲のテキストを取得
        text = service.get_plain_text_in_range(segments, 10, 30)
        
        # 期待される結果を確認
        assert text == "Second segment Third segment"
        
        # 範囲外のテストも実施
        text_empty = service.get_plain_text_in_range(segments, 50, 60)
        assert text_empty == ""


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
