$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ExtensionDir = Join-Path $ProjectDir "extension"
$RequirementsFile = Join-Path $ProjectDir "requirements.txt"
$VenvDir = Join-Path $ProjectDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$userPath;$machinePath"
}

function Find-WorkingSystemPython {
    Refresh-SessionPath

    # 1. Tenta comandos padrão ignorando o alias vazio da Microsoft Store
    foreach ($candidate in @("python", "py")) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
            try {
                $ver = & $cmd.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $ver) {
                    return $cmd.Source
                }
            } catch {}
        }
    }

    # 2. Busca em locais padrão de instalação do Python no Windows
    $searchPatterns = @(
        "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe",
        "$env:ProgramFiles\Python3*\python.exe"
    )
    foreach ($pat in $searchPatterns) {
        $found = Get-Item $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) {
            return $found.FullName
        }
    }

    return $null
}

function Test-FfmpegInstalled {
    Refresh-SessionPath
    if (Get-Command "ffmpeg" -ErrorAction SilentlyContinue) {
        return $true
    }
    $wingetDir = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
    if (Test-Path $wingetDir) {
        $ff = Get-ChildItem -Path $wingetDir -Filter "ffmpeg.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($ff) { return $true }
    }
    return $false
}

function Test-VenvHealthy {
    if (-not (Test-Path $VenvPython)) { return $false }
    try {
        & $VenvPython -c "import sys; assert sys.version_info >= (3, 9)" >$null 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   INSTALADOR AUTOMATICO COMPLETO — YT/DL + EXTENSAO" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

# Passo 1: Python
Write-Host "[1/4] Verificando Python..." -ForegroundColor Yellow
$SysPython = Find-WorkingSystemPython
if (-not $SysPython) {
    if (-not (Get-Command "winget" -ErrorAction SilentlyContinue)) {
        Write-Host "ERRO: Python nao encontrado e winget indisponivel. Instale o Python 3 em https://python.org e rode novamente." -ForegroundColor Red
        exit 1
    }
    Write-Host "      Python nao encontrado. Instalando Python 3.12 automaticamente via winget..." -ForegroundColor Cyan
    & winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $SysPython = Find-WorkingSystemPython
    if (-not $SysPython) {
        Write-Host "ERRO: Falha ao localizar o Python recem-instalado. Feche esta janela e execute novamente." -ForegroundColor Red
        exit 1
    }
}
Write-Host "      OK -> $SysPython" -ForegroundColor Green

# Passo 2: FFmpeg
Write-Host "[2/4] Verificando FFmpeg..." -ForegroundColor Yellow
if (-not (Test-FfmpegInstalled)) {
    if (Get-Command "winget" -ErrorAction SilentlyContinue) {
        Write-Host "      FFmpeg nao encontrado. Instalando FFmpeg automaticamente via winget..." -ForegroundColor Cyan
        & winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    } else {
        Write-Host "      AVISO: winget nao encontrado para instalar o FFmpeg automaticamente." -ForegroundColor Yellow
    }
}
if (Test-FfmpegInstalled) {
    Write-Host "      OK -> FFmpeg pronto!" -ForegroundColor Green
} else {
    Write-Host "      AVISO: FFmpeg ainda nao detectado. Caso downloads em 1080p/MP3 falhem, rode: winget install ffmpeg" -ForegroundColor Yellow
}

# Passo 3: Ambiente Virtual (.venv) e bibliotecas Python
Write-Host "[3/4] Configurando ambiente virtual (.venv) e bibliotecas..." -ForegroundColor Yellow
if (-not (Test-VenvHealthy)) {
    if (Test-Path $VenvDir) {
        Write-Host "      Recriando .venv para este computador..." -ForegroundColor DarkGray
        Remove-Item -Path $VenvDir -Recurse -Force
    }
    & $SysPython -m venv $VenvDir
}

& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -r $RequirementsFile --upgrade --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERRO ao instalar dependencias do requirements.txt." -ForegroundColor Red
    exit 1
}
Write-Host "      OK -> Flask, yt-dlp e curl-cffi instalados!" -ForegroundColor Green

# Passo 4: Inicialização silenciosa no Windows + subir servidor
Write-Host "[4/4] Ativando servidor silencioso na inicializacao do Windows..." -ForegroundColor Yellow
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectDir "gerenciar_servico_silencioso.ps1") -Action install

# Copia o caminho da pasta extension para o Ctrl+V e tenta abrir chrome://extensions
try {
    Set-Clipboard -Value $ExtensionDir
    $copiedMsg = "(JA COPIADO para o seu Ctrl+V!)"
} catch {
    $copiedMsg = ""
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host " TUDO PRONTO NO WINDOWS! FALTA SO ATIVAR NO CHROME (1 VEZ)" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host ""
Write-Host "1. No Google Chrome, abra uma aba e digite:  chrome://extensions/" -ForegroundColor White
Write-Host "2. No canto superior direito, ative:         Modo do desenvolvedor" -ForegroundColor White
Write-Host "3. Clique em 'Carregar sem compactacao' e selecione a pasta:" -ForegroundColor White
Write-Host "   $ExtensionDir $copiedMsg" -ForegroundColor Cyan
Write-Host "4. Clique no icone de quebra-cabeca no topo do Chrome e fixe (alfinete) o YT/DL!" -ForegroundColor White
Write-Host ""
