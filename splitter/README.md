# Splitter

MP4/MP3 を時間指定で分割する GUI アプリケーションです。AWS Transcribe による自動文字起こしと Claude AI による分割提案機能を備えています。

## 実行方法

```bash
python -m splitter.gui
```

## ワークフロー

```
入力 (MP4/MP3)
    ↓
① MP3 変換 (MP4の場合)
    ↓
② AWS Transcribe → SRT 生成
    ↓
③ Claude AI → 分割提案 CSV 生成
    ↓
ユーザーが編集・検証
    ↓
分割実行 (FFmpeg) + サムネイル生成 (OpenCV)
    ↓
出力ファイル (results/)
```

## 基本的な使い方

1. `data` フォルダに分割したい MP4/MP3 ファイルを配置
2. GUI でファイルを選択
3. 分割ポイント（ファイル名・終了時間）をテーブルに入力
4. **CSV保存** → **実行** で分割

**注意**: 分割後のファイル名に拡張子を含めないこと。

## GUI ボタン

### 左パネル（メディア処理）

| ボタン | 機能 |
|--------|------|
| **① MP3生成** | MP4 から音声を抽出して MP3 に変換 |
| **② SRT生成** | AWS Transcribe で文字起こし → SRT ファイル生成 |
| **③ AI提案** | SRT を元に Claude AI が分割ポイントを提案 |
| **🚀 一括実行** | 上記 ①→②→③ を一括で実行 |

### テーブル操作

| ボタン | 機能 |
|--------|------|
| **行追加** | 新しい分割エントリを追加 |
| **行削除** | 選択中のエントリを削除 |
| **CSV保存** | テーブルを CSV ファイルに保存 |
| **検証** | データの整合性チェック |
| **実行** | 分割を実行 |

### 右パネル（AI 機能）

| パネル | 機能 |
|--------|------|
| **📝 スクリプトビューアー** | 文字起こし全文を `[HH:MM:SS]` 形式で表示 |
| **🤖 AIアシスタント** | チャット形式で AI に分割の相談・再提案を依頼 |

AIアシスタントでは以下のキーが使えます:
- **Ctrl+Enter**: 質問を送信
- **Shift+Enter**: フィードバック付きで再提案を要求

## CSV フォーマット

分割定義は 5 必須カラム + 1 任意カラムの CSV で管理されます:

| カラム | 説明 | 例 |
|--------|------|-----|
| ID | 連番 | `001` |
| ファイル名 | 拡張子なし。英数字・`_`・`-` のみ | `intro_section` |
| タイトル | チャプタータイトル | `はじめに` |
| 終了時刻 | `HH:MM:SS` 形式 | `00:05:30` |
| コメント | 任意のメモ | |
| confidence | AI 提案の確度。任意 | `high` |

```csv
001,intro_section,はじめに,00:05:30,導入部分,high
002,main_content,本編,00:25:15,メインの解説,medium
```

## 主な機能

### メディア分割
- FFmpeg の stream copy による高速分割（再エンコードなし）
- ThreadPoolExecutor による並列処理（ワーカー数は設定可能）
- MP3 分割時は ID3 タグ（artist, album, track number 等）を自動設定

### サムネイル生成
- MP4 分割時に OpenCV で一定間隔のフレームを PNG として保存
- 出力先: `results/{ファイル名}/candidates/`
- 間隔は `DEFAULT_THUMBNAIL_INTERVAL` で設定（デフォルト 5 秒、0 でスキップ）

### AWS Transcribe 連携
- MP4 → MP3 変換 → S3 アップロード → 自動文字起こし
- SRT ファイル自動生成（話者ラベル対応、最大 10 話者）
- ジョブは完了後に自動クリーンアップ
- 最大待機時間: `TRANSCRIBE_MAX_WAIT_TIME`（デフォルト 3600 秒）

### Claude AI 分割提案
- SRT の内容を解析し、話題の切れ目で最適な分割ポイントを提案
- チャット形式でフィードバック可能（「もっと細かく分割して」「5本に分けて」など）
- ファイル名も内容に基づいて自動生成
- AI 生成失敗時は連番でフォールバック

## 設定

### 環境変数 (`.env`)

```ini
# AWS（Transcribe / S3）
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION_NAME=ap-northeast-1
AWS_TRANSCRIBE_OUTPUT_BUCKET=your-bucket

# AI provider 既定値
AI_PROVIDER=anthropic

# Anthropic / Claude
CLAUDE_API_KEY=...
CLAUDE_MODEL=claude-sonnet-5

# Gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash

# OpenAI
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-5-mini

# 処理設定
DEFAULT_WORKERS=16
DEFAULT_THUMBNAIL_INTERVAL=5
AI_SUGGESTION_ENABLED=true
TRANSCRIBE_MAX_WAIT_TIME=3600
```

### config.json

```json
{
  "Splitter": {
    "default_thumbnail_interval": 5,
    "workers": 8
  }
}
```

## WSL 対応

WSL 環境では自動的に Windows 側の `ffmpeg.exe` を検出し、パスを変換して使用します（`/mnt/d/...` → `D:\...`）。

## ファイル構成

```
splitter/
├── gui.py                  # エントリポイント
├── ui/main.py              # Tkinter GUI
├── core/
│   ├── media/
│   │   ├── processor.py    # FFmpeg + サムネイル生成
│   │   ├── file_processor.py
│   │   ├── commands.py     # FFmpeg コマンド構築
│   │   └── thumbnail.py    # OpenCV サムネイルユーティリティ
│   ├── ai/
│   │   ├── transcribe.py   # AWS Transcribe 連携
│   │   ├── splitter.py     # AI 分割提案
│   │   ├── provider.py     # provider 切替と Gemini/OpenAI 呼び出し
│   │   └── processor.py    # AI 処理オーケストレーション
│   └── data/
│       ├── models.py       # SplitInfo, SplitDataset
│       ├── csv_handler.py  # CSV 読み書き
│       └── validators.py   # データバリデーション
```
