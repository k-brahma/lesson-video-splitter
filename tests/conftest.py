import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# プロジェクトのルートディレクトリをPythonパスに追加
root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

load_dotenv(root_dir / ".env")
