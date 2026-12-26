# Homelab Manager — Web Dashboard

Dashboard web untuk maintenance Arch Linux homelab. Backend FastAPI
menyajikan REST API dan hasil build frontend React dari satu proses, tanpa
Docker Compose. Fitur: monitoring host, hasil pemeriksaan update Arch/Docker,
riwayat metrik, pengelolaan backup (storage, retensi, unggah/unduh, hapus,
restore), serta editor jadwal empat timer systemd maintenance.

Tidak ada path `/home/server/homelab-manager` yang di-hardcode pada aplikasi
maupun lifecycle. Lokasi diturunkan dari lokasi repo; data runtime baru
disimpan di luar source tree.

## 1. Prinsip

- Dashboard **tidak** meng-upgrade paket, mem-pull image, atau me-restart
  container. Manajemen Docker tetap manual/Dockge.
- Aksi maintenance memanggil perintah yang sudah ada dengan argumen tetap dan
  `shell=False`: `check arch`, `check docker`, `backup`.
- Aksi tersebut hanya tersedia di Linux saat provider tidak dalam mode mock;
  di Windows/mock mode aksi gagal dengan pesan jelas.
- Backup memakai engine backup yang sudah ada. Dashboard membaca arsip,
  menulis konfigurasi storage/retensi, menghapus arsip yang dikonfirmasi,
  menerima unggahan tervalidasi, dan menjalankan restore dengan backup
  pengaman lebih dulu.
- Scheduler hanya mengubah empat timer Homelab Manager lewat drop-in
  `50-dashboard.conf`; timer lain tidak disentuh.
- Token Telegram, password, dan isi environment file tidak pernah dibaca untuk
  API maupun dikirim ke browser.
- Operasi file dibatasi ke direktori terkelola dan allow-list storage.
- Frontend memakai path relatif `/api/...` sehingga aman di belakang reverse
  proxy, termasuk sub-path.

## 2. Struktur

```text
repo/
├── hm                          # lifecycle Arch: start|stop|status
├── dev.ps1                     # lifecycle Windows native
├── .venv/                      # virtualenv root (dibuat hm / dev.ps1)
├── web/
│   ├── backend/
│   │   ├── app/
│   │   │   ├── main.py         # FastAPI + static frontend
│   │   │   ├── config.py       # env + path runtime/legacy
│   │   │   ├── core/           # exception + helper zstd
│   │   │   ├── domain/         # model + interface ABC
│   │   │   ├── infrastructure/ # provider platform + repository SQLite
│   │   │   ├── services/       # monitoring, metrics, backup, restore, ...
│   │   │   └── api/            # routing HTTP
│   │   ├── requirements.txt
│   │   └── tests/              # pytest (native Windows, mock mode)
│   ├── frontend/               # React + TypeScript + Tailwind + Recharts
│   └── config/
│       ├── web.env             # lokal (600, tidak di-commit)
│       └── web.env.example
└── docs/                       # arsitektur, OOP, deployment, Windows, testing
```

## 3. Setup

### Arch Linux (produksi)

```bash
./hm start     # venv, dependency, build frontend bila perlu, unit + start
./hm status
./hm stop
```

Detail perilaku dan runtime dir ada di [`docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md).

### Windows native (development, tanpa WSL/Docker)

```powershell
.\dev.ps1 setup
.\dev.ps1 start
.\dev.ps1 status
.\dev.ps1 stop
.\dev.ps1 test
.\dev.ps1 build
```

Detail ada di [`docs/WINDOWS_DEVELOPMENT.md`](../docs/WINDOWS_DEVELOPMENT.md).

### Manual

```bash
python3 -m venv .venv
.venv/bin/pip install -r web/backend/requirements.txt
cd web/frontend && npm install && npm run build && cd ../..
HM_WEB_PROVIDER_MODE=auto .venv/bin/python -m app   # dari web/backend atau dengan PYTHONPATH
```

`config/manager.conf`, `config/telegram.env`, dan `web/config/web.env` hanya
disalin dari template bila belum ada; file yang sudah ada tidak ditimpa.

## 4. Konfigurasi lingkungan (`web.env`)

Nilai kosong berarti default:

| Variabel | Default | Fungsi |
|---|---|---|
| `HM_WEB_PROVIDER_MODE` | `auto` di Unix, `mock` di Windows | `auto`/`real`/`mock`; nilai lain -> error konfigurasi (503) |
| `HM_WEB_RUNTIME_DIR` / `HM_MANAGER_RUNTIME_DIR` | `$XDG_DATA_HOME/homelab-manager` | lokasi data runtime (state, log, backup, metrics, restore) |
| `HM_WEB_HOST` | `0.0.0.0` | bind address (`127.0.0.1` untuk local-only) |
| `HM_WEB_PORT` | `8090` | port HTTP |
| `HM_WEB_WORKERS` | `1` | jumlah worker uvicorn |
| `HM_WEB_LOG_LEVEL` | `info` | level log |
| `HM_WEB_FRONTEND_DIST` | `web/frontend/dist` | lokasi build frontend |
| `HM_WEB_POLL_MS` | `10000` | saran interval polling UI (ms) |
| `HM_WEB_METRICS_INTERVAL` | `30` | interval sampling CPU/RAM (detik) |
| `HM_WEB_METRICS_RETENTION_DAYS` | `7` | retensi riwayat metrik |
| `HM_WEB_TIMEOUT_CHECK` | `900` | timeout aksi check (detik) |
| `HM_WEB_TIMEOUT_BACKUP` | `3600` | timeout aksi backup (detik) |
| `HM_WEB_ACTION_COOLDOWN` | `60` | jeda minimal antar aksi sejenis (detik) |
| `HM_WEB_AUTH_TOKEN` | kosong | bearer token; wajib untuk akses internet |
| `HM_WEB_FORWARDED_ALLOW_IPS` | `127.0.0.1` | proxy yang dipercaya untuk `X-Forwarded-*` |
| `HM_WEB_ROOT_PATH` | kosong | sub-path, mis. `/dashboard` |
| `HM_WEB_BACKUP_ROOTS` | backup root `manager.conf`/runtime | allow-list root storage (dipisah `os.pathsep`) |
| `HM_WEB_UPLOAD_MAX_MB` | `512` | batas ukuran unggahan arsip |
| `HM_WEB_RESTORE_ROOT_PREFIX` | `/` di Unix, `<runtime>/restore-root` di Windows | prefix tujuan restore (lihat bagian restore) |

## 5. Provider mode dan API health

`GET /api/health` selalu mengekspos `provider_mode`, `system_provider_mode`,
`container_provider` (health), dan `server` (overview agregat `Server` berisi
status service web dan Docker). Jika Docker/systemd tidak tersedia, health
tetap 200 dengan status `available: false`/`unavailable`, bukan 500. Mode
`mock` harus eksplisit; `auto` di Unix memakai provider nyata dan tidak pernah
diam-diam beralih ke mock.

## 6. Keamanan

- Auth bearer token (`Authorization: Bearer ...` atau `X-Auth-Token`) untuk
  semua `/api/*` kecuali `/api/health` dan endpoint unduh bertiket.
- Header keamanan: CSP, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`. Tidak ada CORS; frontend same-origin.
- Tanpa `HM_WEB_AUTH_TOKEN`, API terbuka bagi siapa pun yang menjangkau port;
  cocok untuk LAN tepercaya, **tidak** untuk internet.
- Path file di-resolve dan dibatasi ke direktori terkelola/allow-list; tidak
  ada endpoint yang membaca file arbitrer.
- Isi `.env`/secret/konfigurasi sensitif tidak pernah ditampilkan di UI, API,
  atau report. Token Telegram disaring dari pesan error provider.

## 7. Backup dan restore

### Storage dan retensi

- Storage aktif harus berada di dalam `HM_WEB_BACKUP_ROOTS` (atau backup root
  dari `manager.conf`). Perubahan ditulis ke `config/manager.conf` bagian
  `[backup] backup_root`, mempertahankan komentar dan mode file.
- `keep_daily`, `keep_weekly`, `weekly_day` dapat diubah. Arsip di atas batas
  hanya ditandai `over_retention`; dashboard tidak menghapus otomatis. Engine
  backup yang ada tetap memangkas pada backup berikutnya.
- `./hm start` menambahkan path backup/compose yang dikonfigurasi ke
  `ReadWritePaths=` unit. Untuk path baru di luar itu, tambahkan ke unit (atau
  jalankan ulang `./hm start` setelah memperbarui `HM_WEB_BACKUP_ROOTS`).

### Unduh, unggah, hapus

- Unduh memakai tiket sekali pakai berumur 120 detik.
- Unggah hanya menerima `backup-*.tar.zst` dengan validasi ukuran, integritas
  zstd, struktur tar, path traversal, symlink/device, dan batas dekompresi.
  Arsip valid disimpan di `<storage-aktif>/daily` beserta sidecar `.sha256`.
  Nama yang sudah ada hanya ditimpa bila dikonfirmasi eksplisit.
- Hapus memerlukan konfirmasi nama dan ukuran; sidecar ikut dihapus; aksi
  dicatat di audit log runtime.

### Restore

1. Pratinjau membaca manifest dan menampilkan komponen (compose, env, Dockge,
   sources, Crafty, database), jumlah file, serta target yang sudah ada.
2. Validasi memeriksa integritas zstd/tar, struktur, path absolut, `..`,
   symlink, device, dan tujuan di luar `/home/server` (root logis arsip).
3. Backup pengaman dijalankan lebih dulu lewat dispatcher; jika gagal restore
   dibatalkan.
4. Ekstraksi bertahap ke staging runtime lalu diterapkan atomik per file.
   Tujuan sebenarnya = `restore_root_prefix` + komponen `/home/server` +
   path relatif dari manifest, sehingga di Windows development bisa diuji di
   bawah `<runtime>/restore-root` tanpa menyentuh drive sistem.
5. Database hanya dipulihkan jika dicentang terpisah.

Restore menimpa file tujuan; baca peringatan di UI dan pastikan backup
pengaman berhasil.

## 8. Scheduler

Timer yang dapat dikelola: `arch`, `docker`, `backup`, `report`. Jadwal
harian/mingguan divalidasi (`HH:MM`, nama hari) dengan timezone dari
`manager.conf` (`Asia/Jakarta` default). Perubahan ditulis sebagai drop-in
`~/.config/systemd/user/<unit>.d/50-dashboard.conf`, lalu daemon-reload dan
restart bila timer aktif. Di Windows/mock mode perubahan disimulasikan oleh
`MockSchedulerProvider` (state in-memory, `provider_mode: "mock"`).

## 9. API ringkas

| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/health` | status app, versi, mode provider, container, server overview |
| GET | `/api/system` | host, OS, kernel, CPU, RAM, disk, uptime |
| GET | `/api/system/history?range=1h\|6h\|24h` | riwayat CPU/RAM |
| GET | `/api/updates` | hasil checker Arch & Docker + incidents ternormalisasi |
| GET | `/api/backups` | arsip + verifikasi SHA256 + retensi |
| GET/POST | `/api/backups/storage` | storage aktif / ubah storage |
| POST | `/api/backups/retention` | ubah retensi (perlu `confirm`) |
| POST | `/api/backups/delete` | hapus arsip (perlu `confirm`, nama, ukuran) |
| POST | `/api/backups/{kind}/{name}/download-ticket` | tiket unduh sekali pakai |
| GET | `/api/backups/download?ticket=...` | streaming arsip |
| POST | `/api/backups/upload?filename=...` | unggah arsip tervalidasi |
| POST | `/api/backups/restore/preview` | pratinjau restore |
| POST | `/api/backups/restore` | mulai restore (perlu `confirm`) |
| GET | `/api/backups/restore/{job_id}/report` | report hasil restore |
| GET | `/api/logs` | log manager (kategori, level, query, limit, offset) |
| GET | `/api/scheduler` | status 4 timer |
| POST | `/api/scheduler/{key}/preview` | pratinjau jadwal |
| POST | `/api/scheduler/{key}/schedule` | simpan jadwal (perlu `confirm`) |
| POST | `/api/scheduler/{key}/toggle` | enable/disable timer (perlu `confirm`) |
| GET | `/api/settings` | konfigurasi aman tanpa secret |
| POST | `/api/actions/{check-arch,check-docker,check-all,backup}` | mulai aksi maintenance |
| GET | `/api/actions`, `/api/actions/{id}` | daftar/status job |

Aksi maintenance diserialisasi: satu job pada satu waktu (409 bila sibuk) dan
cooldown per jenis. Job restore memakai lock yang sama. Job yang gagal karena
platform (Windows/mock) tetap mengembalikan 202 lalu berstatus `failed` dengan
pesan jelas.

## 10. Troubleshooting

| Gejala | Penyebab / solusi |
|---|---|
| Halaman 503 "Frontend build not found" | Jalankan `npm run build` atau `./hm start` |
| `ModuleNotFoundError: fastapi` | Gunakan `.venv` root, bukan Python global |
| `/api/health` 503 `HM_WEB_PROVIDER_MODE` | Nilai harus `auto`, `real`, atau `mock` |
| Aksi maintenance gagal di Windows | Memang tidak didukung; jalankan di Arch Linux |
| Aksi 409 / 429 | Masih ada job berjalan / cooldown belum lewat |
| Unggah/hapus/restore gagal permission | Tambahkan path ke `ReadWritePaths=` (atau jalankan `./hm start`) |
| Restore berhenti di backup pengaman | Perbaiki penyebab gagal backup; restore sengaja dibatalkan |
| Unduh 404 | Tiket sudah dipakai/kedaluwarsa |
| Scheduler tidak berubah di Linux | Cek `systemctl --user cat <unit>.d/50-dashboard.conf` |
