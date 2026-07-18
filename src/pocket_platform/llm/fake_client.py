"""Deterministic no-network LLM client for tests and offline development."""

from __future__ import annotations

from collections.abc import Iterable

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import ExhaustedFakeLLMResponseError
from pocket_platform.llm.base import LLMRequest, LLMResponse


class FakeLLMClient:
    """Return queued responses in order without any provider-specific behavior."""

    def __init__(
        self,
        responses: Iterable[str],
        *,
        settings: LLMSettings | None = None,
    ) -> None:
        self.settings = settings or LLMSettings(provider_name="fake", model_name="fake-model")
        self._responses = list(responses)
        self._index = 0

    @property
    def model_name(self) -> str:
        """Configured fake model name."""

        return self.settings.model_name

    @property
    def endpoint(self) -> str:
        """Fake endpoint identifier."""

        return self.settings.base_url or "fake://local"

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Return the next queued response or raise when exhausted."""

        if self._index >= len(self._responses):
            raise ExhaustedFakeLLMResponseError("fake LLM response queue is exhausted")

        response_index = self._index
        raw_text = self._responses[self._index]
        self._index += 1
        model_name = request.model_name or self.settings.model_name
        endpoint = request.endpoint or self.endpoint
        return LLMResponse(
            raw_text=raw_text,
            model_name=model_name,
            endpoint=endpoint,
            provider_name=self.settings.provider_name,
            request_metadata={
                **request.request_metadata,
                "json_response_mode": _json_mode(request, self.settings),
            },
            response_metadata={
                "fake_response_index": response_index,
                "provider": "fake",
            },
        )


def _json_mode(request: LLMRequest, settings: LLMSettings) -> bool:
    return (
        request.json_response_mode
        if request.json_response_mode is not None
        else settings.json_response_mode
    )
