param(
    [ValidateSet("setup", "start", "stop", "test", "build", "status")]
    [string]$Command = "help"
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Backend = Join-Path $Root "web\backend"
$Frontend = Join-Path $Root "web\frontend"
$Venv = Join-Path $Root ".venv"
$BackendPython = Join-Path $Venv "Scripts\python.exe"
$BackendPid = Join-Path $env:TEMP "homelab-manager-backend.pid"
$FrontendPid = Join-Path $env:TEMP "homelab-manager-frontend.pid"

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

    if (-not (Test-Path $managerConfig)) { Copy-Item $managerExample $managerConfig }
    if (-not (Test-Path $telegramConfig)) { Copy-Item $telegramExample $telegramConfig }
    if (-not (Test-Path $webConfig)) { Copy-Item $webExample $webConfig }

    $webText = Get-Content $webConfig -Raw
    $webText = [regex]::Replace($webText, '(?m)^HM_WEB_FRONTEND_DIST=.*$', "HM_WEB_FRONTEND_DIST=$Frontend\dist")
    $webText = [regex]::Replace($webText, '(?m)^HM_WEB_BACKUP_ROOTS=.*$', "HM_WEB_BACKUP_ROOTS=$Root\backups")
    $webText | Set-Content -Path $webConfig -Encoding UTF8
}

function Setup-Environment {
    Require-Command python
    Require-Command npm

    if (-not (Test-Path $BackendPython)) {
        python -m venv $Venv
    }
    & $BackendPython -m pip install --upgrade pip
    & $BackendPython -m pip install -r (Join-Path $Backend "requirements.txt")

    if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
        Push-Location $Frontend
        try { npm install } finally { Pop-Location }
    }
}

function Stop-ManagedProcess([string]$PidFile) {
    if (-not (Test-Path $PidFile)) { return }
    $processId = Get-Content $PidFile -ErrorAction SilentlyContinue
    if ($processId) {
        $process = Get-Process -Id ([int]$processId) -ErrorAction SilentlyContinue
        if ($process) { Stop-Process -Id ([int]$processId) -Force }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

switch ($Command) {
    "setup" {
        Setup-Config
        Setup-Environment
        Write-Host "Native Windows setup complete."
    }
    "start" {
        Setup-Config
        Setup-Environment

        $env:HM_WEB_MOCK = "true"
        $env:HM_WEB_PROVIDER_MODE = "mock"

        Push-Location $Backend
        try {
            $backendProcess = Start-Process -FilePath $BackendPython -ArgumentList "-m app" -WorkingDirectory $Backend -PassThru -WindowStyle Normal
            Set-Content -Path $BackendPid -Value $backendProcess.Id
        } finally { Pop-Location }

        Push-Location $Frontend
        try {
            $frontendProcess = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev -- --host 127.0.0.1" -WorkingDirectory $Frontend -PassThru -WindowStyle Normal
            Set-Content -Path $FrontendPid -Value $frontendProcess.Id
        } finally { Pop-Location }

        Write-Host "Mock development mode enabled."
        Write-Host "Backend: http://127.0.0.1:8090"
        Write-Host "Frontend: http://127.0.0.1:5173"
    }
    "stop" {
        Stop-ManagedProcess $BackendPid
        Stop-ManagedProcess $FrontendPid
        Write-Host "Development processes stopped."
    }
    "test" {
        Setup-Environment
        & $BackendPython -m pip install pytest pytest-cov
        & $BackendPython -m pytest web\backend\tests -v
    }
    "build" {
        Setup-Environment
        Push-Location $Frontend
        try { npm run build } finally { Pop-Location }
    }
    "status" {
        foreach ($pidFile in @($BackendPid, $FrontendPid)) {
            if (Test-Path $pidFile) {
                $processId = Get-Content $pidFile
                $process = Get-Process -Id ([int]$processId) -ErrorAction SilentlyContinue
                Write-Host "$pidFile : $(if ($process) { 'running' } else { 'stopped' })"
            } else {
                Write-Host "$pidFile : stopped"
            }
        }
    }
}
