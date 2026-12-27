"""OpenAI-SDK-compatible client.

One code path serves OpenAI, Kimi/Moonshot, and Ollama because all three speak
the OpenAI Chat Completions API. The only per-backend differences - base URL,
API key env var, and any ``extra_body`` (e.g. Kimi's disabled thinking) - come
straight from the backend catalog in ``settings/harness.yaml``.
"""

from __future__ import annotations

from typing import Any

from harness.config import BackendConfig
from harness.llm.base import LLMResponse, Message


class LLMError(RuntimeError):
    """Raised when a backend is misconfigured or a completion call fails."""


class OpenAICompatibleClient:
    """Thin wrapper over ``openai.OpenAI`` built from a :class:`BackendConfig`."""

    def __init__(self, backend: BackendConfig, model: str | None = None) -> None:
        self.backend = backend
        self.model = model or backend.default_model
        self._client: Any = None  # lazily constructed so import stays cheap/offline

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - openai is a pinned dep
            raise LLMError("The 'openai' package is required for live backends.") from exc

        api_key = self.backend.api_key()
        if self.backend.requires_key and not api_key:
            raise LLMError(
                f"Backend '{self.backend.label}' needs env var "
                f"'{self.backend.api_key_env}' but it is not set."
            )
        # Keyless backends (Ollama) still need a non-empty string for the SDK.
        self._client = OpenAI(
            base_url=self.backend.base_url,
            api_key=api_key or "not-needed",
            default_headers=self.backend.extra_headers or None,
        )
        return self._client

    def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        client = self._ensure_client()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_dict() for m in messages],
            # Some OpenAI-compatible providers (Anthropic's compat endpoint) REQUIRE
            # max_tokens; others treat it as optional. A caller kwarg can override.
            "max_tokens": self.backend.max_tokens,
        }
        if self.backend.extra_body:
            payload["extra_body"] = self.backend.extra_body
        payload.update(kwargs)
        try:
            completion = client.chat.completions.create(**payload)
        except Exception as exc:  # noqa: BLE001 - surface any SDK/transport error uniformly
            # Newer OpenAI models (gpt-5*, o-series) reject 'max_tokens' and require
            # 'max_completion_tokens'. Retry transparently rather than failing.
            msg = str(exc)
            if "max_completion_tokens" in msg and "max_tokens" in payload:
                retry = dict(payload)
                retry["max_completion_tokens"] = retry.pop("max_tokens")
                try:
                    completion = client.chat.completions.create(**retry)
                except Exception as exc2:  # noqa: BLE001
                    raise LLMError(f"Completion failed on '{self.backend.label}': {exc2}") from exc2
            else:
                raise LLMError(f"Completion failed on '{self.backend.label}': {exc}") from exc

        choice = completion.choices[0]
        content = choice.message.content or ""
        usage = getattr(completion, "usage", None)
        usage_dict = usage.model_dump() if hasattr(usage, "model_dump") else {}
        return LLMResponse(content=content, model=self.model, usage=usage_dict, raw=completion)
