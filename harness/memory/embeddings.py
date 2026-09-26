"""A tiny, dependency-free embedding for the RAG store.

Real deployments would swap in a proper embedding model; this hashing
bag-of-words embedding is deterministic, offline, and good enough to demonstrate
retrieval without pulling heavyweight ML dependencies. The :class:`VectorStore`
takes any ``embed`` callable, so replacing this is a one-line change.
"""

from __future__ import annotations

import hashlib
import math
import re

DIM = 256
_WORD = re.compile(r"[a-z0-9]+")


def _bucket(token: str) -> int:
    h = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
    return int.from_bytes(h, "big") % DIM


def embed(text: str) -> list[float]:
    """Hashing bag-of-words embedding, L2-normalised."""
    vec = [0.0] * DIM
    for token in _WORD.findall(text.lower()):
        vec[_bucket(token)] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two equal-length vectors (0..1 for our non-negative embeds)."""
    return sum(x * y for x, y in zip(a, b, strict=False))
