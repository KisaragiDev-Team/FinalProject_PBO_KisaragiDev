# Deployment Arch Linux

## Tujuan

Homelab Manager berjalan secara native sebagai FastAPI/Uvicorn dengan frontend React production. Docker digunakan hanya untuk fitur monitor/manage objek Docker; Docker Compose tidak digunakan untuk deployment aplikasi.

## Persyaratan

- Arch Linux
- Python 3.11+
- Node.js dan npm untuk build frontend
- systemd user session
- Docker CLI/daemon hanya jika pemeriksaan Docker real diperlukan
- `tar`, `zstd`, dan `pacman` sesuai fitur yang digunakan

## Instalasi awal

```bash
cd /path/to/homelab-manager
cp config/manager.conf.example config/manager.conf
cp config/telegram.env.example config/telegram.env
cp web/config/web.env.example web/config/web.env
chmod 600 config/manager.conf config/telegram.env web/config/web.env
./hm start
```

Tidak ada path `/home/server` yang wajib. Lokasi ditentukan dari lokasi executable `hm`.

## Dua command operasional

```bash
./hm start
./hm stop
```

`start` secara otomatis:

1. membuat atau memperbarui konfigurasi lokal tanpa menimpa file yang ada;
2. membuat `.venv` dan memasang dependency backend;
3. memasang dependency frontend dan membangun `dist/`;
4. membuat unit systemd user dinamis pada lokasi repository;
5. menjalankan atau mengaktifkan unit; dan
6. menampilkan status serta URL dashboard.

`stop` hanya menghentikan user service. Database, backup, state, dan konfigurasi tidak dihapus.

## Linger dan reboot

User service membutuhkan user systemd session. Setelah sesi SSH ditutup, aktifkan linger:

```bash
loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger
```

Untuk menjaga start otomatis setelah reboot, `hm start` menjalankan `systemctl --user enable` pada service. Membuat linger sendiri tetap memerlukan permission administrator dan karena itu bukan dijalankan sebagai seluruh aplikasi root.

## Runtime files

- Source: repository
- Konfigurasi: `config/` dan `web/config/`
- State: `state/`
- Backup: `backups/` atau lokasi aktif yang dikonfigurasi
- Database metrics: `web/data/metrics.sqlite`
- Restore staging: `web/data/restore/`
- Log: `logs/` dan journal systemd

Jangan menyimpan database runtime di folder source yang akan diganti seluruhnya saat update. Sebelum deployment baru, backup file konfigurasi dan runtime directories.

## Privilege

Jalankan aplikasi sebagai user biasa. Hanya jalankan `loginctl enable-linger` atau perubahan mount/permission sebagai operasi administrator. Jangan menjalankan Uvicorn sebagai root.

## Troubleshooting

```bash
./hm status
systemctl --user status homelab-manager-web.service
journalctl --user -u homelab-manager-web.service -n 100 --no-pager
systemctl --user is-active homelab-manager-web.service
```

Jika unit lama dari lokasi sebelumnya masih terpasang, jalankan `./hm start`; unit akan ditulis ulang ke lokasi repository baru dengan daemon-reload.
