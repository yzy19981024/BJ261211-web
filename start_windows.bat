@echo off
REM 日常浏览器版启动入口：不检查、不安装、不升级依赖。
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 尚未准备运行环境，请先双击“check_environment.bat”。
  pause
  exit /b 1
)
if not defined QUOTE_LOOKUP_DATA_DIR set "QUOTE_LOOKUP_DATA_DIR=%LOCALAPPDATA%\QuoteLookup"
if not exist "%QUOTE_LOOKUP_DATA_DIR%" mkdir "%QUOTE_LOOKUP_DATA_DIR%"
".venv\Scripts\python.exe" tools\run_local.py
pause
