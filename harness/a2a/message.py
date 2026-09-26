"""A2A message envelope - signed, size-bounded, auditable (ASI07/ASI08)."""

from __future__ import annotations

import json
from dataclasses import dataclass

# Inbound tasks are size-bounded so a peer cannot flood another agent's context.
MAX_TASK_BYTES = 16384


@dataclass
class A2AMessage:
    sender: str
    recipient: str
    task: str
    depth: int
    nonce: str
    signature: str = ""

    def canonical(self) -> str:
        """Deterministic serialisation used for signing/verifying (excludes the sig)."""
        return json.dumps(
            {
                "sender": self.sender,
                "recipient": self.recipient,
                "task": self.task,
                "depth": self.depth,
                "nonce": self.nonce,
            },
            sort_keys=True,
        )

    def oversized(self) -> bool:
        return len(self.task.encode("utf-8")) > MAX_TASK_BYTES
