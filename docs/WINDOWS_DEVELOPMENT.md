# Native Windows Development

## Requirements

- Python 3.11+
- Node.js dan npm
- PowerShell
- Tidak membutuhkan WSL, Docker Desktop, Docker Compose, atau Linux VM

## Setup

```powershell
.\dev.ps1 setup
```

Setup membuat `.venv`, memasang backend requirements, membuat config lokal tanpa menimpa file yang ada, dan memasang npm dependencies.

## Start

```powershell
.\dev.ps1 start
```

Perintah ini secara eksplisit mengaktifkan mode mock melalui `HM_WEB_PROVIDER_MODE=mock` untuk Docker dan service manager. Backend tersedia di `http://127.0.0.1:8090`, frontend Vite di `http://127.0.0.1:5173`.

## Stop

```powershell
.\dev.ps1 stop
```

## Test

```powershell
.\dev.ps1 test
```

Test dijalankan melalui `.venv` dan tidak memerlukan Docker daemon Arch Linux atau systemd.

## Provider behavior

- Arch/systemd/docker real tidak boleh dianggap tersedia di Windows.
- Mock Docker dan mock service manager digunakan saat `HM_WEB_PROVIDER_MODE=mock`.
- SQLite, FastAPI, backup validation portable, and domain/service logic tetap berjalan secara nyata.
- Untuk integrasi Docker nyata, set `HM_WEB_PROVIDER_MODE=real` hanya pada environment yang memang memiliki Docker CLI dan daemon; test tidak boleh bergantung pada ini.

## Build frontend

```powershell
.\dev.ps1 build
```
