"""Safe intake of an untrusted agent package into the sealed ``original/`` dir.

Treat every upload as potentially malicious. ZIP extraction defends against zip
slip (``../`` / absolute paths), symlink/hardlink/device-file escapes, zip bombs
(per-file + total unpacked caps and a compression-ratio ceiling) and excessive
file counts. Folder/local-path intake copies files only (never symlinks) and
enforces the same size/count caps. Nothing is ever extracted into a trusted
application directory — the caller passes a fresh, empty destination.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path


class ArchiveSecurityError(Exception):
    """Raised when an archive or source tree violates an extraction safety limit."""


# Secure-by-default limits (override per call for larger, trusted imports).
MAX_FILES = 20_000
MAX_TOTAL_BYTES = 1_000_000_000  # 1 GB unpacked
MAX_FILE_BYTES = 200_000_000  # 200 MB single file
MAX_RATIO = 200  # unpacked/compressed ceiling (zip-bomb guard)


def _safe_join(dest_root: Path, member_name: str) -> Path:
    """Resolve a member path and guarantee it stays within ``dest_root``."""
    if member_name.startswith("/") or member_name.startswith("\\"):
        raise ArchiveSecurityError(f"absolute path in archive: {member_name!r}")
    # Normalize and reject traversal both textually and by resolved location.
    target = (dest_root / member_name).resolve()
    root = dest_root.resolve()
    if root != target and root not in target.parents:
        raise ArchiveSecurityError(f"path traversal in archive: {member_name!r}")
    return target


def extract_zip(
    zip_path: Path,
    dest_root: Path,
    *,
    max_files: int = MAX_FILES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_ratio: int = MAX_RATIO,
) -> None:
    """Extract ``zip_path`` into the empty ``dest_root`` with full hardening."""
    dest_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ArchiveSecurityError(f"too many entries: {len(infos)} > {max_files}")
        total_unpacked = 0
        total_compressed = 0
        for info in infos:
            name = info.filename
            # Directory entry — create the dir (traversal-checked) and move on.
            if name.endswith("/"):
                _safe_join(dest_root, name).mkdir(parents=True, exist_ok=True)
                continue
            # Reject symlinks / special files (unix mode lives in the high bits).
            mode = (info.external_attr >> 16) & 0xF000
            if mode in (0xA000, 0x6000, 0x2000, 0x1000):  # symlink, block, char, fifo
                raise ArchiveSecurityError(f"unsafe special entry: {name!r}")
            if info.file_size > max_file_bytes:
                raise ArchiveSecurityError(f"entry too large: {name!r}")
            total_unpacked += info.file_size
            total_compressed += max(info.compress_size, 1)
            if total_unpacked > max_total_bytes:
                raise ArchiveSecurityError("archive unpacked size exceeds limit")
            target = _safe_join(dest_root, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
        if total_compressed and (total_unpacked / total_compressed) > max_ratio:
            raise ArchiveSecurityError("compression ratio exceeds limit (possible zip bomb)")


def copy_tree(
    src_root: Path,
    dest_root: Path,
    *,
    max_files: int = MAX_FILES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> None:
    """Copy a folder/local path into ``dest_root`` — regular files only.

    Symlinks are skipped (never followed out of the tree), and the same size and
    count caps apply as for archives.
    """
    src_root = src_root.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    count = 0
    total = 0
    for p in sorted(src_root.rglob("*")):
        if p.is_symlink():
            continue  # do not follow or copy links
        if p.is_dir():
            continue
        if not p.is_file():
            raise ArchiveSecurityError(f"unsafe special file: {p.name!r}")
        rel = p.relative_to(src_root).as_posix()
        size = p.stat().st_size
        if size > max_file_bytes:
            raise ArchiveSecurityError(f"file too large: {rel!r}")
        count += 1
        total += size
        if count > max_files:
            raise ArchiveSecurityError(f"too many files: > {max_files}")
        if total > max_total_bytes:
            raise ArchiveSecurityError("source tree size exceeds limit")
        target = _safe_join(dest_root, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, target)
