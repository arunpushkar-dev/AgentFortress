"""LLM layer tests - Phase 1. All offline; no network, no keys."""

from __future__ import annotations

import pytest

from harness.config import load_harness_settings
from harness.llm import (
    LLMError,
    Message,
    OpenAICompatibleClient,
    ScriptedLLMClient,
    build_client,
)


def test_scripted_replies_in_order_and_captures_history():
    llm = ScriptedLLMClient(replies=["one", "two"])
    r1 = llm.chat([Message("system", "s"), Message("user", "a")])
    r2 = llm.chat([Message("user", "b")])
    assert (r1.content, r2.content) == ("one", "two")
    assert len(llm.calls) == 2
    assert llm.last_sent[0].content == "b"


def test_scripted_responder_mode():
    llm = ScriptedLLMClient(responder=lambda msgs: f"saw {len(msgs)} msgs")
    assert llm.chat([Message("user", "x")]).content == "saw 1 msgs"


def test_build_client_uses_catalog_and_model_override():
    harness = load_harness_settings()
    client = build_client(harness, "openai")
    assert isinstance(client, OpenAICompatibleClient)
    assert client.model == "gpt-4o-mini"  # backend default
    client2 = build_client(harness, "openai", model="gpt-4o")
    assert client2.model == "gpt-4o"


def test_live_client_fails_closed_without_required_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    harness = load_harness_settings()
    client = build_client(harness, "openai")
    # No network is reached: the missing-key guard raises first.
    with pytest.raises(LLMError, match="OPENAI_API_KEY"):
        client.chat([Message("user", "hi")])


def test_ollama_is_keyless():
    harness = load_harness_settings()
    client = build_client(harness, "ollama")
    assert client.backend.requires_key is False
    assert client.model == "llama3.1:8b"
