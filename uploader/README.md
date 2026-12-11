# Uploader

分割済みの動画・サムネイルを CSV で管理し、自社の講座サイト（Django）へ一括アップロードする GUI アプリケーションです。

## 実行方法

```bash
python -m uploader.gui
```

## 基本的な使い方

1. CSV（デフォルト: `uploader/upload_data/upload_info.csv`）でデータを管理
2. GUI 上で行の追加・編集・削除
3. **Check** でファイルの存在確認・重複チェック
4. **Upload** で一括アップロード

## GUI ボタン

### ツールバー

| ボタン | ショートカット | 機能 |
|--------|------------|------|
| **➕ Add** | Ctrl+N | 新しい行を追加（デフォルト値で初期化） |
| **📋 Duplicate** | Ctrl+D | 選択行を複製（タイトルに "(Copy)" 付加） |
| **🗑️ Delete** | - | 選択行を削除（確認ダイアログあり） |
| **💾 Save** | Ctrl+S | CSV ファイルに保存 |
| **📂 Import** | Ctrl+O | 外部 CSV ファイルをインポート |
| **🔍 Check** | F5 | ファイル存在確認・重複チェック・必須項目検証 |
| **📤 Upload** | Ctrl+U | 一括アップロード実行 |

### その他のショートカット

- **Ctrl+Q**: アプリケーション終了

## CSV データモデル

保存先: `uploader/upload_data/upload_info.csv`

| カラム | 型 | 必須 | 説明 |
|--------|------|------|------|
| `updated` | string | - | 最終更新日時（自動設定） |
| `course` | string | Yes | コース ID |
| `title` | string | Yes | 動画タイトル |
| `list_comment` | string | - | 一覧用コメント |
| `free_comment` | string | - | フリーコメント |
| `detail_comment` | string | - | 詳細説明 |
| `admin_memo` | string | - | 管理者メモ |
| `is_free` | bool | - | 無料フラグ |
| `view_order` | integer | Yes | 表示順序 |
| `is_active` | bool | - | 有効フラグ |
| `reviewed` | bool | - | レビュー済みフラグ |
| `movie` | string | - | MP4 ファイルパス |
| `thumbnail` | string | - | サムネイル画像パス（PNG/JPG） |
| `status` | string | - | アップロード状態（成功/失敗） |
| `result_detail` | string | - | アップロード結果の詳細 |

## 主な機能

### CSV データ管理
- テーブルビュー + 詳細編集フォーム
- 検索によるリアルタイムフィルタリング
- 外部 CSV インポート（追加 or 置換を選択可能）
- `results/` ディレクトリから動画・サムネイルを自動検出

### ファイルバリデーション
- **存在確認**: 指定パスにファイルが存在するか検証
- **重複検出**: 同じファイルが複数行で使われていないか検出
- **必須項目チェック**: title, course, view_order が入力されているか検証
- **パス自動修正**: Windows/Unix パスの正規化、代替パスの自動提案

### アップロード処理

アップロードは以下のフローで実行されます:

1. **接続テスト** — アップロード先への疎通確認
2. **バリデーション** — ファイルパス・重複・拡張子チェック
3. **フィルタリング** — `status` が「成功」の行をスキップ
4. **アップロード** — マルチパートフォームでファイル送信（マルチスレッド）
5. **ステータス更新** — 結果を CSV に反映（成功=201、それ以外=失敗）

送信データ:
- 動画ファイル（MP4）、サムネイル画像
- メタデータ: title, course, view_order, list_comment, free_comment, detail_comment, admin_memo, is_free, is_active, reviewed

### コース API 連携
- 接続テスト
- コース情報取得（タイトル、最大 view_order 等）

## 設定

### 環境変数 (`.env`)

```ini
# アップロード先
UPLOAD_URL=https://example.com
SESSION_ID=your-session-id
SESSION_VALUE=your-session-value
UPLOAD_SESSION_URL=https://example.com/lesson/upload_session/  # Settings タブのリンク先

# デフォルト値
DEFAULT_COURSE=1

# 並列アップロード
DEFAULT_WORKERS=3          # 同時アップロード数（1〜32、デフォルト 3）
UPLOAD_TIMEOUT=300         # タイムアウト（秒）
RETRY_COUNT=3              # リトライ回数
```

### Settings タブ

GUI の Settings タブから以下を設定できます:
- ドメイン、セッション情報（マスク表示）
- アップロード画面へのリンク
- デフォルトコース
- view_order の初期値・間隔
- 同時アップロード数

## 注意事項

- **保存忘れ注意**: 編集後は必ず **Save** で CSV を保存すること
- **ファイルパス**: 絶対パスを使用すること
- **セッション情報**: `.env` に保管し、git にコミットしないこと
- **アップロード済みスキップ**: `status` が「成功」の行は再アップロードされない

## ファイル構成

```
uploader/
├── gui.py                     # エントリポイント
├── ui/main.py                 # Tkinter GUI (ImprovedUploaderApp)
├── core/
│   ├── api/course.py          # コース API クライアント
│   ├── data/
│   │   ├── manager.py         # CSV データ管理
│   │   └── models.py          # UploadDataInfo, CourseInfo 等
│   └── validation/
│       └── file_validator.py  # ファイルバリデーション
├── cli/
│   └── uploader.py            # アップロード処理（マルチスレッド）
└── upload_data/
    └── upload_info.csv        # データファイル（デフォルト）
```
