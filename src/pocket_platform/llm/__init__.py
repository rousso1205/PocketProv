"""Replaceable local LLM client abstractions."""

from pocket_platform.llm.base import LLMClient, LLMRequest, LLMResponse
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.llm.ollama_client import OllamaClient

__all__ = [
    "FakeLLMClient",
    "LLMClient",
    "LLMRequest",
    "LLMResponse",
    "OllamaClient",
]
