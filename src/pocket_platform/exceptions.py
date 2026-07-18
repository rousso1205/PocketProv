"""Typed exceptions raised at platform module boundaries."""

from __future__ import annotations


class PocketPlatformError(Exception):
    """Base error for platform failures with scientific audit implications."""


class InputValidationError(PocketPlatformError):
    """Raised when user-provided inputs violate the job contract."""


class InvalidInputTypeError(InputValidationError):
    """Raised when an input file type or extension is unsupported."""


class InvalidFileSignatureError(InputValidationError):
    """Raised when file bytes do not match the declared scientific input type."""


class OversizedInputError(InputValidationError):
    """Raised when an input exceeds the configured size limit."""


class UnsafeFilenameError(InputValidationError):
    """Raised when a filename could escape or confuse the job workspace."""


class DuplicateArtifactIdError(PocketPlatformError):
    """Raised when an artifact ID is already present in a job manifest."""


class ArtifactWriteError(PocketPlatformError):
    """Raised when an auditable artifact cannot be written atomically."""


class MissingJobError(PocketPlatformError):
    """Raised when a requested job workspace does not exist."""


class ExternalToolError(PocketPlatformError):
    """Raised when an external scientific command or service fails."""


class SchemaValidationError(PocketPlatformError):
    """Raised when data cannot satisfy a schema-level scientific invariant."""


class AmbiguousMappingError(PocketPlatformError):
    """Raised when a caller requires a resolved mapping but ambiguity remains."""
