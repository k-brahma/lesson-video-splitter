# Media Splitter & Uploader Toolkit

長いオンライン講座の録画を、短いレッスン動画に分けて講座サイトへ上げるためのツール群です。処理の流れは次のとおりです。

1. 文字起こし（AWS Transcribe → SRT）
2. コードで分割点の候補を作り、採点する
3. LLM（Anthropic / Gemini / OpenAI）が候補の中から分割点を選ぶ
4. コードで検証し、条件に合わなければ理由を添えて LLM に作り直させる
5. ffmpeg で分割し、アップローダーで自社の講座サイト（Django）へ送る

GUI アプリ 2 つと CLI ツール 2 つで構成されています。

## ツール一覧

| ツール | 種別 | 概要 | 詳細 |
|--------|------|------|------|
| **splitter** | GUI | MP4/MP3 を時間指定で分割。AI 分割提案・自動文字起こし対応 | [splitter/README.md](splitter/README.md) |
| **uploader** | GUI | 分割済み動画とサムネイルを CSV 管理し、一括アップロード | [uploader/README.md](uploader/README.md) |
| **cutter** | CLI | 動画から指定時間範囲を除去（再エンコードなし） | [cutter/README.md](cutter/README.md) |
| **mp3_renamer** | CLI | MP3 ファイルの ID3 タイトルタグをファイル名から一括設定 | [mp3_renamer/README.md](mp3_renamer/README.md) |

---

## セットアップ

### 必須要件

- Python 3.12+
- ffmpeg（パスが通っていること。WSL の場合は Windows 側の ffmpeg.exe を自動検出）

### インストール

```bash
pip install -r requirements.txt
cp .env.example .env  # 必要に応じて編集
```

### 環境変数 (`.env`)

| 変数 | 用途 |
|------|------|
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | AWS Transcribe / S3 用 |
| `AWS_REGION_NAME` | AWS リージョン |
| `AWS_TRANSCRIBE_OUTPUT_BUCKET` | Transcribe 出力先 S3 バケット |
| `AI_PROVIDER` | AI provider の既定値 (`anthropic` / `gemini` / `openai`) |
| `CLAUDE_API_KEY`, `CLAUDE_MODEL` | Anthropic / Claude 用 |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gemini 用 |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | OpenAI 用 |
| `DEFAULT_WORKERS` | 並列処理ワーカー数 |
| `DEFAULT_THUMBNAIL_INTERVAL` | サムネイル生成間隔（秒） |
| `AI_SUGGESTION_ENABLED` | AI 分割提案の有効化 |
| `TRANSCRIBE_MAX_WAIT_TIME` | 文字起こし最大待機時間（秒） |
| `UPLOAD_TIMEOUT`, `RETRY_COUNT` | アップロード設定 |
| `UPLOAD_URL`, `SESSION_ID`, `SESSION_VALUE` | アップロード先の講座サイトとセッション情報 |
| `DEFAULT_COURSE` | アップローダーの既定コース ID |
| `UPLOAD_SESSION_URL` | Uploader の Settings タブに出すアップロード画面へのリンク（未設定なら未設定である旨を表示） |

---

## Splitter（GUI）

MP4/MP3 を時間指定で分割する GUI アプリケーションです。

```bash
python -m splitter.gui
```

### 使い方

1. `data` フォルダに分割したい MP4/MP3 ファイルを配置
2. GUI でファイルを選択し、分割ポイント（ファイル名・終了時間）をテーブルに入力
3. `Save CSV` で設定を保存し、`split` で分割実行
4. 分割後のファイルは `results` フォルダに出力

**注意**: 分割後のファイル名に拡張子を含めないこと。

### 主な機能

- **メディア分割**: MP4/MP3 を CSV で定義した区間ごとに分割
- **サムネイル生成**: MP4 分割時に一定間隔でサムネイル画像候補を自動生成
- **AWS Transcribe 連携**: 音声から自動文字起こし → SRT ファイル生成
- **AI 分割提案**: SRT を元に AI がチャプター分割を提案（Anthropic / Gemini / OpenAI 切替、チャットパネル付き）

---

## Uploader（GUI）

分割済みの動画・サムネイルを CSV で管理し、自社の講座サイト（Django）へ一括アップロードする GUI アプリケーションです。

```bash
python -m uploader.gui
```

### 使い方

1. CSV（デフォルト: `uploader/upload_data/upload_info.csv`）でデータを管理
2. GUI 上で行の追加・編集・削除を行い、動画ファイルとサムネイルを紐付け
3. `Check Files` でファイルの存在確認・重複チェック
4. `Upload` で一括アップロード（マルチスレッド対応）

### 主な機能

- **CSV データ管理**: タイトル、コース、コメント、フラグ等のメタデータ管理
- **ファイルバリデーション**: 動画・サムネイルの存在確認、重複検出
- **一括アップロード**: ステータス管理付きのバッチアップロード
- **コース API 連携**: 接続テスト、コース情報取得

---

## Cutter（CLI）

動画から指定した時間範囲を除去します。ffmpeg の concat demuxer + stream copy を使うため再エンコード不要で高速です。

```bash
python -m cutter <input> <start> <end> <output> [-v]
```

### 例

```bash
# input.mp4 の 00:01:30 ～ 00:03:45 を除去し output.mp4 として保存
python -m cutter input.mp4 00:01:30 00:03:45 output.mp4
```

- `output` は入力ファイルと同じディレクトリに保存されます
- WSL 環境では自動的に Windows 側の ffmpeg.exe を使用します

---

## MP3 Renamer（CLI）

ディレクトリ内の MP3 ファイルの ID3 タイトルタグをファイル名（拡張子なし）に一括設定します。

```bash
python -m mp3_renamer <directory> [--dry-run] [-v]
```

### 例

```bash
# プレビュー（変更なし）
python -m mp3_renamer ./music --dry-run

# 実行
python -m mp3_renamer ./music
```

---

## プロジェクト構成

```
project_root/
├── splitter/          # 分割アプリ（GUI）
│   ├── core/
│   │   ├── media/     # ffmpeg/OpenCV によるメディア処理
│   │   ├── ai/        # AWS Transcribe / Claude AI 連携
│   │   └── data/      # CSV・データモデル
│   └── ui/            # Tkinter GUI
├── uploader/          # アップロードアプリ（GUI）
│   ├── core/          # API・バリデーション・データ管理
│   ├── cli/           # CLI アップロード
│   └── ui/            # Tkinter GUI
├── mp3_renamer/       # MP3 タイトルタグ設定 CLI
├── cutter/            # 動画カット CLI
├── common/            # 共通ユーティリティ（設定管理）
├── tests/             # テストスイート
├── data/              # 入力ファイル配置先
├── results/           # 出力先
├── config.json        # アプリケーション設定
└── .env.example       # 環境変数テンプレート
```

詳細なアーキテクチャについては [ARCHITECTURE.md](ARCHITECTURE.md) を参照してください。

---

## テスト

```bash
# 全テスト実行
pytest tests/

# 並列実行（pytest-xdist を別途インストール）
pytest tests/ -n 4

# カバレッジ付き
pytest tests/ --cov=splitter --cov=uploader
```

---

## EXE 化

```bash
pyinstaller --onefile --noconsole splitter/gui.py
pyinstaller --onefile --noconsole uploader/gui.py
```
