# Test実行スクリプト
& "$PSScriptRoot\.venv\Scripts\Activate.ps1"
python -m pytest tests/test_uploader/test_core/test_models.py -v