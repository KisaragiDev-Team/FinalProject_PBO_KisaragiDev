"""Domain exceptions with safe, user-facing messages."""


class HomelabManagerError(Exception):
    """Base exception for application-level failures."""


class ConfigurationError(HomelabManagerError):
    """Configuration is missing or invalid."""


class ProviderUnavailableError(HomelabManagerError):
    """A platform provider cannot be reached in the current environment."""


class ResourceNotFoundError(HomelabManagerError):
    """Requested resource does not exist."""


class BackupError(HomelabManagerError):
    """Backup creation or verification failed."""


class RestoreError(HomelabManagerError):
    """Restore validation or apply failed."""


class AuthorizationError(HomelabManagerError):
    """Operation is not authorized."""
