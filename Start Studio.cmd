@echo off
setlocal
pushd "%~dp0" || exit /b 1
where uv >nul 2>nul
if errorlevel 1 (
    echo Install uv first, then open Start Studio again.
    echo https://docs.astral.sh/uv/getting-started/installation/
    pause
    popd
    exit /b 1
)
uv run studio.py
if errorlevel 1 pause
popd
