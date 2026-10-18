"""SecretAnalyzer — detect secret *references* and hardcoded secrets (values masked).

Two distinct things:
* **References** — env-var names the agent expects (``OPENAI_API_KEY``, ``DATABASE_URL``).
  Recorded so the Fortress can inject them at runtime. Only the name is stored.
* **Hardcoded secrets** — an actual secret literal in source. Recorded as a
  :class:`SecurityFinding` with the value **fully masked**; the source is NEVER
  modified to remove it (report, don't repair).
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import (
    ENV_LOOKUP,
    HARDCODED_SECRET,
    SECRET_NAME,
)
from harness.onboarding.models import (
    Confidence,
    SecretReference,
    SecurityFinding,
)


class SecretAnalyzer:
    name = "secrets"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        refs: dict[str, SecretReference] = {}
        findings: list[SecurityFinding] = []

        for rec in ctx.files:
            text = ctx.text(rec)
            if not text:
                continue
            # env-var lookups (os.environ, process.env, getenv, System.getenv)
            for m in ENV_LOOKUP.finditer(text):
                self._add_ref(refs, m.group(1), rec.relative_path, "env", Confidence.HIGH)
            # secret-shaped names in config/.env.example
            if (
                rec.configuration_indicator
                or rec.potential_secret_indicator
                or rec.file_type == "dotenv"
            ):
                for m in SECRET_NAME.finditer(text):
                    self._add_ref(refs, m.group(1), rec.relative_path, "config", Confidence.MEDIUM)
            # hardcoded secret literals → finding, value masked, never shown
            for label, pattern in HARDCODED_SECRET:
                if pattern.search(text):
                    findings.append(
                        SecurityFinding(
                            code="HARDCODED_SECRET",
                            severity="high",
                            message=f"possible hardcoded secret ({label}) — value masked",
                            file_reference=rec.relative_path,
                            remediation="Move the secret to an injected environment variable or a secrets manager; "
                            "Fortress can provide it at runtime. (Not auto-fixed.)",
                        )
                    )
                    self._add_ref(
                        refs,
                        f"HARDCODED:{label}",
                        rec.relative_path,
                        "hardcoded",
                        Confidence.HIGH,
                        hardcoded=True,
                    )

        return AnalyzerResult(secrets=list(refs.values()), security_findings=findings)

    @staticmethod
    def _add_ref(refs, name, file_ref, usage, conf, hardcoded=False):
        # '.env.example' values are examples, not required at runtime necessarily.
        if name not in refs:
            refs[name] = SecretReference(
                variable_name=name,
                file_reference=file_ref,
                usage_type=usage,
                required=not file_ref.lower().endswith(".example"),
                confidence=conf,
                hardcoded_finding=hardcoded,
            )
