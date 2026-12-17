@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run repair.bat first.
  pause
  exit /b 1
)
echo Testing CPU engines...
".venv\Scripts\python.exe" -E -s -X utf8 check_env.py --smoke > diagnostic.txt 2>&1
set "result=%errorlevel%"
type diagnostic.txt
echo Log saved to diagnostic.txt
pause
exit /b %result%
