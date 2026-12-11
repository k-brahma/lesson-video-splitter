@echo off
setlocal

pushd "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Python virtual environment was not found:
    echo   %CD%\.venv\Scripts\python.exe
    echo.
    echo Please create the virtual environment and install dependencies.
    pause
    popd
    exit /b 1
)

".venv\Scripts\python.exe" -m uploader.gui
set "EXIT_CODE=%ERRORLEVEL%"

popd

if not "%EXIT_CODE%"=="0" (
    echo.
    echo Uploader exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
