"""LLM access - provider-agnostic, OpenAI-SDK-compatible client (Phase 1)."""

from __future__ import annotations

from harness.config import BackendConfig, HarnessSettings
from harness.llm.base import LLMClient, LLMResponse, Message
from harness.llm.openai_client import LLMError, OpenAICompatibleClient
from harness.llm.scripted import ScriptedLLMClient

__all__ = [
    "LLMClient",
    "LLMResponse",
    "Message",
    "LLMError",
    "OpenAICompatibleClient",
    "ScriptedLLMClient",
    "build_client",
    "build_client_from_config",
]


def build_client(
    settings: HarnessSettings, backend_name: str, model: str | None = None
) -> OpenAICompatibleClient:
    """Construct a live client for a named backend from the catalog."""
    backend: BackendConfig = settings.backend(backend_name)
    return OpenAICompatibleClient(backend, model=model)


def build_client_from_config(
    backend: BackendConfig, model: str | None = None
) -> OpenAICompatibleClient:
    """Construct a client from an already-materialized BackendConfig.

    Used for per-agent *custom* backends (operator-defined endpoints) that are not
    in the catalog — same OpenAI-SDK-compatible code path, any provider.
    """
    return OpenAICompatibleClient(backend, model=model)
