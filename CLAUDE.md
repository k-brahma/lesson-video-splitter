# プロジェクト開発ガイドライン

## 重要事項

### Import文の配置 ⚠️ 最重要ルール
- **必須**: Import文は必ずmodule level（ファイルの先頭部分）に配置すること
- **禁止**: メソッド内でのimport文は使用禁止（circular import 回避の特殊ケースを除く）
- **理由**: パフォーマンス向上、コードの可読性向上、依存関係の明確化
- **チェック方法**: `grep -r "^\s+import\s" tests/` で確認可能

```python
# ✅ 良い例
import os
from pathlib import Path
from splitter.core.media.processor import process_mp4_files

class TestProcessor:
    def test_method(self):
        # メソッド内での処理
        pass

# ❌ 悪い例
class TestProcessor:
    def test_method(self):
        from splitter.core.media.processor import process_mp4_files  # 避けるべき
        # 処理
```

## テスト関連

### テストの実行
```bash
# 並列実行
pytest tests/test_splitter/ -n 4

# カバレッジ付き
pytest tests/test_splitter/ --cov=splitter
```

## 技術的な注意事項

### OpenCV互換性
- NumPy 1.x系を使用 (`numpy<2`)
- OpenCV 4.8.1.78 で動作確認済み