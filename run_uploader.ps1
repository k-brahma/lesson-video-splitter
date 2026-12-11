# Uploader GUI実行スクリプト
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Python virtual environment was not found:"
    Write-Host "  $python"
    Write-Host ""
    Write-Host "Please create the virtual environment and install dependencies."
    Read-Host "Press Enter to exit"
    exit 1
}

& $python -m uploader.gui
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Uploader exited with error code $LASTEXITCODE."
    Read-Host "Press Enter to exit"
}

exit $LASTEXITCODE
