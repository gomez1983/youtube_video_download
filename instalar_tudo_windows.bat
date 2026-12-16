@echo off
setlocal
cd /d "%~dp0"
title Instalador Completo — YT/DL + Extensao Chrome
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_completo.ps1"
echo.
pause
endlocal
