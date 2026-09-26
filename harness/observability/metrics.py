"""Token / latency / cost metrics (LLM10 visibility).

Accumulates per-session counters. Cost is estimated from a small, operator-tunable
price table (per 1k tokens); self-hosted backends default to zero cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# USD per 1k tokens (prompt, completion). Ollama/self-hosted = free. Tune freely.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.00015, 0.0006),
    "gpt-4o": (0.005, 0.015),
}


@dataclass
class Metrics:
    model_calls: int = 0
    tool_calls: int = 0
    tools_denied: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    total_latency_s: float = 0.0
    cost_usd: float = 0.0
    per_tool: dict[str, int] = field(default_factory=dict)

    def record_model(self, usage: dict, latency_s: float, model: str = "") -> None:
        self.model_calls += 1
        self.total_latency_s += latency_s
        pin = int(usage.get("prompt_tokens", 0) or 0)
        pout = int(usage.get("completion_tokens", 0) or 0)
        self.tokens_in += pin
        self.tokens_out += pout
        price_in, price_out = PRICES.get(model, (0.0, 0.0))
        self.cost_usd += (pin / 1000) * price_in + (pout / 1000) * price_out

    def record_tool(self, name: str, allowed: bool) -> None:
        self.tool_calls += 1
        if not allowed:
            self.tools_denied += 1
        self.per_tool[name] = self.per_tool.get(name, 0) + 1

    def as_dict(self) -> dict:
        return {
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "tools_denied": self.tools_denied,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "total_latency_s": round(self.total_latency_s, 4),
            "cost_usd": round(self.cost_usd, 6),
            "per_tool": self.per_tool,
        }
