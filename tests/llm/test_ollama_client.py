import logging

import httpx
import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import (
    LLMConnectionError,
    LLMResponseError,
    LLMTimeoutError,
    MalformedLLMResponseError,
)
from pocket_platform.llm.base import LLMRequest
from pocket_platform.llm.ollama_client import OllamaClient


def settings(*, retry_count: int = 0, json_response_mode: bool = False) -> LLMSettings:
    return LLMSettings(
        provider_name="ollama",
        base_url="http://ollama.test",
        model_name="llama3.1",
        timeout_seconds=0.1,
        retry_count=retry_count,
        json_response_mode=json_response_mode,
    )


def test_successful_ollama_response() -> None:
    captured_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(_request_json(request))
        return httpx.Response(
            200,
            json={"response": "raw result", "done": True, "eval_count": 7},
        )

    client = OllamaClient(
        settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    response = client.generate(LLMRequest(prompt="short prompt", request_metadata={"paper": "p1"}))

    assert response.raw_text == "raw result"
    assert response.model_name == "llama3.1"
    assert response.endpoint == "http://ollama.test/api/generate"
    assert response.response_metadata["eval_count"] == 7
    assert captured_payloads[0]["model"] == "llama3.1"
    assert captured_payloads[0]["stream"] is False


def test_json_mode_request() -> None:
    captured_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(_request_json(request))
        return httpx.Response(200, json={"response": "{}", "done": True})

    client = OllamaClient(
        settings(json_response_mode=True),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    response = client.generate(LLMRequest(prompt="return json"))

    assert captured_payloads[0]["format"] == "json"
    assert response.request_metadata["json_response_mode"] is True


def test_timeout_raises_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = OllamaClient(
        settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(LLMTimeoutError):
        client.generate(LLMRequest(prompt="prompt"))


def test_connection_failure_raises_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client = OllamaClient(
        settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(LLMConnectionError):
        client.generate(LLMRequest(prompt="prompt"))


def test_retriable_server_error_is_retried() -> None:
    status_codes = [503, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        status_code = status_codes.pop(0)
        if status_code == 200:
            return httpx.Response(200, json={"response": "ok"})
        return httpx.Response(status_code, json={"error": "temporary"})

    client = OllamaClient(
        settings(retry_count=1),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    response = client.generate(LLMRequest(prompt="prompt"))

    assert response.raw_text == "ok"
    assert status_codes == []


def test_non_retriable_client_error_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": "bad request"})

    client = OllamaClient(
        settings(retry_count=3),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(LLMResponseError):
        client.generate(LLMRequest(prompt="prompt"))
    assert calls == 1


def test_malformed_response_is_rejected() -> None:
    client = OllamaClient(
        settings(),
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"done": True}))
        ),
    )

    with pytest.raises(MalformedLLMResponseError):
        client.generate(LLMRequest(prompt="prompt"))


def test_full_prompt_is_not_leaked_to_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_prompt = "FULL ARTICLE TEXT Lys85 C-4' A:LYS85 DO NOT LOG"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"response": "ok"})

    client = OllamaClient(
        settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with caplog.at_level(logging.DEBUG):
        client.generate(LLMRequest(prompt=secret_prompt))

    assert secret_prompt not in caplog.text


def _request_json(request: httpx.Request) -> dict[str, object]:
    return request.read() and httpx.Response(200, content=request.content).json()
