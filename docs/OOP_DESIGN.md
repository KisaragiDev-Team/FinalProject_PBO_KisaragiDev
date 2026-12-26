# OOP Design

## Class and Object

Domain models berada pada `web/backend/app/domain/models.py`:

- `Server`
- `SystemMetrics`
- `ServiceStatus`
- `UpdateCheckResult`
- `BackupArchive`

Object tersebut tidak bergantung pada FastAPI atau subprocess. State dan validasi dimiliki object yang sesuai tanggung jawabnya.

## Encapsulation

- `SystemMetrics` menggunakan `@dataclass(frozen=True)` untuk snapshot yang tidak dapat diubah setelah dibuat.
- `Server` memiliki list `services` internal dan method `add_service()` untuk mengubah agregasi service secara terkendali.
- `Server.__post_init__()` memvalidasi nama dan `SystemMetrics.__post_init__()` menolak nilai negatif.
- `BackupArchive` memvalidasi kind dan ukuran.

## Inheritance

Implementasi provider berasal dari abstract bases pada `domain/interfaces.py`:

- `BaseSystemProvider`: `ArchSystemProvider`, `WindowsSystemProvider`
- `BaseContainerProvider`: `RealDockerProvider`, `MockDockerProvider`
- `BaseServiceManagerProvider`: `SystemdServiceProvider`, `MockServiceProvider`
- `BaseNotificationProvider` tersedia untuk channel Telegram/Console yang dapat ditambahkan pada manager existing.

## Polymorphism

Business logic memanggil interface yang sama:

```python
providers = [ArchSystemProvider(), WindowsSystemProvider()]
for provider in providers:
    metrics = provider.get_metrics()
```

Docker, systemd, dan mock memakai method yang sama dari interface masing-masing. Factory memilih implementation tanpa mengubah caller.

## Abstraction

`ABC` dan `abstractmethod` dipakai untuk memisahkan domain logic dari OS/container/service. Factory berada pada `infrastructure/providers/factory.py` dan hanya menentukan implementation berdasarkan platform atau `HM_WEB_PROVIDER_MODE`.

## Composition / Aggregation

- `Server` aggregate beberapa `ServiceStatus`.
- `MonitoringService` dapat menggabungkan system, container, dan metrics provider melalui DI.
- `MetricsStore` memiliki `MetricsRepository` untuk persistence, menjaga sampler tidak menangani SQL secara langsung.

## Exception Handling

Custom exceptions berada pada `core/exceptions.py`:

- `ProviderUnavailableError`
- `BackupError`
- `RestoreError`
- `ConfigurationError`
- `ResourceNotFoundError`
- `AuthorizationError`

Exception tidak menggunakan `except Exception: pass`; caller menangani kegagalan dengan pesan aman.

## Persistence

`MetricsRepository` pada `infrastructure/database/metrics_repository.py` menyimpan structured data melalui SQLite. Repository menginisialisasi schema, menulis sample, pruning, latest, dan series. Domain model dan API tidak menulis SQL ad hoc.
