@echo off
title Assetto Corsa - Mobile Tilt Wheel Server
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment (.venv) not found!
    echo Please create it first: python -m venv .venv
    pause
    exit /b 1
)

echo Starting Assetto Corsa Mobile Tilt Wheel server...
echo Opening PC Dashboard at https://localhost:8443/pc ...
start "" "https://localhost:8443/pc"
".venv\Scripts\python.exe" server.py
pause
