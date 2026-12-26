# Laporan Audit Refactoring Homelab Manager

Tanggal audit: 2026-12-26
Branch audit: `refactor/deployment-oop-windows`

## Ringkasan eksekutif

Homelab Manager adalah aplikasi gabungan antara CLI maintenance notification-only dan dashboard web FastAPI/React. Implementasi saat ini sudah memiliki fitur operasional yang cukup lengkap, tetapi proses deployment masih terikat pada lokasi server lama, konfigurasi runtime tertanam di source tree, dan sebagian besar integrasi OS dilakukan langsung oleh modul business logic.

Refactoring akan mempertahankan kode dan fitur yang sudah stabil, sambil menambahkan:

- CLI root `hm` untuk `start` dan `stop` dashboard melalui systemd user.
- Unit systemd yang dapat digenerasi dari template dinamis terhadap lokasi repository.
- Pemisahan runtime data dari source tree yang dapat diperbarui.
- Provider abstractions untuk sistem, container, scheduler, notifikasi, dan metrics.
- Implementasi Windows dan mock yang eksplisit untuk development.
- Repository dan domain model untuk persistence SQLite.
- Dokumentasi deployment dan pengujian yang dapat diverifikasi.

## 1. Arsitektur sekarang

### 1.1 Komponen utama

- `bin/homelab-manager`: dispatcher Bash untuk status, pemeriksaan Arch/Docker, backup, laporan, Telegram, timer, dan log.
- `scripts/`: engine maintenance legacy berbasis script Python dan utilitas bersama.
- `web/backend/app/`: backend FastAPI.
- `web/backend/app/api/`: routing HTTP.
- `web/backend/app/services/`: logic backup, restore, transfer, scheduler, metrics, system, runner, logs, dan konfigurasi.
- `web/frontend/`: React 19 + TypeScript + Vite.
- `state/state.json`: state pemeriksaan dan backup.
- `web/data/metrics.sqlite`: riwayat metrik.
- `backups/`: arsip backup harian dan mingguan.
- `systemd/`: service dan timer untuk maintenance serta dashboard.

### 1.2 Alur request

Dashboard melayani API dan static frontend dari satu proses Uvicorn. API memanggil modul service, yang saat ini sering mengakses filesystem, subprocess, SQLite, konfigurasi, dan systemd secara langsung. Metrics disimpan dan dibaca oleh SQLite thread. Backup mengelola arsip dan konfigurasi melalui modul service yang juga menangani aturan filesystem.

### 1.3 Arsitektur penyimpanan

- State maintenance: `state/state.json`.
- Metrics: `web/data/metrics.sqlite`.
- Audit: `web/data/audit.log`.
- Restore staging: `web/data/restore/`.
- Konfigurasi: `config/manager.conf`, `config/telegram.env`, dan `web/config/web.env`.
- Backup: `backups/` atau lokasi aktif yang ditulis ke konfigurasi.
- Log maintenance: `logs/manager.log`.

## 2. Fitur yang harus dipertahankan

### Monitoring

- Hostname, OS, kernel, CPU, RAM, disk, uptime, dan tanda reboot.
- Riwayat CPU/RAM dengan rentang 1 jam, 6 jam, dan 24 jam.
- Status Docker dan pemeriksaan container/image.
- Pemeriksaan update resmi Arch Linux dan paket AUR.

### Backup dan restore

- Pembuatan arsip `.tar.zst` dan sidecar SHA-256.
- Daftar, verifikasi, retensi, unggah, unduh, hapus, dan restore arsip.
- Backup pengaman sebelum restore.
- Validasi archive terhadap traversal, symlink, device, ukuran, dan batas entry.
- Penyimpanan metadata backup melalui state dan laporan backup.

### Scheduler dan integrasi

- Empat timer systemd Homelab Manager: Arch, Docker, backup, dan report.
- Preview dan perubahan jadwal melalui drop-in systemd.
- Enable/disable timer.
- Notifikasi Telegram dengan mekanisme dedupe dan pemeriksaan secret.

### Dashboard

- React dashboard untuk overview, updates, backups, logs, scheduler, settings, dan actions.
- Background job/actions dengan satu runner aktif, cooldown, timeout, dan status job.
- Audit log untuk aksi administratif.
- Bearer authentication opsional.
- Static frontend production yang disajikan oleh FastAPI.

## 3. Masalah deployment saat ini

### Hardcode lokasi

Unit systemd dan dokumentasi masih memuat `/home/server/homelab-manager`, `/home/server/dockge`, `/home/server/homelab`, dan `/home/server/gubay`. Unit web juga memakai `WorkingDirectory`, `EnvironmentFile`, dan `ExecStart` absolut yang lama.

Dampak:

- Repository tidak dapat dipasang di lokasi lain tanpa banyak penggantian manual.
- Unit lama dapat menunjuk ke binary atau data yang salah.
- Update source dapat memperbaharui service tanpa mengubah runtime location secara konsisten.

### Bootstrap dan user experience

Saat ini proses setup dashboard memerlukan perintah terpisah untuk venv, pip, npm, build, environment, systemd, daemon-reload, enable, dan linger. Tidak ada dispatcher root yang memvalidasi dan mengimplementasikan `start`/`stop` sebagai lifecycle utama.

### Pemisahan runtime

Runtime data sebagian berada di dalam source tree:

- `web/data/metrics.sqlite`.
- `web/data/restore/`.
- `web/logs/`.
- `backups/`.
- `logs/`.
- `state/`.

Walaupun `.gitignore` melindungi banyak artefak, deployment atau pembaruan yang mengganti seluruh repository berisiko memindahkan atau kehilangan runtime data bila tidak dilakukan staging yang hati-hati.

### Docker Compose

Tidak ada Docker Compose milik dashboard yang ditemukan, dan aplikasi web sudah disajikan native. Namun dokumentasi serta unit lama masih memiliki asumsi docker.service dan lokasi Docker eksternal. Setelah refactoring, Docker hanya menjadi provider yang memonitor objek eksternal, bukan process manager aplikasi.

### Keamanan process manager

Unit web sudah memiliki beberapa hardening, tetapi `ReadWritePaths` masih berisi banyak path absolut lama. Unit tidak portable, dan `ProtectHome=read-only` dapat menghalangi lokasi konfigurasi baru bila tidak dibentuk secara dinamis.

## 4. Masalah kompatibilitas Windows

### System modules

Kegagalan portability terbesar berada pada `system.py` dan `metrics.py`, yang langsung membaca `/proc/stat`, `/proc/meminfo`, `/proc/uptime`, dan `/etc/os-release`.

### Linux commands

- `pacman` dan `pacman -Q` hanya tersedia di Arch.
- `systemctl --user` hanya tersedia di Linux.
- `docker` mungkin tersedia di Windows tetapi tidak boleh diasumsikan.
- `flock`, `tar.zst`, `zstd`, dan beberapa shell utility memerlukan abstraksi atau fallback.
- Restore saat ini memiliki target hardcode dan batas hanya terhadap `/home/server`.

### Path dan filesystem

- Default konfigurasi dibentuk dari `__file__` dan lokasi repository, bukan runtime directory terpisah.
- Pemisahan Windows path menggunakan `:` dan drive letter belum konsisten pada konfigurasi.
- `chmod(0o700)` adalah no-op/berbeda pada Windows.
- Restore dan backup allowance perlu allow-list konfigurasi lintas-platform.

### Subprocess

Sebagian utilitas sudah menggunakan argumen list dan `shell=False`, tetapi beberapa binding path serta penanganan command/platform perlu dipusatkan agar Windows development tidak bergantung pada Bash.

## 5. Masalah desain OOP

### Status saat ini

- Ada beberapa class, terutama `MetricsStore`, tetapi sebagian besar modul tetap berbasis fungsi.
- Tidak ada hierarchy inheritance yang jelas untuk provider OS/container/service/notifikasi.
- Tidak ada interface `ABC` sebagai contract lintas implementation.
- API router dan service kadang mengakses konstanta global serta modul lain secara langsung.
- Persistence SQLite sudah ada pada metrics, tetapi repository/data access belum terpisah sebagai lapisan.
- Domain model masih berbentuk dict; validasi dan state internal tidak dienkapsulasi secara object-oriented.

### Dampak

- Sulit mengganti Arch dengan Windows/mock tanpa mengubah service.
- Sulit menguji backup, restore, service, dan metrics tanpa OS nyata.
- State business logic tersebar di dict, exception generic, dan cache global.
- Konsekuensi perubahan sulit dilacak dan risiko regresi tinggi.

## 6. Potensi masalah keamanan, concurrency, dan integritas

### Secret

- Token auth hanya dibaca dari environment.
- Telegram secret tidak boleh dibaca atau dikirim ke frontend.
- Restore report tidak boleh mencetak isi env.
- Audit dan log harus memastikan token tidak ikut dicetak.

### Concurrency

- Ada `_lock` untuk cache dan runner untuk aksi tunggal, tetapi locking lintas proses belum selalu ada.
- Start dashboard harus memastikan hanya satu instance Uvicorn aktif.
- Job background memerlukan lifecycle stop yang tidak meninggalkan subprocess orphan.
- Tulis konfigurasi harus tetap atomic dan tidak memotong file saat crash.

### Data integrity

- Backup dan restore perlu verifikasi sebelum dan sesudah penerapan.
- Konfigurasi dan database harus menggunakan write atomic atau transaksi SQLite.
- Migrasi data lama tidak boleh menimpa atau menghapus state lama.
- Runtime database tidak boleh berada di source directory yang akan ditimpa deployment.

### Path traversal

- Allow-list sudah cukup baik untuk backup root, tetapi target restore dan external storage perlu guard lintas-platform.
- Upload harus mempertahankan batas zstd, tar entry, symlink, device, dan ukuran.
- Delete harus memastikan archive berada di aktif root dan sidecar ikut terhapus dengan aman.

## 7. Rencana refactoring bertahap

### Tahap A — Audit dan checkpoint

- Buat branch khusus.
- Commit laporan audit.
- Dokumentasikan baseline test/build.

### Tahap B — Runtime dan process management

- Tambahkan `hm` root CLI.
- Tambahkan `hm start`, `hm stop`, dan status.
- Buat env file dari template tanpa menimpa config pengguna.
- Buat venv production, build frontend, install unit systemd, daemon-reload.
- Gunakan path repository dan state path yang dinamis.
- Sistem state/XDG runtime terpisah dari source update bila memungkinkan.
- Hapus kebutuhan Docker Compose untuk aplikasi.

### Tahap C — Windows native development

- Tambahkan `dev.ps1` dengan `setup`, `start`, `test`, `stop`, dan `build`.
- Jalankan backend dan frontend sebagai dua proses native Windows.
- Tambahkan mock provider yang eksplisit melalui env atau config.
- Jangan mengaktifkan mock secara diam-diam pada production.

### Tahap D — Platform abstraction

- Tambahkan ABC untuk system, package manager, container, service manager, filesystem, scheduler, dan notification.
- Implementasi Arch, Windows, Docker nyata, mock Docker, systemd, dan mock service.
- Ubah API/service agar bergantung pada interface dan dependency injection.

### Tahap E — Domain dan persistence

- Tambahkan domain models: `Server`, `SystemMetrics`, `BackupArchive`, `BackupJob`, `ServiceStatus`, `UpdateCheckResult`, `Incident`, dan `Notification` sesuai kebutuhan nyata.
- Tambahkan encapsulation dan validasi model.
- Tambahkan custom exceptions domain.
- Tambahkan repository SQLite untuk metrics dan metadata terstruktur.
- Migrasi lama dipertahankan dan additif.

### Tahap F — Pengujian dan regression

- Tambahkan pytest untuk domain, provider, repository, backup, restore, validation, API, scheduler, dan exception handling.
- Jalankan backend/test dan frontend build.
- Pastikan test Windows tidak membutuhkan Docker atau daemon Arch.

### Tahap G — Dokumentasi dan acceptance

- Perbarui README.
- Tambahkan docs architecture, OOP design, deployment, Windows development, dan testing.
- Verifikasi start/stop pada Arch apabila lingkungan tersedia.
- Laporkan hasil pengujian Windows secara nyata.

## 8. Keputusan arsitektur awal

1. Backend tetap FastAPI dan static frontend tetap disajikan dari proses yang sama pada production.
2. `Docker Compose` tidak digunakan untuk deployment aplikasi; Docker tetap hanya provider eksternal.
3. `systemd --user` menjadi process manager utama; `linger` dicoba tetapi tidak memaksa perubahan privilege bila tidak tersedia.
4. Operasi privileged hanya untuk `loginctl enable-linger` atau setup khusus yang dibutuhkan; aplikasi tetap dijalankan sebagai user non-root.
5. Source update tidak akan menghapus `config/`, `state/`, `backups/`, `logs/`, atau database runtime.
6. Runtime data utama default berada di konfigurasi deployment/XDG user directories atau direktori project yang dapat diexport secara eksplisit, dan selalu dipisahkan dari build frontend.
7. Windows memakai mock provider secara default untuk integrasi Linux/Docker, kecuali operator mengaktifkan provider nyata secara eksplisit.
8. Refactoring dilakukan bertahap di atas implementasi existing agar fitur tidak ditulis ulang tanpa kebutuhan.

## 9. Risiko perubahan

- Perubahan path restore dapat mengubah asumsi file yang ada di server lama.
- Re-generasi service dapat menggantikan unit manual bila tidak dibuat dengan preservasi dan marker yang jelas.
- Refactor system provider dapat menimbulkan regresi update checker bila command Arch tidak dipisahkan dengan baik.
- Native Windows development dapat membuat pengecekan backup/restore berbeda dari permission Linux.
- SQLite concurrent worker dan service restart perlu locking yang teruji.
- Unit systemd hardening dapat memblokir storage baru bila tidak diberi ReadWritePaths yang sesuai.
- Migrasi konfigurasi lama perlu backward compatibility agar file production tidak ditimpa.

## 10. Baseline yang perlu diuji sebelum perubahan besar

- Install dependencies backend dan frontend.
- Jalankan API health.
- Jalankan frontend build.
- Jalankan baseline backup dry-run bila environment aman.
- Jalankan test yang tersedia, bila ada.
- Catat hasil test dalam laporan testing pada tahap akhir.

## 11. Deliverables

- `reports/refactoring-audit.md` — laporan ini.
- `hm` dan `dev.ps1` — lifecycle development dan production.
- Provider dan domain architecture modular.
- Unit systemd dinamis.
- Automated pytest dan coverage documentation.
- README dan docs deployment/Windows/OOP/testing.
- Branch terpisah untuk semua perubahan, tanpa push.
