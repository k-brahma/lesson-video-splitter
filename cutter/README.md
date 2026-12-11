# Cutter

動画から指定した時間範囲を除去する CLI ツールです。

## 実行方法

```bash
python -m cutter <input> <start> <end> <output> [-v]
```

### 引数

| 引数 | 説明 |
|------|------|
| `input` | 入力動画ファイルのパス |
| `start` | カット開始時刻（`HH:MM:SS` または `HH:MM:SS.mmm`） |
| `end` | カット終了時刻（同上） |
| `output` | 出力ファイル名（入力ファイルと同じディレクトリに保存） |
| `-v`, `--verbose` | 詳細ログを表示 |

## 使用例

```bash
# input.mp4 の 1分30秒〜3分45秒 を除去
python -m cutter input.mp4 00:01:30 00:03:45 output.mp4

# 詳細ログ付き
python -m cutter input.mp4 00:01:30 00:03:45 output.mp4 -v
```

## 動作原理

1. 入力動画からカット範囲の**前**の部分を抽出（開始 → `start`）
2. カット範囲の**後**の部分を抽出（`end` → 終了）
3. 2 つのセグメントを ffmpeg の concat demuxer で結合

stream copy を使用するため再エンコードは発生せず、高速に処理されます。

```
入力動画:  [====|XXXXX|=======]
                ↑start  ↑end
出力動画:  [====|=======]
```

## WSL 対応

WSL 環境では自動的に Windows 側の `ffmpeg.exe` を検出し、パス変換（`/mnt/d/...` → `D:\...`）を行います。

## 必須要件

- ffmpeg がパスに通っていること
