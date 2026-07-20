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


class FpocketExecutionError(ExternalToolError):
    """Raised when Fpocket execution or expected raw output fails."""


class FpocketExecutableUnavailableError(FpocketExecutionError):
    """Raised when the configured Fpocket executable cannot be started."""


class FpocketTimeoutError(FpocketExecutionError):
    """Raised when Fpocket exceeds its configured timeout."""


class FpocketNonZeroExitError(FpocketExecutionError):
    """Raised when Fpocket returns a non-zero exit status."""


class FpocketInvalidInputError(FpocketExecutionError):
    """Raised when Fpocket receives an unsupported or unresolved input artifact."""


class FpocketMissingOutputError(FpocketExecutionError):
    """Raised when Fpocket does not produce expected output files."""


class MalformedFpocketOutputError(FpocketExecutionError):
    """Raised when Fpocket output files cannot be parsed into scientific records."""


class DockerFpocketError(FpocketExecutionError):
    """Raised when Docker-backed Fpocket execution fails before parsing."""


class DockerCliUnavailableError(DockerFpocketError):
    """Raised when the configured Docker CLI cannot be started."""


class DockerDaemonUnavailableError(DockerFpocketError):
    """Raised when Docker is installed but the daemon is not reachable."""


class DockerImageUnavailableError(DockerFpocketError):
    """Raised when the configured Fpocket Docker image is not available locally."""


class DockerFpocketInvalidConfigurationError(DockerFpocketError):
    """Raised when Docker Fpocket settings are internally inconsistent."""


class DockerFpocketStagingError(DockerFpocketError):
    """Raised when a manifest-backed PDB cannot be staged for Docker execution."""


class DockerFpocketTimeoutError(DockerFpocketError):
    """Raised when Docker-backed Fpocket exceeds the configured timeout."""


class DockerFpocketNonZeroExitError(DockerFpocketError):
    """Raised when the Fpocket container exits with a non-zero status."""


class DockerFpocketMissingOutputError(DockerFpocketError):
    """Raised when Docker-backed Fpocket does not produce expected raw output."""


class GrobidServiceUnavailableError(ExternalToolError):
    """Raised when the configured GROBID service cannot process requests."""


class GrobidTimeoutError(ExternalToolError):
    """Raised when a GROBID request exceeds configured timeouts."""


class GrobidConnectionError(ExternalToolError):
    """Raised when the GROBID service connection cannot be established."""


class GrobidResponseError(ExternalToolError):
    """Raised when GROBID returns a non-success response."""


class InvalidGrobidResponseError(ExternalToolError):
    """Raised when GROBID returns content that is not valid TEI XML."""


class MalformedTeiXmlError(InvalidGrobidResponseError):
    """Raised when TEI XML cannot be parsed."""


class NonTeiXmlError(InvalidGrobidResponseError):
    """Raised when XML content is not a TEI document."""


class LLMServiceUnavailableError(ExternalToolError):
    """Raised when the configured LLM service cannot process requests."""


class LLMTimeoutError(ExternalToolError):
    """Raised when an LLM request exceeds configured timeouts."""


class LLMConnectionError(ExternalToolError):
    """Raised when the LLM service connection cannot be established."""


class LLMResponseError(ExternalToolError):
    """Raised when an LLM provider returns a non-success response."""


class MalformedLLMResponseError(ExternalToolError):
    """Raised when an LLM provider response does not match the client contract."""


class ExhaustedFakeLLMResponseError(ExternalToolError):
    """Raised when the deterministic fake LLM response queue is empty."""


class SchemaValidationError(PocketPlatformError):
    """Raised when data cannot satisfy a schema-level scientific invariant."""


class AmbiguousMappingError(PocketPlatformError):
    """Raised when a caller requires a resolved mapping but ambiguity remains."""
