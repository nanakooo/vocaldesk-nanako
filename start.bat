@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run repair.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -E -s -X utf8 main.py %*
if errorlevel 1 pause
