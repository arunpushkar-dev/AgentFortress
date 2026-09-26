"""Component 3: Context builder - system prompt + history + tool results (Phase 4)."""

from __future__ import annotations

from harness.context.builder import ContextBuilder, build_system_content
from harness.context.history import (
    CompactingHistory,
    FullHistory,
    HistoryStrategy,
    WindowedHistory,
)
from harness.context.sanitize import Sanitized, detect_injection, strip_untrusted

__all__ = [
    "ContextBuilder",
    "build_system_content",
    "HistoryStrategy",
    "FullHistory",
    "WindowedHistory",
    "CompactingHistory",
    "Sanitized",
    "detect_injection",
    "strip_untrusted",
]
