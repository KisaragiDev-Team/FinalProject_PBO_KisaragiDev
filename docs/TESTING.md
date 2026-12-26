# Testing

## Native Windows

```powershell
.\dev.ps1 test
```

Atau langsung (dengan environment yang sama seperti yang disetel `dev.ps1`
dan `tests/conftest.py`):

```powershell
.\.venv\Scripts\python -m pytest web\backend\tests -v
```

`web/backend/tests/conftest.py` menambahkan `web/backend` ke `sys.path`,
mengarahkan runtime data ke direktori temp sekali pakai, dan menyetel
`HM_WEB_PROVIDER_MODE=mock` sebelum modul `app` diimpor. Tidak ada Docker,
WSL, atau systemd yang dibutuhkan.

## Coverage

```powershell
.\.venv\Scripts\python -m pytest web\backend\tests --cov=app --cov-report=term-missing
```

## Test suite

File test di `web/backend/tests/`:

- `test_refactor_foundation.py` — fondasi model, exception, mock provider,
  factory, repository SQLite.
- `test_api_health.py` — `/api/health` mengekspos mode mock eksplisit.
- `test_domain_models.py` — validasi `SystemMetrics`, aggregate `Server`,
  transisi `BackupJob`, `Incident.from_check_result`, `UpdateCheckResult`
  immutable, `BackupArchive`, `Notification`.
- `test_providers.py` — kontrak `ABC`, pemilihan factory (`mock`, `auto`,
  `real`, Linux/Windows, mode invalid), provider mock, shared state mock
  scheduler, `NotificationManager` + isolasi error channel, sanitasi token
  Telegram, komposisi `MonitoringService`.
- `test_services.py` — monitoring dengan provider gagal, `MetricsStore` +
  `MetricsRepository` (sample, latest, series, prune/retention dasar),
  normalisasi updates/incidents, validasi dan penerapan jadwal scheduler mock,
  inspeksi arsip `.tar.zst` asli (valid, rusak, traversal, symlink), verifikasi
  SHA-256 + cache sidecar, preview/rencana restore dengan prefix, upload/tiket
  download, serta runner (validasi aksi, error platform, cooldown, serialisasi
  job).
- `test_api.py` — endpoint health/system/history/updates/settings/logs,
  scheduler API, actions API, backups API (upload, snapshot, ticket download,
  preview, delete, retensi/storage validation), auth guard token.
- `test_config_runtime.py` — resolusi runtime vs legacy, path absolut/relatif,
  default restore prefix Windows, tidak ada path server lama di config.

## Current verified result (2026-12-26, Windows native)

- Backend: **64 tests passed** (`.\dev.ps1 test`, Python 3.11.9, `.venv`).
- Frontend: `npm run typecheck` lulus; `npm run build` lulus (Vite 8.3.8).
- `dev.ps1` smoke: `start` menyalakan backend `:8090` + frontend `:5173`,
  `/api/health` 200 dengan `provider_mode=mock` dan server overview, start
  kedua tidak menduplikasi proses, `stop` menghentikan keduanya dan port tidak
  lagi merespons.
- `hm`: syntax dicek dengan `bash -n`, blok Python heredoc dikompilasi; belum
  dijalankan pada sesi Arch Linux/systemd nyata.
- Peringatan saat test: `DeprecationWarning` dari dependency FastAPI/Starlette
  (`opentelemetry`, `httpx`), bukan kegagalan test.

## Batasan

- Provider nyata Arch/systemd/Docker dan lifecycle `./hm` di Arch Linux harus
  diverifikasi pada mesin Arch dengan user systemd session.
- Jaringan/Telegram nyata tidak dipanggil dalam test; provider diuji dengan
  monkeypatch dan fake channel.
