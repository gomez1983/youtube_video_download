param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("install", "uninstall", "start", "status")]
    [string]$Action
)

$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"

# Tudo que roda no login fica no disco local: executar o Python direto do Google Drive
# falha quando o Drive ainda está carregando após ligar o PC.
$LocalAppDir = Join-Path $env:LOCALAPPDATA "YTDL"
$RuntimeApp = Join-Path $LocalAppDir "app"
$RuntimeVenv = Join-Path $LocalAppDir "venv"
$RuntimePython = Join-Path $RuntimeVenv "Scripts\python.exe"
$RuntimePythonw = Join-Path $RuntimeVenv "Scripts\pythonw.exe"
$LauncherPs1 = Join-Path $LocalAppDir "start_backend.ps1"
$LauncherLog = Join-Path $LocalAppDir "launcher.log"
$StartupFolder = [Environment]::GetFolderPath("Startup")
$StartupVbs = Join-Path $StartupFolder "YTDL_Backend.vbs"

function Test-BackendRunning {
    try {
        $req = [System.Net.WebRequest]::Create("http://127.0.0.1:5000/health")
        $req.Proxy = $null
        $req.Timeout = 2000
        $resp = $req.GetResponse()
        $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
        $body = $reader.ReadToEnd()
        $resp.Close()
        return ($body -match '"status"\s*:\s*"ok"')
    } catch {
        return $false
    }
}

function Stop-BackendProcesses {
    # Encerra iniciadores em andamento e servidores desta instalação (local ou antiga, na pasta do projeto)
    Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine -like "*-File*YTDL\start_backend.ps1*") {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
    $prefixes = @($RuntimeApp, $RuntimeVenv, (Join-Path $ProjectDir ".venv"))
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if ($cmd -and $cmd.Contains("app.py")) {
            foreach ($p in $prefixes) {
                if ($cmd.IndexOf($p, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
                    break
                }
            }
        }
    }
}

function Test-PythonWorks([string]$Exe, [string]$Code) {
    if (-not (Test-Path $Exe)) { return $false }
    $old = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try {
        & $Exe -c $Code >$null 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $old
    }
}

function Find-BasePython {
    # Mesmo Python que criou o .venv do projeto; senão, o primeiro do PATH (ignorando o alias da Microsoft Store)
    if (Test-PythonWorks $ProjectPython "pass") {
        $base = & $ProjectPython -c "import sys; print(sys._base_executable)"
        if ($base -and (Test-Path $base)) { return $base }
    }
    foreach ($name in @("python", "py")) {
        $cmd = Get-Command $name -All -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -and $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1
        if ($cmd) { return $cmd.Source }
    }
    throw "Python nao encontrado. Execute instalar_tudo_windows.bat primeiro."
}

function Install-Runtime {
    New-Item -ItemType Directory -Path $RuntimeApp -Force | Out-Null

    # Somente os arquivos do servidor: o Flask publica tudo que estiver nesta pasta
    foreach ($f in @("app.py", "index.html")) {
        Copy-Item -LiteralPath (Join-Path $ProjectDir $f) -Destination (Join-Path $RuntimeApp $f) -Force
    }

    if (-not (Test-PythonWorks $RuntimePython "import sys, tkinter")) {
        $base = Find-BasePython
        Write-Host "Criando ambiente local com $base ..."
        & $base -m venv --clear $RuntimeVenv
        if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente em $RuntimeVenv." }
    }

    # Reproduz as versões do .venv do projeto (se completo), senão usa requirements.txt
    $reqFile = Join-Path $ProjectDir "requirements.txt"
    if (Test-PythonWorks $ProjectPython "import flask, yt_dlp, yt_dlp_ejs, curl_cffi") {
        $frozen = & $ProjectPython -m pip freeze
        if ($LASTEXITCODE -eq 0 -and $frozen) {
            $reqFile = Join-Path $LocalAppDir "requirements.lock.txt"
            [System.IO.File]::WriteAllLines($reqFile, [string[]]$frozen)
        }
    }
    Write-Host "Instalando bibliotecas no ambiente local..."
    & $RuntimePython -m pip install --disable-pip-version-check --quiet -r $reqFile
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as bibliotecas em $RuntimeVenv." }

    if (-not (Test-PythonWorks $RuntimePython "import flask, yt_dlp, yt_dlp_ejs, curl_cffi, tkinter")) {
        throw "O ambiente em $RuntimeVenv nao carregou as bibliotecas necessarias."
    }
}

function Write-StartupScripts {
    New-Item -ItemType Directory -Path $LocalAppDir -Force | Out-Null

    $psContent = @'
# Gerado por gerenciar_servico_silencioso.ps1 - nao edite aqui.
$ErrorActionPreference = 'Stop'
$base = $PSScriptRoot
$appPy = Join-Path $base 'app\app.py'
$pythonw = Join-Path $base 'venv\Scripts\pythonw.exe'
$logFile = Join-Path $base 'launcher.log'
$maxAttempts = 20

function Write-Log([string]$Text) {
    try {
        if ((Test-Path $logFile) -and (Get-Item $logFile).Length -gt 256KB) {
            Move-Item $logFile "$logFile.1" -Force
        }
        Add-Content -Path $logFile -Value ('{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $Text) -Encoding UTF8
    } catch {}
}

function Test-Health {
    try {
        $req = [System.Net.WebRequest]::Create('http://127.0.0.1:5000/health')
        $req.Proxy = $null
        $req.Timeout = 2000
        $resp = $req.GetResponse()
        $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
        $body = $reader.ReadToEnd()
        $resp.Close()
        return ($body -match '"status"\s*:\s*"ok"')
    } catch {
        return $false
    }
}

$mutex = New-Object System.Threading.Mutex($false, 'Local\YTDL_Backend_Launcher')
try { $owned = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $owned = $true }
if (-not $owned) { Write-Log 'Outro iniciador ja esta em andamento; saindo.'; exit 0 }

try {
    Write-Log 'Iniciador acionado.'
    for ($n = 1; $n -le $maxAttempts; $n++) {
        if (Test-Health) { Write-Log 'Servidor online.'; exit 0 }

        try {
            $p = Start-Process -FilePath $pythonw -ArgumentList ('"{0}"' -f $appPy) `
                -WorkingDirectory (Split-Path $appPy) -WindowStyle Hidden -PassThru
            $null = $p.Handle  # sem isto o ExitCode nao fica disponivel no PowerShell 5.1

            # Espera ate 2 minutos: logo apos o login o disco costuma estar lento
            $limit = (Get-Date).AddSeconds(120)
            while ((Get-Date) -lt $limit) {
                if (Test-Health) { Write-Log "Servidor online (tentativa $n)."; exit 0 }
                if ($p.HasExited) { break }
                Start-Sleep -Milliseconds 500
            }

            if ($p.HasExited) {
                Write-Log "Tentativa ${n}: o Python encerrou com codigo $($p.ExitCode). Veja backend.log."
            } else {
                Write-Log "Tentativa ${n}: sem resposta em 120s; encerrando para tentar de novo."
                & taskkill.exe /PID $p.Id /T /F | Out-Null
            }
        } catch {
            Write-Log "Tentativa ${n}: $($_.Exception.Message)"
        }
        Start-Sleep -Seconds ([Math]::Min(5 * $n, 60))
    }
    Write-Log "Desistindo apos $maxAttempts tentativas."
    exit 1
} finally {
    $mutex.ReleaseMutex()
}
'@
    Set-Content -Path $LauncherPs1 -Value $psContent -Encoding UTF8

    # %LOCALAPPDATA% é resolvido pelo próprio VBS: funciona com acentos no nome do usuário
    $vbsContent = @'
Set WshShell = CreateObject("WScript.Shell")
launcher = WshShell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\YTDL\start_backend.ps1"
WshShell.Run "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & launcher & """", 0, False
'@
    Set-Content -Path $StartupVbs -Value $vbsContent -Encoding ASCII
}

function Start-DetachedBackend {
    # Inicia via WMI (WmiPrvSE.exe) fora da arvore/Job Object do terminal atual,
    # garantindo que o pythonw.exe permaneca ativo permanentemente em segundo plano.
    $cmdLine = "wscript.exe `"$StartupVbs`""
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $cmdLine
        CurrentDirectory = $LocalAppDir
    }
    if ($res.ReturnValue -ne 0) {
        Start-Process -FilePath "wscript.exe" -ArgumentList "`"$StartupVbs`"" -WorkingDirectory $LocalAppDir -WindowStyle Hidden
    }
}

function Wait-Backend([int]$Seconds) {
    $limit = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $limit) {
        if (Test-BackendRunning) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Test-Installed {
    return ((Test-Path $LauncherPs1) -and (Test-Path $StartupVbs) -and
            (Test-Path $RuntimePythonw) -and (Test-Path (Join-Path $RuntimeApp "app.py")))
}

switch ($Action) {
    "install" {
        Stop-BackendProcesses
        Start-Sleep -Milliseconds 500
        Install-Runtime
        Write-StartupScripts
        Start-DetachedBackend

        Write-Host ""
        if (Wait-Backend 60) {
            Write-Host "==========================================================" -ForegroundColor Green
            Write-Host " Inicializacao automatica do YT/DL configurada com sucesso!" -ForegroundColor Green
            Write-Host "==========================================================" -ForegroundColor Green
            Write-Host "Servidor instalado em: $LocalAppDir"
            Write-Host "Atalho de boot salvo em: $StartupVbs"
            Write-Host "Status atual do servidor: ONLINE (http://127.0.0.1:5000)" -ForegroundColor Cyan
        } else {
            Write-Host "AVISO: instalado, mas o servidor ainda nao respondeu." -ForegroundColor Yellow
            Write-Host "Veja os logs: $LauncherLog e $(Join-Path $LocalAppDir 'backend.log')" -ForegroundColor Yellow
            exit 1
        }
    }

    "start" {
        if (-not (Test-Installed)) {
            Write-Host "Instalacao local incompleta. Execute instalar_inicializacao_automatica.bat." -ForegroundColor Yellow
            exit 1
        }
        Start-DetachedBackend
        if (Wait-Backend 60) {
            Write-Host "Servidor ONLINE (http://127.0.0.1:5000)" -ForegroundColor Cyan
        } else {
            Write-Host "O servidor ainda nao respondeu. Veja: $LauncherLog" -ForegroundColor Yellow
            exit 1
        }
    }

    "uninstall" {
        # Remove o boot primeiro, para nao reiniciar; mantem os logs
        foreach ($f in @($StartupVbs, $LauncherPs1)) {
            if (Test-Path $f) { Remove-Item -LiteralPath $f -Force }
        }
        Stop-BackendProcesses
        Start-Sleep -Milliseconds 500
        foreach ($d in @($RuntimeApp, $RuntimeVenv)) {
            if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force }
        }
        Write-Host ""
        Write-Host "Inicializacao automatica removida e servidor silencioso encerrado." -ForegroundColor Yellow
    }

    "status" {
        Write-Host "Auto-start instalado: $(Test-Installed) ($StartupVbs)"
        Write-Host "Backend online (127.0.0.1:5000): $(Test-BackendRunning)"
        if (Test-Path $LauncherLog) {
            Write-Host "Ultimas linhas do iniciador:"
            Get-Content $LauncherLog -Tail 5 -Encoding UTF8
        }
    }
}
