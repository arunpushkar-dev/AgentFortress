"""ModelAnalyzer — detect LLM/model provider usage and (where static) model ids.

Signals: imports/SDK clients and dependency manifests (provider), plus best-effort
model-id string capture (advisory). API key *values* are never read or stored —
only the provider and, if literally present, the model identifier.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import MODEL_ID, MODEL_PROVIDERS
from harness.onboarding.models import Confidence, Evidence, ModelDependency


class ModelAnalyzer:
    name = "models"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[tuple[str, str], ModelDependency] = {}

        def offer(provider, model, source, conf, ev):
            key = (provider, model)
            cur = out.get(key)
            rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
            if cur is None or rank[str(conf)] > rank[str(cur.confidence)]:
                out[key] = ModelDependency(
                    provider=provider, model=model, source=source, confidence=conf, evidence=ev
                )

        # dependency manifests → provider (strong)
        for rec in ctx.by_indicator("dependency_indicator"):
            low = ctx.text(rec).lower()
            for token, provider in MODEL_PROVIDERS.items():
                if token in low:
                    offer(
                        provider,
                        "",
                        "dependency",
                        Confidence.HIGH,
                        [Evidence(file=rec.relative_path, symbol=token)],
                    )

        # source + config → provider (medium) and model ids (advisory)
        for rec, text in ctx.iter_code_text():
            low = text.lower()
            for token, provider in MODEL_PROVIDERS.items():
                if token in low:
                    offer(
                        provider,
                        "",
                        "import",
                        Confidence.MEDIUM,
                        [Evidence(file=rec.relative_path, symbol=token)],
                    )
            for m in MODEL_ID.finditer(text):
                mid = m.group(1)
                provider = _provider_for_model(mid)
                offer(
                    provider,
                    mid,
                    "literal",
                    Confidence.MEDIUM,
                    [Evidence(file=rec.relative_path, symbol=mid)],
                )

        return AnalyzerResult(models=list(out.values()))


def _provider_for_model(model_id: str) -> str:
    m = model_id.lower()
    if m.startswith(("gpt-", "o1", "o3", "o4", "text-embedding")):
        return "openai"
    if m.startswith("claude-"):
        return "anthropic"
    if m.startswith("gemini-"):
        return "google_gemini"
    if m.startswith("llama"):
        return "ollama"
    if m.startswith("mistral-"):
        return "mistral"
    return "unknown"
