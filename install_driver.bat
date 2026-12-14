@echo off
setlocal
title AC_tilt - Install ViGEmBus Driver
cd /d "%~dp0"

set "MSI=.venv\Lib\site-packages\vgamepad\win\vigem\install\x64\ViGEmBusSetup_x64.msi"

if not exist "%MSI%" (
    echo [ERROR] Bundled ViGEmBus installer not found at:
    echo %MSI%
    echo Download ViGEmBus manually from: https://github.com/nefarius/ViGEmBus/releases
    pause
    exit /b 1
)

echo Launching ViGEmBus driver installer...
msiexec /i "%MSI%"
pause
