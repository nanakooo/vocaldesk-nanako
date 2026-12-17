@echo off
call "%~dp0repair.bat" --lean
exit /b %errorlevel%
