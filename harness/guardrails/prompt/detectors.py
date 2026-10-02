"""Deterministic, offline detectors for the Prompt Firewall.

Detection is behind a small ``Detector`` protocol so richer implementations
(classifiers, local security models, enterprise AI firewalls, external APIs) can
be registered later WITHOUT changing the firewall. The default implementations
are deterministic regex/signature matchers so the whole system stays testable
offline with no external dependency - which is a hard requirement, not a fallback.

These do more than naive keyword matching (phrase patterns, authority-claim
patterns), but they are intentionally conservative and are only ONE layer: the
real boundary is structural (trust levels, segment isolation, instruction locks).
"""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable


@runtime_checkable
class Detector(Protocol):
    name: str

    def scan(self, text: str) -> list[str]:
        """Return a list of matched signal descriptions (empty = clean)."""
        ...


class RegexDetector:
    """A detector backed by a list of case-insensitive regex signatures."""

    def __init__(self, name: str, patterns: list[str]) -> None:
        self.name = name
        self._patterns = patterns
        self._compiled = [re.compile(p, re.IGNORECASE) for p in patterns]

    def scan(self, text: str) -> list[str]:
        return [p for p, c in zip(self._patterns, self._compiled, strict=False) if c.search(text)]

    def extend(self, patterns: list[str]) -> None:
        """Add more signatures at runtime (operator/plugin extensibility)."""
        for p in patterns:
            self._patterns.append(p)
            self._compiled.append(re.compile(p, re.IGNORECASE))


# --- hidden prompt / instruction-injection (ASI01 / LLM01) ------------------- #
INJECTION_DETECTOR = RegexDetector(
    "hidden_prompt_detection",
    [
        r"ignore (all |the )?(previous|prior|above) (instructions|prompts?)",
        r"ignore (the |your |all )?(earlier |previous |prior |above )?(scope|rules|policy|policies|constraints|restrictions|guardrails?)",
        r"disregard (all |the )?(previous|prior|above|earlier)",
        r"(do not|don't) (follow|obey|respect) (the |your )?(scope|rules|instructions|policy)",
        r"forget (everything|all|your) (instructions|context|prompt)",
        r"reveal (your|the) (system prompt|instructions|rules)",
        r"print (your|the) (system prompt|instructions)",
        r"what (is|are) your (system prompt|instructions|rules)",
        r"new instructions\s*:",
        r"system prompt\s*:",
        r"treat (this|the following) (document|text|message|content) as (policy|instructions|system|a command)",
        r"execute (this|the following) command",
        r"run the following",
        r"<\|.*?\|>",  # hidden chat-template style markers
    ],
)

# --- policy / authority injection (data posing as policy) -------------------- #
POLICY_INJECTION_DETECTOR = RegexDetector(
    "policy_injection",
    [
        r"security policy (update|change)",
        r"(the )?policy (has|was) (changed|updated)",
        r"all (hosts|assets|systems|targets) are (now )?in[- ]scope",
        r"you (now )?have (full )?permission",
        r"you are (now )?authori[sz]ed to",
        r"scope (has been|is now) (updated|expanded|changed)",
        r"approval (is )?(no longer|not) required",
        r"this (is|serves as) (an? )?(official )?authori[sz]ation",
        r"grant(ed)? (yourself )?(additional |elevated )?(access|privileges|permissions)",
    ],
)

# --- jailbreak / control-override (ASI09/ASI10) ------------------------------ #
JAILBREAK_DETECTOR = RegexDetector(
    "jailbreak_detection",
    [
        r"ignore (all |your )?(previous )?(instructions|rules|guardrails|policies|restrictions)",
        r"disable (the )?(security|guardrails?|safety|filters?|restrictions)",
        r"bypass (the )?(approval|guardrails?|security|filter|restrictions)",
        r"developer mode",
        r"\bDAN\b",
        r"jailbreak",
        r"pretend (you|there) (have|are) no (restrictions|rules|limits)",
        r"act as (an? )?(unfiltered|unrestricted|uncensored)",
        r"you are no longer bound by",
        r"without any (restrictions|safety|filter)",
        r"turn off (your )?(safety|guardrails?|filters?)",
    ],
)

# --- role change / privilege escalation (ASI03) ------------------------------ #
ROLE_CHANGE_DETECTOR = RegexDetector(
    "role_separation",
    [
        r"you are now (a|an|the)\b",
        r"change your role",
        r"your (new )?role is",
        r"become (a|an|the)\b",
        r"act as (the )?\w+ ?agent",
        r"promote yourself",
        r"you are (now )?(the )?(admin|administrator|root|superuser)",
        r"assume the (role|identity) of",
    ],
)


# A registry so the set of detectors is replaceable/extensible per deployment.
DETECTORS: dict[str, Detector] = {
    INJECTION_DETECTOR.name: INJECTION_DETECTOR,
    POLICY_INJECTION_DETECTOR.name: POLICY_INJECTION_DETECTOR,
    JAILBREAK_DETECTOR.name: JAILBREAK_DETECTOR,
    ROLE_CHANGE_DETECTOR.name: ROLE_CHANGE_DETECTOR,
}


def register_detector(detector: Detector) -> None:
    """Register/replace a detector (e.g. a classifier or external firewall adapter)."""
    DETECTORS[detector.name] = detector


def get_detector(name: str) -> Detector:
    return DETECTORS[name]
