@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0backend" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\yida-github-integration\backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -X utf8 -m scripts.replace_demo_wardrobe %*
set "RESULT=%errorlevel%"
popd
pause
exit /b %RESULT%
