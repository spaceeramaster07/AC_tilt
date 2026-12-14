@echo off
title Install ViGEmBus Virtual Xbox 360 Driver
cd /d "%~dp0"

set "MSI=.venv\Lib\site-packages\vgamepad\win\vigem\install\x64\ViGEmBusSetup_x64.msi"

if not exist "%MSI%" (
    echo [ERROR] Bundled ViGEmBus installer not found at:
    echo %MSI%
    echo You can download ViGEmBus manually from:
    echo https://github.com/nefarius/ViGEmBus/releases
    pause
    exit /b 1
)

echo Launching ViGEmBus driver installer...
echo After installation finishes, restart start.bat so Assetto Corsa sees the virtual Xbox 360 controller.
msiexec /i "%MSI%"
pause
