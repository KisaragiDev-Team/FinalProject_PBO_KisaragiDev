# OOP Design

Dokumen ini memetakan konsep PBO ke kode nyata di `web/backend/app`.

## Class dan Object

Domain model berada di `domain/models.py` dan tidak bergantung pada FastAPI
atau subprocess:

- `SystemMetrics` — snapshot metrik immutable dengan validasi dan persentase.
- `ServiceStatus` — status satu service/unit.
- `Server` — aggregate host dengan beberapa `ServiceStatus`.
- `UpdateCheckResult` — hasil pemeriksaan update yang sudah dinormalisasi.
- `Incident` — temuan kegagalan dari hasil pemeriksaan (`from_check_result`).
- `BackupArchive` — metadata arsip backup tervalidasi.
- `BackupJob` — lifecycle job dengan transisi status terjaga.
- `Notification` — pesan notifikasi dengan status terkirim.
- Enum `HealthStatus`, `JobStatus`, `Severity`, `NotificationChannel`.

Provider, repository, service, dan route dibuat sebagai object dengan
tanggung jawab masing-masing; tidak ada fungsi global yang menulis SQL atau
memanggil `/proc` dari route.

## Encapsulation

- `SystemMetrics`, `ServiceStatus`, `UpdateCheckResult`, `Incident`,
  `BackupArchive`, dan `Notification` memakai `@dataclass(frozen=True)` dan
  validasi di `__post_init__`; `UpdateCheckResult.details` dibungkus
  `MappingProxyType` sehingga caller tidak dapat memutasi state internal.
- `Server` menyimpan `_services` internal; `services` mengembalikan tuple
  read-only dan satu-satunya cara menambah service adalah `add_service()`
  yang menolak duplikat.
- `BackupJob` menyimpan `_status` internal; `start()` hanya untuk `QUEUED`,
  `finish()` hanya untuk `RUNNING`, dan status terminal tidak bisa diubah lagi.
- `NotificationManager` menyimpan channel internal; `channels`,
  `channel_names`, dan `last_errors` diekspos read-only (tuple).
- `MetricsStore` menyembunyikan provider dan repository di balik konstruktor
  serta mengekspos operasi aplikasi (`sample_once`, `latest`, `series`).

## Inheritance

Semua kontrak platform adalah `ABC` dengan `@abstractmethod` di
`domain/interfaces.py`:

- `BaseSystemProvider` → `ArchSystemProvider`, `WindowsSystemProvider`, `MockSystemProvider`
- `BasePackageManagerProvider` → `ArchPacmanProvider`, `WindowsPackageManagerProvider`, `MockPackageManagerProvider`
- `BaseContainerProvider` → `RealDockerProvider`, `MockDockerProvider`
- `BaseServiceManagerProvider` → `SystemdServiceProvider`, `MockServiceProvider`
- `BaseSchedulerProvider` → `SystemdSchedulerProvider`, `MockSchedulerProvider`
- `BaseNotificationProvider` → `TelegramNotificationProvider`, `ConsoleNotificationProvider`

Exception juga memakai inheritance: semua error aplikasi turunan
`HomelabManagerError` di `core/exceptions.py`.

## Polymorphism

Service memanggil interface yang sama tanpa mengetahui implementasinya:

```python
service = MonitoringService(system_provider(), container_provider(), service_provider())
overview = service.server_overview()
```

`MonitoringService` menerima provider apa pun yang memenuhi kontrak; pada test
provider gagal (raising `ProviderUnavailableError`) diperlakukan sama seperti
provider nyata yang tidak tersedia. `NotificationManager.broadcast()` memanggil
`send()` pada semua channel tanpa peduli Telegram, console, atau fake test.
`MetricsStore` bekerja sama dengan provider mock maupun provider platform.

## Abstraction

`ABC`/`abstractmethod` memisahkan domain logic dari OS, container, service
manager, scheduler, dan notifikasi. `infrastructure/providers/factory.py`
adalah satu-satunya tempat pemilihan implementasi berdasarkan platform dan
`HM_WEB_PROVIDER_MODE` (`auto`, `real`, `mock`); nilai tidak valid menaikkan
`ConfigurationError`, bukan diam-diam memakai mock.

## Composition / Aggregation

- `Server` adalah aggregate `ServiceStatus`; `MonitoringService.server()`
  menyusunnya dari status web service dan container.
- `MonitoringService` memiliki (`composition`) provider system, container, dan
  service manager yang di-inject; `get_monitoring_service()` merakit object
  dari factory.
- `MetricsStore` memiliki `MetricsRepository` dan `BaseSystemProvider`; thread
  sampler hanya memanggil `sample_once()`.
- `NotificationManager` memiliki kumpulan `BaseNotificationProvider`.
- `BackupArchive` dipakai oleh `services/backups.py` saat mengumpulkan arsip;
  `Incident` dan `UpdateCheckResult` dipakai `services/updates.py`.

## Exception Handling

Custom exceptions di `core/exceptions.py`:

- `HomelabManagerError` (base)
- `ConfigurationError`, `ProviderUnavailableError`, `NotificationError`
- `SchedulerError`, `ResourceNotFoundError`, `AuthorizationError`
- `BackupError`, `RestoreError`, `PersistenceError`

Contoh penanganan nyata:

- `RealDockerProvider` dan provider systemd menaikkan
  `ProviderUnavailableError`; `MonitoringService` menangkapnya dan
  mengembalikan status `available: false`/`HealthStatus.UNAVAILABLE` sehingga
  `/api/health` tidak 500 ketika Docker atau user bus tidak ada.
- `MetricsRepository` membungkus error SQLite menjadi `PersistenceError`;
  `MetricsStore` menanganinya dan mengembalikan `None`/`False`.
- `TelegramNotificationProvider` menyaring token dari pesan error
  (`NotificationError`), dan `NotificationManager` mencatat kegagalan per
  channel tanpa menghentikan channel lain.
- `SchedulerService` mengubah `SchedulerError` dari provider menjadi
  `ValueError` yang dipetakan API ke HTTP 400.
- `main.py` memetakan exception domain ke status HTTP (404/403/503/500).
- `runner.py` menolak aksi maintenance secara eksplisit di Windows/mock mode
  dan tetap membungkus kegagalan job agar server tidak crash.

## Persistence

`MetricsRepository` di `infrastructure/database/metrics_repository.py` adalah
repository SQLite: inisialisasi schema, `replace_sample`, `latest`, `series`,
`prune`, `count`, dan koneksi ditutup lewat context manager. Semua akses SQL
berada di kelas ini; `MetricsStore` dan API tidak menulis SQL ad hoc.
