@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0gerenciar_servico_silencioso.ps1" -Action install
echo.
pause
endlocal
