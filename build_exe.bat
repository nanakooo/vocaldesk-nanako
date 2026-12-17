@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run repair.bat first.
  pause
  exit /b 1
)
if /i "%~1"=="lite" goto lite
echo [1/5] Installing PyInstaller...
".venv\Scripts\python.exe" -E -s -m pip install --disable-pip-version-check pyinstaller
if errorlevel 1 goto failed
echo [2/5] Building VocalDesk.exe...
".venv\Scripts\python.exe" -E -s -m PyInstaller --noconfirm --clean VocalDesk.spec
if errorlevel 1 goto failed
echo [3/5] Preparing FFmpeg and model files...
if not exist "dist\VocalDesk\bin" mkdir "dist\VocalDesk\bin"
if not exist "dist\VocalDesk\models" mkdir "dist\VocalDesk\models"
".venv\Scripts\python.exe" -E -s -c "from static_ffmpeg import run; run.get_or_fetch_platform_executables_else_raise()"
if errorlevel 1 goto failed
copy /y ".venv\Lib\site-packages\static_ffmpeg\bin\win32\ffmpeg.exe" "dist\VocalDesk\bin\" >nul
copy /y ".venv\Lib\site-packages\static_ffmpeg\bin\win32\ffprobe.exe" "dist\VocalDesk\bin\" >nul
if exist "models\UVR-MDX-NET-Voc_FT.onnx" copy /y "models\UVR-MDX-NET-Voc_FT.onnx" "dist\VocalDesk\models\" >nul
if not exist "dist\VocalDesk\models\UVR-MDX-NET-Voc_FT.onnx" (
  if exist "%USERPROFILE%\.vocaldesk\models\UVR-MDX-NET-Voc_FT.onnx" copy /y "%USERPROFILE%\.vocaldesk\models\UVR-MDX-NET-Voc_FT.onnx" "dist\VocalDesk\models\" >nul
)
if not exist "dist\VocalDesk\models\UVR-MDX-NET-Voc_FT.onnx" (
  echo Model not found. Run repair.bat once while online, then build again.
  goto failed
)
echo [4/5] Running self-test with the built executable...
"dist\VocalDesk\VocalDesk.exe" --self-test
if errorlevel 1 goto failed
echo [5/5] Build complete.
echo Distribute the whole dist\VocalDesk folder. Users can double-click VocalDesk.exe.
pause
exit /b 0
:lite
echo [1/4] Installing PyInstaller...
".venv\Scripts\python.exe" -E -s -m pip install --disable-pip-version-check pyinstaller
if errorlevel 1 goto failed
echo [2/4] Building VocalDesk.exe...
".venv\Scripts\python.exe" -E -s -m PyInstaller --noconfirm --clean --distpath "dist-lite" --workpath "build-lite" VocalDesk.spec
if errorlevel 1 goto failed
echo [3/4] Creating lite package without FFmpeg and model...
if exist "dist\VocalDesk-lite" rmdir /s /q "dist\VocalDesk-lite"
if not exist "dist" mkdir "dist"
move "dist-lite\VocalDesk" "dist\VocalDesk-lite" >nul
if errorlevel 1 goto failed
if exist "dist-lite" rmdir /s /q "dist-lite"
echo [4/4] Running self-test with the lite executable...
"dist\VocalDesk-lite\VocalDesk.exe" --self-test
if errorlevel 1 goto failed
echo Build complete.
echo Distribute the whole dist\VocalDesk-lite folder. FFmpeg and the model are downloaded on first run.
pause
exit /b 0
:failed
echo Build failed. See messages above.
pause
exit /b 1
