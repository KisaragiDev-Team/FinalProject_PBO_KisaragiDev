"""Domain exceptions with safe, user-facing messages.

Services and providers raise these instead of leaking implementation details
or swallowing errors with bare ``except Exception: pass`` blocks.
"""


class HomelabManagerError(Exception):
    """Base exception for application-level failures."""


class ConfigurationError(HomelabManagerError):
    """Configuration is missing or invalid."""


class ProviderUnavailableError(HomelabManagerError):
    """A platform provider cannot be reached in the current environment."""


class NotificationError(HomelabManagerError):
    """A notification channel failed to deliver a message."""


class SchedulerError(HomelabManagerError):
    """Scheduler provider could not read or modify a timer."""


class ResourceNotFoundError(HomelabManagerError):
    """Requested resource does not exist."""


class BackupError(HomelabManagerError):
    """Backup creation or verification failed."""


class RestoreError(HomelabManagerError):
    """Restore validation or apply failed."""


class AuthorizationError(HomelabManagerError):
    """Operation is not authorized."""


class PersistenceError(HomelabManagerError):
    """SQLite persistence operation failed."""
