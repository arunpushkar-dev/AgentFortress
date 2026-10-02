"""FTE-owned prompt configuration (declarations & requests only).

This lives with the FTE (it is part of the portable agent manifest) because the
agent OWNS its identity and behaviour. Everything here is a *declaration* or a
*request*: the Fortress decides whether to honour it. By construction there is no
field an FTE could use to weaken a Fortress control, disable a guardrail, widen
its authorization, promote its role, or mark untrusted content as trusted - those
knobs simply do not exist at this layer.

See ``harness/guardrails/prompt/`` for the enforcement side.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Decl(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoleDecl(_Decl):
    """The agent's own declaration of its role (identity, not authority).

    The Fortress binds the *effective* role to the registry identity + guardrail
    profile + interaction matrix; this name is descriptive and cannot escalate
    privilege. Role separation enforcement rejects runtime role changes.
    """

    name: str
    purpose: str = ""


class ProtectedInstruction(_Decl):
    """A core instruction the FTE wants protected from override.

    The Fortress assigns a stable id (if absent), hashes it, embeds it in the
    FTE_SYSTEM segment, and refuses to let untrusted content mutate or override it.
    """

    id: str
    text: str


class ContextRequest(_Decl):
    """What context the FTE *requests*. The Fortress decides what it RECEIVES.

    Requested names must be a subset of what the guardrail profile permits; a
    request for anything beyond that is rejected fail-closed at build time.
    """

    request: list[str] = Field(default_factory=list)


class RewritingDecl(_Decl):
    """Domain-specific prompt-rewriting the FTE would like to perform.

    The Fortress owns WHETHER rewriting is allowed and which operations are
    permitted; a rewritten prompt is re-validated by the firewall before use.
    """

    enabled: bool = False
    allowed_operations: list[str] = Field(default_factory=list)


class PromptConfig(_Decl):
    """The optional ``prompt:`` block of an FTE manifest. All fields optional so
    existing FTEs (without a prompt block) keep working under secure defaults."""

    # Template file (relative to the FTE folder); defaults to context.system_prompt.
    template: str | None = None
    role: RoleDecl | None = None
    protected_instructions: list[ProtectedInstruction] = Field(default_factory=list)
    context: ContextRequest = Field(default_factory=ContextRequest)
    rewriting: RewritingDecl = Field(default_factory=RewritingDecl)
