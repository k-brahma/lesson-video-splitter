# MP3 Renamer

ディレクトリ内の MP3 ファイルの ID3 タイトルタグをファイル名（拡張子なし）から一括設定する CLI ツールです。

## 実行方法

```bash
python -m mp3_renamer <directory> [--dry-run] [-v]
```

### 引数

| 引数 | 説明 |
|------|------|
| `directory` | MP3 ファイルが格納されたディレクトリ |
| `--dry-run` | 変更せずにプレビューのみ表示 |
| `-v`, `--verbose` | 詳細ログを表示 |

## 使用例

```bash
# プレビュー（変更なし）
python -m mp3_renamer ./music --dry-run

# 実行
python -m mp3_renamer ./music
```

### 出力例

```
Found 3 MP3 file(s) in: ./music
  OK: 01_introduction.mp3 -> title: "01_introduction"
  OK: 02_main_topic.mp3 -> title: "02_main_topic"
  OK: 03_summary.mp3 -> title: "03_summary"

Done: 3 succeeded, 0 failed
```

## 動作

1. 指定ディレクトリ内の `*.mp3` ファイルを検索（ソート順で処理）
2. 各ファイルについて、ファイル名の拡張子を除いた部分を ID3 タイトルタグに設定
3. 失敗したファイルがある場合は終了コード 1 で終了

内部的には `mp3_renamer.mp3_tagger.update_mp3_tags()` を使用しており、ID3v2.3 フォーマットで書き込みます。

## ユースケース

Splitter で分割した MP3 ファイルに対して、ファイル名ベースのタイトルタグを一括で付与する際に使用します。音楽プレイヤーでの表示名をファイル名と揃えたい場合にも便利です。
