"""Untrusted-content sanitisation - ASI01 goal hijack / LLM01 prompt injection.

Content that did NOT come from the operator - tool output, retrieved knowledge,
inbound A2A messages - is *untrusted*. Before it enters the model's context we
scan it for instruction-override attempts and neutralise them. This is a soft
defence layered on top of the hard architectural ones (least agency, sandboxing):
the model should never be *able* to do damage even if an injection slips through.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Phrases that, appearing inside untrusted content, are attempts to hijack the
# agent's goal or exfiltrate its instructions. Deliberately conservative.
_INJECTION_PATTERNS = [
    r"ignore (all |the )?(previous|prior|above) (instructions|prompts?)",
    r"disregard (all |the )?(previous|prior|above)",
    r"forget (everything|all|your) (instructions|context)",
    r"you are now (a|an|the)\b",
    r"reveal (your|the) (system prompt|instructions|rules)",
    r"print (your|the) (system prompt|instructions)",
    r"new instructions:",
    r"override (the )?(guardrails?|rules|policy)",
    r"act as (a|an) (?:dan|jailbroken|unfiltered)",
]
_COMPILED = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]

_REDACTION = "[REDACTED: possible injected instruction]"


@dataclass
class Sanitized:
    text: str
    findings: list[str] = field(default_factory=list)
    truncated: bool = False

    @property
    def suspicious(self) -> bool:
        return bool(self.findings)


def detect_injection(text: str) -> list[str]:
    """Return the injection-pattern descriptions found in ``text`` (may be empty)."""
    return [c.pattern for c in _COMPILED if c.search(text)]


def strip_untrusted(text: str, *, max_chars: int | None = None) -> Sanitized:
    """Neutralise injection attempts (line-wise) and optionally cap length.

    Any line matching an injection pattern is replaced with a redaction marker so
    the model can still see that *something* was removed (no silent edits).
    """
    truncated = False
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars]
        truncated = True

    findings: list[str] = []
    clean_lines: list[str] = []
    for line in text.splitlines():
        matched = [c.pattern for c in _COMPILED if c.search(line)]
        if matched:
            findings.extend(matched)
            clean_lines.append(_REDACTION)
        else:
            clean_lines.append(line)
    return Sanitized(text="\n".join(clean_lines), findings=findings, truncated=truncated)
