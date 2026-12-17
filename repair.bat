@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "VOCALDESK_ENGINE=auto"
echo [1/4] Checking Python 3.12 / 3.11 x64...
if exist ".venv\Scripts\python.exe" goto dependencies
py -3.12 -V >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m venv .venv
  goto dependencies
)
py -3.11 -V >nul 2>&1
if not errorlevel 1 (
  py -3.11 -m venv .venv
  goto dependencies
)
python -c "import sys; assert sys.version_info[:2] in ((3,11),(3,12))" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .venv
:dependencies
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto missing
"%PY%" -E -s -c "import sys,struct; assert sys.version_info[:2] in ((3,11),(3,12)) and struct.calcsize('P')==8"
if errorlevel 1 goto missing
echo [2/4] Installing project dependencies in the local virtual environment...
"%PY%" -E -s -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
if /I "%~1"=="--lean" goto smoke
echo [3/4] Installing the alternate CPU engine...
"%PY%" -E -s -m pip install --disable-pip-version-check -r requirements-fallback.txt
if errorlevel 1 echo Optional engine unavailable. Testing the primary engine.
:smoke
echo [4/4] Testing FFmpeg and the actual separation model. Please wait...
"%PY%" -E -s -X utf8 check_env.py --fetch-model --smoke > diagnostic.txt 2>&1
if errorlevel 1 goto checkfailed
type diagnostic.txt
echo Ready. Double-click start.bat to launch VocalDesk.
pause
exit /b 0
:missing
echo Install Python 3.12 or 3.11 x64 from python.org and enable Add to PATH.
echo If the old virtual environment is incompatible, extract into a NEW directory.
goto failed
:checkfailed
type diagnostic.txt
echo See diagnostic.txt above. For VC++ errors use https://aka.ms/vc14/vc_redist.x64.exe
:failed
echo Setup failed. See README.md. FFmpeg and FFprobe must be in bin or PATH.
pause
exit /b 1
