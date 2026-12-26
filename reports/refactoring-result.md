# Laporan Hasil Refactoring Homelab Manager

Tanggal: 2026-12-26
Branch: `refactor/deployment-oop-windows`

## Ringkasan perubahan

1. **Deployment portable Arch Linux (`hm`)**
   - `./hm start`, `./hm stop`, `./hm status`.
   - Config hanya dibuat bila belum ada; config existing tidak diubah.
   - Runtime default di `${XDG_DATA_HOME:-$HOME/.local/share}/homelab-manager`
     dengan fallback data legacy di repo.
   - Unit systemd user dinamis (path absolut repo, `.venv` root, runtime dir,
     EnvironmentFile, hardening, ReadWritePaths), venv dengan fingerprint
     requirements, build frontend hanya bila perlu, start idempotent,
     stop tanpa menghapus data, percobaan enable-linger dengan peringatan.
2. **Development native Windows (`dev.ps1`)**
   - `setup`, `start`, `stop`, `test`, `build`, `status`.
   - Mode mock eksplisit, runtime di `var/`, PID dan log di `var/run` dan
     `var/logs`, start idempotent, stop mematikan process tree.
3. **Arsitektur OOP**
   - Domain model tervalidasi dan immutable (`SystemMetrics`, `ServiceStatus`,
     `Server`, `UpdateCheckResult`, `BackupArchive`, `BackupJob`, `Incident`,
     `Notification`).
   - Interface `ABC` untuk system, package manager, container, service manager,
     scheduler, notifikasi.
   - Provider nyata (Arch, Windows native, systemd, Docker, Telegram) dan mock
     eksplisit melalui factory dengan nilai mode tervalidasi.
   - Service komposisi: `MonitoringService`, `NotificationManager`,
     `MetricsStore` + `MetricsRepository`, facade `system`, scheduler service
     berbasis provider, update service dengan normalisasi domain.
   - Exception domain dan pemetaan HTTP; error provider tidak membuat
     `/api/health` gagal 500.
4. **Portabilitas dan keamanan**
   - zstd portabel (`compression.zstd` atau paket `zstandard`).
   - `FileLock`, `temp_dir`, disk usage, dan environment subprocess portabel.
   - Validasi arsip backup/restore (traversal, symlink, ukuran, tipe entri),
     path compose POSIX tetap dikenali di Windows, validasi `..` pada env,
     cache verifikasi SHA-256 memperhitungkan perubahan sidecar.
   - Template `web/config/web.env.example` dan unit systemd tidak lagi
     hardcode `/home/server/homelab-manager`; dokumentasi deployment memakai
     path generik.
5. **Test dan dokumentasi**
   - Suite pytest di `web/backend/tests/` (64 test) berjalan native Windows.
   - `docs/ARCHITECTURE.md`, `docs/OOP_DESIGN.md`, `docs/DEPLOYMENT.md`,
     `docs/WINDOWS_DEVELOPMENT.md`, `docs/TESTING.md` diperbarui sesuai
     implementasi.

## Hasil verifikasi nyata

| Pemeriksaan | Hasil |
|---|---|
| `.\dev.ps1 test` (Windows Python 3.11.9, `.venv`) | 64 passed |
| `npm run typecheck` | lulus |
| `npm run build` | lulus |
| `.\dev.ps1 start` + `/api/health` + frontend `/` | 200 OK, mode mock, server overview tampil |
| `.\dev.ps1 start` kedua saat berjalan | tidak membuat proses duplikat |
| `.\dev.ps1 stop` + cek port | backend/frontend berhenti |
| `bash -n hm` dan kompilasi blok Python heredoc | lulus |
| Eksekusi `./hm` di Arch Linux dengan systemd user nyata | belum diuji di sesi ini |

## Batasan / langkah berikutnya

- Jalankan `./hm start`, `./hm status`, `./hm stop` di Arch Linux nyata untuk
  verifikasi unit, linger, dan permission ReadWritePaths.
- Delivery Telegram terjadwal tetap ditangani script maintenance legacy;
  `NotificationManager` sudah tersedia dan teruji tetapi belum dipanggil
  otomatis oleh aksi dashboard.
- `scripts/check_docker.py` dan `scripts/backup.py` masih memuat asumsi
  server legacy untuk path compose/Crafty; tidak diubah agar perilaku engine
  maintenance existing tidak rusak.
