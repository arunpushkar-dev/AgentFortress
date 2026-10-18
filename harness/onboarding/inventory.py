"""File Inventory Service — a structured, indicator-tagged map of the package.

Walks the sealed ``original/`` tree once and produces a :class:`FileRecord` per
file with cheap, extension/name-based indicators (executable, config, dependency,
prompt, skill, sub-agent, docs, potential-secret). Also exposes bounded text
reads used by every analyzer, so no analyzer re-walks the tree or pulls a large
file fully into memory. Secret *values* are never surfaced here — only the fact
that a file may contain one.
"""

from __future__ import annotations

from pathlib import Path

from harness.onboarding.integrity import hash_file
from harness.onboarding.models import FileRecord

# extension -> language/file_type
_LANG_BY_EXT = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".cjs": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".sh": "shell",
    ".bash": "shell",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".md": "markdown",
    ".txt": "text",
    ".cfg": "config",
    ".ini": "config",
    ".env": "dotenv",
}
_CODE_LANGS = {"python", "javascript", "typescript", "java", "go", "rust", "ruby", "php", "shell"}

_DEPENDENCY_FILES = {
    "requirements.txt",
    "pyproject.toml",
    "poetry.lock",
    "pipfile",
    "pipfile.lock",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "go.sum",
    "cargo.toml",
    "cargo.lock",
}
_CONFIG_FILES = {
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "config.yaml",
    "config.yml",
    "settings.json",
    "mcp.json",
    "agent.yaml",
    "agents.yaml",
    ".env.example",
}
_SKILL_NAMES = {"skill.md", "skills.yaml", "skills.json", "capability.yaml", "workflow.yaml"}
_SKILL_DIRS = {"skills", ".skills", "skill", "capabilities", "prompts", "workflows"}
_SUBAGENT_DIRS = {"agents", "subagents", "sub_agents", "sub-agents"}
_PROMPT_HINTS = ("prompt", "system_prompt", "instruction")
_SECRET_HINTS = (".env", "secret", "credential", "token", ".pem", ".key", ".p12", ".pfx")
_DOC_NAMES = {"readme.md", "readme.txt", "readme", "readme.rst"}

# Directories we never analyze (vendored deps, VCS, caches) — keeps big repos fast.
IGNORED_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "env",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "dist",
    "build",
    ".idea",
    ".vscode",
    "site-packages",
    "vendor",
    "target",
    ".next",
    ".turbo",
    "coverage",
}
_MAX_TEXT_BYTES = 2_000_000  # analyzers read at most ~2 MB of any one file


def is_ignored(rel_path: str) -> bool:
    parts = set(Path(rel_path).parts)
    return bool(parts & IGNORED_DIRS)


def _has_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def _classify(rel_path: str, abs_path: Path) -> FileRecord:
    name = abs_path.name.lower()
    ext = abs_path.suffix.lower()
    parts_lower = {p.lower() for p in Path(rel_path).parts}
    language = _LANG_BY_EXT.get(ext, "")
    rec = FileRecord(
        relative_path=rel_path,
        file_type=language or (ext.lstrip(".") if ext else "file"),
        size=abs_path.stat().st_size,
        language=language,
    )
    rec.dependency_indicator = name in _DEPENDENCY_FILES
    rec.configuration_indicator = name in _CONFIG_FILES or ext in (
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
    )
    rec.documentation_indicator = name in _DOC_NAMES or ext == ".md"
    rec.executable_indicator = (
        language == "shell"
        or name == "dockerfile"
        or _has_shebang(abs_path)
        or (abs_path.stat().st_mode & 0o111) != 0
        and language in _CODE_LANGS
    )
    rec.skill_indicator = (
        name in _SKILL_NAMES
        or name == "skill.md"
        or "skill" in name
        or bool(parts_lower & _SKILL_DIRS)
    )
    rec.subagent_indicator = bool(parts_lower & _SUBAGENT_DIRS)
    rec.prompt_indicator = any(h in name for h in _PROMPT_HINTS) or "prompts" in parts_lower
    rec.potential_secret_indicator = any(h in name for h in _SECRET_HINTS)
    return rec


def build_inventory(root: Path, file_hashes: dict[str, str] | None = None) -> list[FileRecord]:
    """Produce the inventory for the sealed tree, reusing integrity hashes if given."""
    records: list[FileRecord] = []
    for p in sorted(root.rglob("*"), key=lambda x: x.relative_to(root).as_posix()):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if is_ignored(rel):
            continue
        rec = _classify(rel, p)
        rec.hash = (file_hashes or {}).get(rel) or hash_file(p)
        records.append(rec)
    return records


def read_text(path: Path, max_bytes: int = _MAX_TEXT_BYTES) -> str:
    """Best-effort bounded text read; returns '' for binary/unreadable files."""
    try:
        data = path.read_bytes()[:max_bytes]
    except OSError:
        return ""
    if b"\x00" in data[:4096]:  # crude binary sniff
        return ""
    return data.decode("utf-8", errors="replace")
