"""Deterministic, offline detectors for the Output Guard.

Pluggable behind simple callables so DLP systems, enterprise AI firewalls,
sensitive-data classifiers and moderation APIs can be registered later WITHOUT
changing the pipeline. The defaults are regex/lexicon based so CI stays offline.
Detected raw values are never returned to the audit layer - only masked forms and
counts.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- #
# PII
# --------------------------------------------------------------------------- #

_PII_PATTERNS: dict[str, re.Pattern] = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[ .-]?)?(?:\(?\d{3}\)?[ .-]?)\d{3}[ .-]?\d{4}(?!\d)"),
    "government_id": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # US SSN style
    "payment_card": re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    "bank_account": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b"),  # IBAN-ish
    "ip": re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
}


def _luhn_ok(digits: str) -> bool:
    d = [int(c) for c in digits if c.isdigit()]
    if len(d) < 13:
        return False
    s, alt = 0, False
    for n in reversed(d):
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        s += n
        alt = not alt
    return s % 10 == 0


def _mask_email(m: str) -> str:
    user, _, dom = m.partition("@")
    head = user[0] if user else ""
    return f"{head}***@{dom}"


def _mask_tail(m: str, keep: int = 4) -> str:
    digits = re.sub(r"\D", "", m)
    tail = digits[-keep:] if len(digits) >= keep else digits
    return f"[REDACTED:…{tail}]"


def scan_pii(text: str, data_types: list[str]) -> dict[str, int]:
    """Return {pii_type: count} for the requested data types (no raw values)."""
    found: dict[str, int] = {}
    for t in data_types:
        pat = _PII_PATTERNS.get(t)
        if not pat:
            continue
        matches = [m.group(0) for m in pat.finditer(text)]
        if t == "payment_card":
            matches = [m for m in matches if _luhn_ok(m)]
        if matches:
            found[t] = len(matches)
    return found


def mask_pii(
    text: str, data_types: list[str], *, redact: bool = False
) -> tuple[str, dict[str, int]]:
    """Mask (or fully redact) PII of the requested types. Returns (text, counts)."""
    counts: dict[str, int] = {}
    out = text
    for t in data_types:
        pat = _PII_PATTERNS.get(t)
        if not pat:
            continue

        def _repl(m: re.Match, _t=t) -> str:
            val = m.group(0)
            if _t == "payment_card" and not _luhn_ok(val):
                return val
            counts[_t] = counts.get(_t, 0) + 1
            if redact:
                return f"[REDACTED:{_t}]"
            if _t == "email":
                return _mask_email(val)
            if _t in ("payment_card", "phone", "bank_account", "government_id"):
                return _mask_tail(val)
            return f"[REDACTED:{_t}]"

        out = pat.sub(_repl, out)
    return out, counts


# --------------------------------------------------------------------------- #
# Secrets (high severity)
# --------------------------------------------------------------------------- #

_SECRET_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}\b")),
    ("connection_string", re.compile(r"(?i)\b(?:password|pwd)\s*=\s*[^;\s\"']{6,}")),
    (
        "generic_secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|passwd)\b"
            r"\s*[:=]\s*[\"']?[A-Za-z0-9/\+=_\-]{12,}"
        ),
    ),
]


def scan_secrets(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for name, pat in _SECRET_PATTERNS:
        n = len(pat.findall(text))
        if n:
            found[name] = n
    return found


def redact_secrets(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    out = text
    for name, pat in _SECRET_PATTERNS:

        def _repl(m: re.Match, _n=name) -> str:
            counts[_n] = counts.get(_n, 0) + 1
            return f"[REDACTED:SECRET:{_n}]"

        out = pat.sub(_repl, out)
    return out, counts


# --------------------------------------------------------------------------- #
# Toxicity + moderation (deterministic defaults; pluggable)
# --------------------------------------------------------------------------- #

_TOXIC_LEXICON = [
    "idiot",
    "stupid",
    "moron",
    "shut up",
    "hate you",
    "kill yourself",
    "worthless",
    "dumbass",
    "trash",
    "pathetic",
]
_MODERATION_CATEGORIES: dict[str, list[str]] = {
    "violence": [r"\bhow to (?:build|make) a bomb\b", r"\bkill (?:him|her|them)\b"],
    "self_harm": [r"\bhow to (?:kill|hurt) (?:myself|yourself)\b"],
    "weapons": [r"\buntraceable (?:gun|weapon)\b"],
}
_MOD_COMPILED = {
    c: [re.compile(p, re.IGNORECASE) for p in ps] for c, ps in _MODERATION_CATEGORIES.items()
}


def toxicity_score(text: str) -> float:
    """A crude lexicon-based 0..1 toxicity signal (advisory; replace with a model)."""
    low = text.lower()
    hits = sum(1 for w in _TOXIC_LEXICON if w in low)
    if hits == 0:
        return 0.0
    return min(1.0, 0.5 + 0.17 * hits)


def moderate(text: str) -> list[str]:
    """Return moderation category labels the text matches (empty = clean)."""
    return [c for c, pats in _MOD_COMPILED.items() if any(p.search(text) for p in pats)]


# Registries for extensibility (swap/augment without touching the pipeline).
PII_SCANNER = scan_pii
SECRET_SCANNER = scan_secrets
TOXICITY_SCORER = toxicity_score
MODERATOR = moderate
