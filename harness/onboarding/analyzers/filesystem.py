"""FilesystemAnalyzer — detect filesystem access and flag sensitive paths.

Classifies referenced paths as READ / WRITE and flags absolute paths, home
directory access and sensitive system locations (``/etc``, ``~/.ssh``, Docker
socket, Windows system dirs). The generated runtime mounts source read-only,
gives a read/write workspace and an ephemeral tmp — so these are governed by the
environment, not by changing the code.
"""

from __future__ import annotations

import re

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import Confidence, Evidence, FilesystemFinding, FsAccess

_WRITE = re.compile(
    r"""(open\([^)]*['"][wa]b?['"]|open\([^)]*mode\s*=\s*['"][wa]|\.write\(|writeFile|"""
    r"""os\.makedirs|os\.mkdir|shutil\.(copy|move)|Path\([^)]*\)\.write_)""",
    re.I,
)
_READ = re.compile(r"""(open\([^)]*['"]rb?['"]|read_text|read_bytes|readFile|\.read\()""", re.I)
_PATHS = re.compile(r"""['"]((?:/[A-Za-z0-9_.\-]+){2,}|~[/\\][^'"]+|[A-Za-z]:\\[^'"]+)['"]""")
_SENSITIVE = re.compile(
    r"(/etc/|/root/|~/\.ssh|/var/run/docker\.sock|id_rsa|/proc/|C:\\Windows|\.aws/credentials)",
    re.I,
)


class FilesystemAnalyzer:
    name = "filesystem"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[tuple[str, str], FilesystemFinding] = {}

        def add(path, access, rec):
            key = (path, str(access))
            if key not in out:
                out[key] = FilesystemFinding(
                    path=path,
                    access=access,
                    sensitive=bool(_SENSITIVE.search(path)),
                    confidence=Confidence.MEDIUM,
                    evidence=[Evidence(file=rec.relative_path)],
                )

        for rec, text in ctx.iter_code_text():
            has_write = bool(_WRITE.search(text))
            has_read = bool(_READ.search(text))
            for m in _PATHS.finditer(text):
                path = m.group(1)
                if _SENSITIVE.search(path) or path.startswith(("/", "~")) or ":\\" in path:
                    access = (
                        FsAccess.WRITE
                        if has_write
                        else (FsAccess.READ if has_read else FsAccess.UNKNOWN)
                    )
                    add(path, access, rec)
        return AnalyzerResult(filesystem=list(out.values()))
