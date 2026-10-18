"""FTE-owned output contract (additive constraints only).

An FTE may declare what shape its output should take (format, schema, whether it
cites evidence). This can only ADD constraints the Fortress then validates - it can
never disable, weaken or bypass a Fortress output-security control. There is no
field here to toggle a Fortress control.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OutputContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Expected content type the Fortress should validate/enforce for this FTE.
    expected_format: Literal["text", "markdown", "json", "html", "code", "structured"] | None = None
    # JSON-schema-like dict for structured output (validated when format is json/structured).
    expected_schema: dict | None = None
    # Fields that must be present / must be absent in structured output.
    required_fields: list[str] = Field(default_factory=list)
    forbidden_fields: list[str] = Field(default_factory=list)
    # Does this FTE's output cite evidence? (Fortress verifies citations resolve.)
    citations_expected: bool = False
    # Output categories that drive disclaimers/topic policy (e.g. ["financial"]).
    categories: list[str] = Field(default_factory=list)
    # Optional declared data classification of this FTE's output.
    data_classification: (
        Literal["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED", "PII", "PCI", "SECRET"] | None
    ) = None
