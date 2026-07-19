"""Ollama-compatible local LLM client."""

from __future__ import annotations

import json
from typing import Any, Protocol, cast

import httpx

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import (
    LLMConnectionError,
    LLMResponseError,
    LLMServiceUnavailableError,
    LLMTimeoutError,
    MalformedLLMResponseError,
)
from pocket_platform.llm.base import LLMRequest, LLMResponse

OLLAMA_GENERATE_PATH = "/api/generate"
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}


class HttpClient(Protocol):
    """Subset of httpx clients used by the Ollama client."""

    def post(
        self,
        url: str,
        *,
        json: dict[str, Any],
        timeout: httpx.Timeout,
    ) -> httpx.Response:
        """Post a JSON generation request to Ollama."""


class OllamaClient:
    """Client for Ollama-compatible local generation endpoints."""

    def __init__(
        self,
        settings: LLMSettings,
        *,
        http_client: HttpClient | None = None,
    ) -> None:
        self.settings = settings
        self.http_client = http_client or httpx.Client()

    @property
    def model_name(self) -> str:
        """Configured Ollama model name."""

        return self.settings.model_name

    @property
    def endpoint(self) -> str:
        """Configured Ollama generate endpoint."""

        return _join_url(self.settings.base_url or "http://localhost:11434", OLLAMA_GENERATE_PATH)

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate text with Ollama without logging or persisting prompt text."""

        endpoint = request.endpoint or self.endpoint
        model_name = request.model_name or self.settings.model_name
        json_mode = _json_mode(request, self.settings)
        payload: dict[str, Any] = {
            "model": model_name,
            "prompt": request.prompt,
            "stream": False,
        }
        if json_mode:
            payload["think"] = False
            payload["format"] = request.response_json_schema or "json"

        timeout = httpx.Timeout(
            connect=self.settings.timeout_seconds,
            read=request.timeout_seconds or self.settings.timeout_seconds,
            write=self.settings.timeout_seconds,
            pool=self.settings.timeout_seconds,
        )
        retry_count = (
            request.retry_count
            if request.retry_count is not None
            else self.settings.retry_count
        )
        response = self._post_with_retries(endpoint, payload, timeout, retry_count)
        response_data = _parse_response_json(response)
        raw_text = response_data.get("response")
        if not isinstance(raw_text, str):
            raise MalformedLLMResponseError("Ollama response is missing string field 'response'")
        if json_mode:
            _reject_empty_structured_response(raw_text, request.response_json_schema)

        return LLMResponse(
            raw_text=raw_text,
            model_name=model_name,
            endpoint=endpoint,
            provider_name=self.settings.provider_name,
            request_metadata={
                **request.request_metadata,
                "json_response_mode": json_mode,
            },
            response_metadata={
                "status_code": response.status_code,
                "done": response_data.get("done"),
                "total_duration": response_data.get("total_duration"),
                "load_duration": response_data.get("load_duration"),
                "eval_count": response_data.get("eval_count"),
            },
        )

    def _post_with_retries(
        self,
        endpoint: str,
        payload: dict[str, Any],
        timeout: httpx.Timeout,
        retry_count: int,
    ) -> httpx.Response:
        attempts = retry_count + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                response = self.http_client.post(endpoint, json=payload, timeout=timeout)
            except httpx.TimeoutException as error:
                last_error = error
                continue
            except httpx.ConnectError as error:
                last_error = error
                continue
            except httpx.RequestError as error:
                last_error = error
                continue

            if 200 <= response.status_code < 300:
                return response
            if response.status_code in RETRIABLE_STATUS_CODES and attempt < attempts - 1:
                continue
            raise LLMResponseError(f"LLM provider returned HTTP status {response.status_code}")

        if isinstance(last_error, httpx.TimeoutException):
            raise LLMTimeoutError("LLM request timed out") from last_error
        if isinstance(last_error, httpx.ConnectError):
            raise LLMConnectionError("failed to connect to LLM service") from last_error
        if last_error is not None:
            raise LLMServiceUnavailableError("LLM service request failed") from last_error
        raise LLMServiceUnavailableError("LLM service request was not attempted")


def _parse_response_json(response: httpx.Response) -> dict[str, Any]:
    try:
        parsed = response.json()
    except ValueError as error:
        raise MalformedLLMResponseError("LLM provider response is not valid JSON") from error
    if not isinstance(parsed, dict):
        raise MalformedLLMResponseError("LLM provider response JSON must be an object")
    return cast(dict[str, Any], parsed)


def _reject_empty_structured_response(
    raw_text: str,
    response_json_schema: dict[str, Any] | None,
) -> None:
    if not _schema_requires_fields(response_json_schema):
        return
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return
    if isinstance(parsed, dict) and not parsed:
        raise MalformedLLMResponseError("Ollama returned an empty JSON object")


def _schema_requires_fields(response_json_schema: dict[str, Any] | None) -> bool:
    if response_json_schema is None:
        return False
    required = response_json_schema.get("required")
    return isinstance(required, list) and len(required) > 0


def _json_mode(request: LLMRequest, settings: LLMSettings) -> bool:
    return (
        request.json_response_mode
        if request.json_response_mode is not None
        else settings.json_response_mode
    )


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"
