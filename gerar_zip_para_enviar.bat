@echo off
setlocal
cd /d "%~dp0"
title Gerador de Pacote ZIP para Enviar — YT/DL

set "OUT_ZIP=%~dp0YTDL_Instalador_Completo.zip"

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%~dp0'.TrimEnd('\'); " ^
  "$out = '%OUT_ZIP%'; " ^
  "if (Test-Path $out) { Remove-Item $out -Force }; " ^
  "$exclude = @('.venv', '__pycache__', 'test_downloads', '.git', 'YTDL_Instalador_Completo.zip'); " ^
  "$items = Get-ChildItem -Path $root -Force | Where-Object { $exclude -notcontains $_.Name }; " ^
  "Compress-Archive -Path $items.FullName -DestinationPath $out -CompressionLevel Optimal; " ^
  "Write-Host ''; " ^
  "Write-Host 'Pacote leve criado com sucesso!' -ForegroundColor Green; " ^
  "Write-Host ('Arquivo: ' + $out) -ForegroundColor Cyan; " ^
  "Write-Host ('Tamanho: ' + [math]::Round((Get-Item $out).Length / 1KB, 1) + ' KB') -ForegroundColor Cyan"

echo.
echo Basta enviar o arquivo YTDL_Instalador_Completo.zip para seu amigo!
echo Quando ele extrair, basta dar dois cliques em: instalar_tudo_windows.bat
echo.
pause
endlocal
