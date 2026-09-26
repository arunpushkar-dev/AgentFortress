"""Fortress identity - signs inter-agent messages (ASI07).

Every A2A message is signed with the fortress's secret key (HMAC-SHA256) and
verified on receipt, so a message's origin and integrity are provable and a
rogue/forged message is rejected. The key is generated once and persisted under
``.harness/`` (or supplied via ``AGENTFORTRESS_KEY``); it never leaves the host.
"""

from __future__ import annotations

import hmac
import os
import secrets
from hashlib import sha256
from pathlib import Path

_KEY_FILE = Path(__file__).resolve().parents[2] / ".harness" / "fortress_key"


def fortress_key() -> bytes:
    env = os.environ.get("AGENTFORTRESS_KEY")
    if env:
        return env.encode("utf-8")
    if _KEY_FILE.exists():
        return _KEY_FILE.read_bytes()
    key = secrets.token_bytes(32)
    _KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    _KEY_FILE.write_bytes(key)
    return key


class FortressIdentity:
    def __init__(self, key: bytes | None = None) -> None:
        self.key = key or fortress_key()

    def sign(self, payload: str) -> str:
        return hmac.new(self.key, payload.encode("utf-8"), sha256).hexdigest()

    def verify(self, payload: str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(payload), signature)
