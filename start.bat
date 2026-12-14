@echo off
setlocal
title AC_tilt - Mobile Tilt Wheel Server
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment .venv not found!
    echo Run: python -m venv .venv
    pause
    exit /b 1
)

echo Starting AC_tilt server...
echo Opening PC Dashboard at https://localhost:8443/pc once ready...
".venv\Scripts\python.exe" server.py --open-browser
echo.
echo Server stopped.
pause
