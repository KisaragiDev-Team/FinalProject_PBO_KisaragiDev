param(
    [ValidateSet("setup", "start", "stop", "test", "build", "status")]
    [string]$Command = "setup"
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Backend = Join-Path $Root "web\backend"
$Frontend = Join-Path $Root "web\frontend"
$Venv = Join-Path $Root ".venv"
$BackendPython = Join-Path $Venv "Scripts\python.exe"
$Runtime = Join-Path $Root "var"
$RunDir = Join-Path $Runtime "run"
$LogDir = Join-Path $Runtime "logs"
$BackendPidFile = Join-Path $RunDir "backend.pid"
$FrontendPidFile = Join-Path $RunDir "frontend.pid"

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command not found: $Name"
    }
}

function Setup-Config {
    $managerExample = Join-Path $Root "config\manager.conf.example"
    $managerConfig = Join-Path $Root "config\manager.conf"
    $telegramExample = Join-Path $Root "config\telegram.env.example"
    $telegramConfig = Join-Path $Root "config\telegram.env"
    $webExample = Join-Path $Root "web\config\web.env.example"
    $webConfig = Join-Path $Root "web\config\web.env"

    # Existing configuration is never overwritten.
    if (-not (Test-Path $managerConfig)) { Copy-Item $managerExample $managerConfig }
    if (-not (Test-Path $telegramConfig)) { Copy-Item $telegramExample $telegramConfig }
    if (-not (Test-Path $webConfig)) { Copy-Item $webExample $webConfig }
    New-Item -ItemType Directory -Force -Path $RunDir, $LogDir | Out-Null
}

function Initialize-DevEnvironment {
    $env:HM_WEB_PROVIDER_MODE = "mock"
    $env:HM_WEB_RUNTIME_DIR = $Runtime
    $env:HM_MANAGER_RUNTIME_DIR = $Runtime
    $env:PYTHONPATH = $Backend
}

function Setup-Environment {
    Require-Command python
    Require-Command npm

    if (-not (Test-Path $BackendPython)) {
        & python -m venv $Venv
    }
    $requirements = Join-Path $Backend "requirements.txt"
    & $BackendPython -m pip install --disable-pip-version-check -q -r $requirements
    & $BackendPython -m pip install --disable-pip-version-check -q pytest pytest-cov httpx

    if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
        Push-Location $Frontend
        try {
            if (Test-Path (Join-Path $Frontend "package-lock.json")) { npm ci } else { npm install }
        } finally { Pop-Location }
    }
}

function Get-ManagedProcess([string]$PidFile) {
    if (-not (Test-Path $PidFile)) { return $null }
    $raw = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $processId = 0
    if (-not [int]::TryParse([string]$raw, [ref]$processId)) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        return $null
    }
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($null -eq $process) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        return $null
    }
    return $process
}

function Stop-ManagedProcess([string]$PidFile) {
    $process = Get-ManagedProcess $PidFile
    if ($null -ne $process) {
        & taskkill.exe /PID $process.Id /T /F 2>$null | Out-Null
        Write-Host "Stopped process $($process.Id) ($([System.IO.Path]::GetFileName($PidFile)))."
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

function Wait-Backend([string]$Url, [int]$TimeoutSeconds = 20) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return $true }
        } catch {
            Start-Sleep -Milliseconds 400
        }
    }
    return $false
}

function Start-Backend {
    if ($null -ne (Get-ManagedProcess $BackendPidFile)) {
        Write-Host "Backend already running (pid $((Get-ManagedProcess $BackendPidFile).Id))."
        return
    }
    $stdout = Join-Path $LogDir "backend.out.log"
    $stderr = Join-Path $LogDir "backend.err.log"
    $process = Start-Process -FilePath $BackendPython -ArgumentList "-m", "app" `
        -WorkingDirectory $Backend -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    Set-Content -Path $BackendPidFile -Value $process.Id -Encoding ASCII
    if (Wait-Backend "http://127.0.0.1:8090/api/health") {
        Write-Host "Backend: http://127.0.0.1:8090 (mock mode, pid $($process.Id))"
    } else {
        Write-Host "Backend started (pid $($process.Id)) but /api/health did not answer yet." -ForegroundColor Yellow
        Write-Host "Check logs: $stderr"
    }
}

function Start-Frontend {
    if ($null -ne (Get-ManagedProcess $FrontendPidFile)) {
        Write-Host "Frontend already running (pid $((Get-ManagedProcess $FrontendPidFile).Id))."
        return
    }
    $stdout = Join-Path $LogDir "frontend.out.log"
    $stderr = Join-Path $LogDir "frontend.err.log"
    $process = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--host", "127.0.0.1" `
        -WorkingDirectory $Frontend -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    Set-Content -Path $FrontendPidFile -Value $process.Id -Encoding ASCII
    Write-Host "Frontend: http://127.0.0.1:5173 (pid $($process.Id))"
}

function Show-Status {
    foreach ($pair in @(@("Backend", $BackendPidFile), @("Frontend", $FrontendPidFile))) {
        $process = Get-ManagedProcess $pair[1]
        if ($null -ne $process) {
            Write-Host "$($pair[0]): running (pid $($process.Id))"
        } else {
            Write-Host "$($pair[0]): stopped"
        }
    }
    if (Test-Path (Join-Path $Backend "app")) {
        Write-Host "Runtime data: $Runtime"
    }
}

switch ($Command) {
    "setup" {
        Setup-Config
        Setup-Environment
        Write-Host "Native Windows setup complete (no Docker, no WSL)."
    }
    "start" {
        Setup-Config
        Setup-Environment
        Initialize-DevEnvironment
        Start-Backend
        Start-Frontend
        Write-Host "Provider mode: mock | Runtime: $Runtime"
    }
    "stop" {
        Stop-ManagedProcess $BackendPidFile
        Stop-ManagedProcess $FrontendPidFile
        Write-Host "Development processes stopped. Runtime data kept in $Runtime."
    }
    "test" {
        Setup-Config
        Setup-Environment
        Initialize-DevEnvironment
        Push-Location $Root
        try {
            & $BackendPython -m pytest web\backend\tests -q
            if ($LASTEXITCODE -ne 0) { throw "Backend tests failed (exit $LASTEXITCODE)." }
        } finally { Pop-Location }
    }
    "build" {
        Setup-Config
        Setup-Environment
        Push-Location $Frontend
        try {
            npm run typecheck
            if ($LASTEXITCODE -ne 0) { throw "Frontend typecheck failed (exit $LASTEXITCODE)." }
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "Frontend build failed (exit $LASTEXITCODE)." }
        } finally { Pop-Location }
        Write-Host "Frontend typecheck and production build completed."
    }
    "status" {
        Show-Status
    }
}
