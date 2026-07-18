import pytest

from pocket_platform.exceptions import ExhaustedFakeLLMResponseError
from pocket_platform.llm.base import LLMRequest
from pocket_platform.llm.fake_client import FakeLLMClient


def test_fake_client_returns_deterministic_queue() -> None:
    client = FakeLLMClient(["first", "second"])

    first = client.generate(LLMRequest(prompt="prompt one", request_metadata={"job": "a"}))
    second = client.generate(LLMRequest(prompt="prompt two"))

    assert first.raw_text == "first"
    assert second.raw_text == "second"
    assert first.response_metadata["fake_response_index"] == 0
    assert second.response_metadata["fake_response_index"] == 1
    assert first.request_metadata["job"] == "a"


def test_fake_client_exhaustion_raises_typed_error() -> None:
    client = FakeLLMClient(["only"])

    client.generate(LLMRequest(prompt="prompt"))

    with pytest.raises(ExhaustedFakeLLMResponseError):
        client.generate(LLMRequest(prompt="another prompt"))
