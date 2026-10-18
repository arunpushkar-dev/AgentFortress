"""Agent Integrity Service — cryptographically seal the imported package.

Immediately after import the original bytes are copied once, hashed (SHA-256 per
file + a deterministic package hash over the sorted ``path:filehash`` list), and
thereafter only ever read. :func:`verify` recomputes and compares; any drift
returns ``AGENT_INTEGRITY_MISMATCH`` and callers must block execution. Nothing
here ever repairs, rewrites or normalizes source — mismatch is reported, never
fixed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from harness.onboarding.models import Integrity

_CHUNK = 1024 * 1024  # 1 MiB streaming — never load a whole file into memory


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(_CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _iter_files(root: Path):
    """Yield (relative_posix_path, absolute_path) for every regular file, sorted.

    Symlinks are skipped — a sealed copy must not follow links out of the tree.
    """
    for p in sorted(root.rglob("*"), key=lambda x: x.relative_to(root).as_posix()):
        if p.is_symlink() or not p.is_file():
            continue
        yield p.relative_to(root).as_posix(), p


def compute_integrity(root: Path) -> Integrity:
    """Hash every file under ``root`` and derive a stable package hash."""
    file_hashes: dict[str, str] = {}
    total = 0
    for rel, abs_path in _iter_files(root):
        file_hashes[rel] = hash_file(abs_path)
        total += abs_path.stat().st_size
    package = hashlib.sha256()
    for rel in sorted(file_hashes):  # deterministic regardless of walk order
        package.update(f"{rel}:{file_hashes[rel]}\n".encode())
    return Integrity(
        agent_package_hash=package.hexdigest(),
        file_hashes=file_hashes,
        hash_algorithm="SHA-256",
        file_count=len(file_hashes),
        total_bytes=total,
    )


def package_hash_of(file_hashes: dict[str, str]) -> str:
    """Recompute the package hash from a file-hash map (same rule as above)."""
    package = hashlib.sha256()
    for rel in sorted(file_hashes):
        package.update(f"{rel}:{file_hashes[rel]}\n".encode())
    return package.hexdigest()


def verify(root: Path, expected: Integrity) -> tuple[bool, list[str]]:
    """Return (ok, reasons). ok is False on any added/removed/changed file."""
    current = compute_integrity(root)
    if current.agent_package_hash == expected.agent_package_hash:
        return True, []
    reasons: list[str] = []
    exp, cur = expected.file_hashes, current.file_hashes
    for rel in sorted(set(exp) - set(cur)):
        reasons.append(f"removed: {rel}")
    for rel in sorted(set(cur) - set(exp)):
        reasons.append(f"added: {rel}")
    for rel in sorted(set(exp) & set(cur)):
        if exp[rel] != cur[rel]:
            reasons.append(f"changed: {rel}")
    return False, reasons or ["package hash mismatch"]
