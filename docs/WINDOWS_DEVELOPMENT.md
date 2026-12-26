# Native Windows Development

## Requirements

- Python 3.11+ (tersedia di PATH sebagai `python`)
- Node.js dan npm
- PowerShell
- Tidak membutuhkan WSL, Docker Desktop, Docker Compose, atau Linux VM

## Setup

```powershell
.\dev.ps1 setup
```

`setup` membuat config lokal dari template hanya bila belum ada (tidak menimpa
config existing), membuat `.venv` di root repo, memasang backend requirements
(termasuk `zstandard` untuk kompresi arsip), `pytest`, `pytest-cov`, `httpx`,
dan menjalankan `npm ci`/`npm install` bila `node_modules` belum ada.

## Start

```powershell
.\dev.ps1 start
```

Perilaku:

- Menyetel `HM_WEB_PROVIDER_MODE=mock`, `HM_WEB_RUNTIME_DIR` dan
  `HM_MANAGER_RUNTIME_DIR` ke `var\` di repo, serta `PYTHONPATH` ke
  `web\backend`.
- Menjalankan backend FastAPI di `http://127.0.0.1:8090` dan Vite di
  `http://127.0.0.1:5173`.
- PID dicatat di `var\run\backend.pid` dan `var\run\frontend.pid`; log proses
  di `var\logs\`.
- Jika backend/frontend sudah berjalan, `start` tidak membuat instance kedua.
- `start` menunggu `/api/health` merespons sebelum melaporkan backend siap.

## Status dan Stop

```powershell
.\dev.ps1 status
.\dev.ps1 stop
```

`stop` menghentikan process tree backend/frontend dan menghapus PID file, tanpa
menghapus data di `var\`. `status` menampilkan status proses berdasarkan PID
file.

## Test

```powershell
.\dev.ps1 test
```

Test dijalankan dengan `.venv\Scripts\python -m pytest web\backend\tests -q`.
`conftest.py` mengisolasi runtime data ke direktori temp dan menyetel mode mock,
sehingga test tidak menyentuh data/config pengembang. Tidak memerlukan Docker
daemon atau systemd.

## Build

```powershell
.\dev.ps1 build
```

Menjalankan `npm run typecheck` lalu `npm run build` di `web\frontend`.

## Provider behavior

- Default Windows adalah `mock`; `dev.ps1 start` juga menyetelnya eksplisit.
- Mode `mock` memakai `MockSystemProvider`, `MockDockerProvider`,
  `MockServiceProvider`, `MockSchedulerProvider`, dan
  `MockPackageManagerProvider`.
- `HM_WEB_PROVIDER_MODE=real`/`auto` di Windows memakai metrics Windows native
  (stdlib + Win32, tanpa WSL), `WindowsPackageManagerProvider` (tidak tersedia),
  dan `RealDockerProvider` bila ingin menguji Docker CLI nyata. systemd tetap
  tidak tersedia di Windows sehingga service/scheduler memakai mock eksplisit.
- Aksi maintenance berbasis bash (`check-arch`, `check-docker`, `backup`) gagal
  dengan pesan jelas di Windows/mock mode, bukan error executable hilang.
- SQLite, FastAPI, validasi backup/restore (termasuk zstd), scheduler mock, dan
  domain/service logic berjalan nyata di Windows.

## Verified on this machine

- `.\dev.ps1 test`: 64 passed (Python 3.11.9, `.venv`, mock provider).
- `.\dev.ps1 build` equivalent: `npm run typecheck` dan `npm run build` lulus.
- Smoke test `.\dev.ps1 start` -> `/api/health` 200 + frontend 200 -> `start`
  kedua tidak menduplikasi proses -> `.\dev.ps1 stop` -> kedua port mati.
