"""NetworkAnalyzer — extract and classify outbound network destinations.

Pulls URLs and hostnames from source + config, classifies each
(MODEL_PROVIDER / IDENTITY_PROVIDER / TOOL_API / DATABASE / EXTERNAL_API /
UNKNOWN) and records an explicit port when present. Detection only — the
generated policy defaults network egress to **deny**; nothing here grants access.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import HOSTNAME, NET_CLASSIFY, URL
from harness.onboarding.models import Confidence, Evidence, NetworkDependency, NetworkKind

# Hosts that are almost always local/noise — don't surface as external deps.
_SKIP_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "example.org"}
# Real public TLDs we accept for *bare* hostnames (URLs are trusted regardless).
# This keeps dotted code identifiers (os.environ, subprocess.run) out of the list.
_COMMON_TLDS = {
    "com",
    "org",
    "net",
    "io",
    "ai",
    "co",
    "dev",
    "app",
    "cloud",
    "gov",
    "edu",
    "mil",
    "info",
    "biz",
    "us",
    "uk",
    "eu",
    "de",
    "fr",
    "in",
    "ca",
    "au",
    "jp",
    "cn",
    "xyz",
    "googleapis",
    "amazonaws",
    "windows",
    "azure",
    "openai",
    "anthropic",
}


class NetworkAnalyzer:
    name = "network"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[str, NetworkDependency] = {}

        def add(host, port, rec, conf):
            host = host.lower().rstrip(".")
            if not host or host in _SKIP_HOSTS or host.endswith((".example.com", ".example.org")):
                return
            cur = out.get(host)
            if cur is None:
                out[host] = NetworkDependency(
                    destination=host,
                    kind=_classify(host),
                    port=port,
                    confidence=conf,
                    evidence=[Evidence(file=rec.relative_path)],
                )
            elif port and cur.port is None:
                cur.port = port

        for rec in ctx.files:
            text = ctx.text(rec)
            if not text:
                continue
            is_config = rec.configuration_indicator or rec.file_type == "dotenv"
            is_code = bool(rec.language) and rec.language not in ("markdown", "text")
            if not (is_config or is_code):
                continue
            # URLs are reliable everywhere (http/https scheme present).
            for m in URL.finditer(text):
                add(m.group(1), int(m.group(2)) if m.group(2) else None, rec, Confidence.HIGH)
            # Bare hostnames ONLY from config/.env — and only with a real public TLD,
            # so dotted code identifiers (os.environ, subprocess.run) are never hosts.
            if is_config:
                for m in HOSTNAME.finditer(text):
                    host = m.group(1)
                    if host.rsplit(".", 1)[-1].lower() in _COMMON_TLDS:
                        add(host, None, rec, Confidence.LOW)

        return AnalyzerResult(network=list(out.values()))


def _classify(host: str) -> NetworkKind:
    for pattern, label in NET_CLASSIFY:
        if pattern.search(host):
            return NetworkKind(label)
    return NetworkKind.EXTERNAL_API if "." in host else NetworkKind.UNKNOWN
