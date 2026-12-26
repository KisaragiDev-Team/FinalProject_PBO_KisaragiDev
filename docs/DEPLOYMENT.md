# Deployment Arch Linux

## Tujuan

Homelab Manager berjalan native sebagai FastAPI/Uvicorn dengan frontend React
production. Docker hanya dipakai sebagai objek yang dipantau/dikelola fitur
Docker; aplikasi tidak memakai Docker Compose dan tidak memerlukan path
`/home/server/homelab-manager`.

## Persyaratan

- Arch Linux dengan systemd user session
- Python 3.11+ (Python dengan `compression.zstd` atau paket `zstandard` dari requirements)
- Node.js dan npm untuk build frontend
- `bash`, `python3`, `systemctl` user
- Docker CLI/daemon hanya bila memakai provider Docker nyata
- `pacman`, `tar`, `zstd` sesuai fitur maintenance legacy yang dipakai

## Instalasi dan operasional

```bash
cd /lokasi/repo/homelab-manager
./hm start
./hm status
./hm stop
```

`hm` dapat dijalankan dari lokasi repo mana pun; semua path diturunkan dari
lokasi executable.

## Yang dilakukan `./hm start`

1. Membuat `config/manager.conf` dari template hanya jika belum ada. Untuk file
   yang baru dibuat ini, `state_file`, `log_file`, dan `backup_root` diisi path
   absolut di runtime dir. Config yang sudah ada **tidak diubah sama sekali**.
   `config/telegram.env` juga hanya disalin bila belum ada.
2. Membuat `web/config/web.env` dari `web.env.example` hanya jika belum ada
   (mode 600). Template sekarang portabel: nilai kosong berarti default
   (frontend `web/frontend/dist`, backup root dari `manager.conf`/runtime).
   File yang sudah ada tidak ditimpa.
3. Membuat `.venv` di root repo bila belum ada, lalu memasang
   `web/backend/requirements.txt` hanya bila fingerprint requirements berubah
   (marker `.venv/.hm-requirements.sha256`).
4. Memasang dependency frontend bila `node_modules` belum ada dan menjalankan
   `npm run build` hanya bila `dist/index.html` belum ada atau source lebih baru
   dari build.
5. Menghasilkan unit systemd user dinamis
   `~/.config/systemd/user/homelab-manager-web.service` berisi path absolut
   repo, `.venv`, runtime dir, `EnvironmentFile`, `Restart=on-failure`,
   `TimeoutStopSec=15`, hardening, serta `ReadWritePaths` untuk runtime dir,
   lokasi legacy yang relevan, allowed backup roots, dan compose roots (path
   yang belum ada diberi prefix `-` agar diabaikan systemd).
6. Menjalankan `daemon-reload` dan `enable` untuk unit.
7. Mencoba `loginctl enable-linger "$USER"` bila linger belum aktif; jika gagal
   (mis. butuh policy admin) `hm` hanya menampilkan peringatan dan perintah
   manual.
8. Jika unit sudah aktif, `hm` melaporkan sudah berjalan dan **tidak** membuat
   instance kedua. Jika belum, unit dijalankan.
9. Menampilkan status singkat, URL dashboard (`http://127.0.0.1:<port>/`),
   lokasi runtime, dan perintah journalctl.

`hm stop` menghentikan unit, menjalankan `reset-failed`, memverifikasi unit
tidak aktif, dan tidak menghapus database, backup, state, maupun konfigurasi.
Jika sudah berhenti, `hm stop` memberitahukan hal itu.

## Runtime files

Default runtime dir:

```text
${XDG_DATA_HOME:-$HOME/.local/share}/homelab-manager
```

Dapat diganti dengan `HM_WEB_RUNTIME_DIR` (dan `HM_MANAGER_RUNTIME_DIR`).
Penempatan data:

- State: `<runtime>/state/state.json` (dibaca juga oleh engine maintenance)
- Log maintenance: `<runtime>/logs/manager.log`
- Backup default: `<runtime>/backups/`
- Metrics SQLite: `<runtime>/data/metrics.sqlite`
- Audit: `<runtime>/data/audit.log`
- Restore staging: `<runtime>/data/restore/`

Kompatibilitas data lama: jika lokasi legacy di dalam repo (`state/`,
`logs/`, `backups/`, `web/data/`, `web/logs/`) sudah ada dan salinan runtime
belum ada, path legacy tetap dipakai sehingga data pengguna lama tidak hilang.
Logika yang sama diterapkan di `web/backend/app/config.py` dan
`scripts/lib/common.py`.

## Konfigurasi

`.env`/rahasia tidak pernah di-commit. File lokal yang diabaikan git:
`config/manager.conf`, `config/telegram.env`, `web/config/web.env`. Salin dari
`*.example` bila memasang manual. `web.env.example` tidak lagi memuat path
`/home/server`.

## Linger dan reboot

User service membutuhkan systemd user session. Untuk tetap berjalan setelah
logout/reboot, linger harus aktif:

```bash
loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger
```

`./hm start` mencoba mengaktifkannya otomatis dan memberi peringatan jelas
bila tidak berizin. `hm` tidak berjalan sebagai root dan tidak mengubah
permission/mount sistem.

## Privilege

Jalankan sebagai user biasa. Hanya operasi administrator (linger, mount,
permission storage) yang dijalankan terpisah oleh administrator.

## Troubleshooting

```bash
./hm status
systemctl --user status homelab-manager-web.service
journalctl --user -u homelab-manager-web.service -n 100 --no-pager
systemctl --user is-active homelab-manager-web.service
```

Jika `systemd user manager is not available`, pastikan login melalui sesi
systemd atau aktifkan linger. Jika unit lama dari lokasi repo sebelumnya masih
terpasang, jalankan `./hm start` dari lokasi baru; unit ditulis ulang dengan
path baru dan `daemon-reload`.

## Catatan verifikasi

Pada lingkungan pengembangan Windows, syntax `hm` diperiksa dengan `bash -n`
dan blok Python di dalamnya dikompilasi; eksekusi `systemctl --user` nyata
belum diuji di Arch Linux pada sesi ini. Lihat `docs/TESTING.md` untuk rincian
hasil yang benar-benar dijalankan.
