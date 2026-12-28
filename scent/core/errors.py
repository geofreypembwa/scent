"""Shared exception types for Scent."""


class ScentError(Exception):
    """Base class for expected Scent failures."""


class StorageError(ScentError):
    """Raised when Scent cannot safely read or write its own state files."""


class ValidationError(ScentError, ValueError):
    """Raised when a requested value or profile is not valid."""


class UnknownControlError(ScentError, KeyError):
    """Raised when a control id is not registered."""


class SettingsUnavailableError(ScentError):
    """Raised when a GSettings schema or key is not available."""


class InvalidSettingError(ValidationError):
    """Raised when a setting value fails type or range validation."""


class SettingWriteError(ScentError):
    """Raised when GSettings rejects or fails to persist a value."""


class CssError(ScentError):
    """Raised when the managed stylesheet cannot be safely modified."""


class CssMarkerError(CssError):
    """Raised when managed stylesheet markers are malformed."""


class LayoutError(ScentError, ValueError):
    """Raised when a window button layout cannot be parsed."""


class TransactionError(ScentError):
    """Raised when a transaction or rollback cannot be completed safely."""


class RecoveryError(TransactionError):
    """Raised when an interrupted transaction cannot be recovered."""


class AssetError(ScentError):
    """Raised when an asset download, hash check, or file tree is unsafe."""


class ScentPausedError(ScentError):
    """Raised when a change is requested while Scent is paused."""
