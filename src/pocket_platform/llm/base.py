"""Provider-independent LLM request and response contracts."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class LLMRequest(BaseModel):
    """Provider-neutral text generation request.

    This model carries prompts for later workflow modules but does not define
    biological prompts or perform scientific interpretation.
    """

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, repr=False)
    model_name: str | None = None
    endpoint: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0)
    retry_count: int | None = Field(default=None, ge=0)
    json_response_mode: bool | None = None
    response_json_schema: dict[str, Any] | None = Field(default=None)
    request_metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Provider-neutral text generation response with auditable metadata."""

    raw_text: str
    model_name: str
    endpoint: str
    provider_name: str
    request_metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    response_metadata: dict[str, Any] = Field(default_factory=dict)


class LLMClient(Protocol):
    """Replaceable LLM client interface for later scientific workflow modules."""

    @property
    def model_name(self) -> str:
        """Configured provider model name."""
        ...

    @property
    def endpoint(self) -> str:
        """Provider endpoint URL or local endpoint identifier."""
        ...

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Return raw provider text and metadata without persisting prompt/response text."""
        ...
