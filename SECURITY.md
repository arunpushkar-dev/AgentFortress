# Security Policy

AgentFortress is a security product — a harness that governs AI agents under
code-enforced guardrails. We take vulnerabilities in it seriously.

## Reporting a vulnerability

**Please do not open a public issue for security vulnerabilities.**

Report privately through GitHub's **private vulnerability reporting**:

1. Go to the repository's **Security** tab.
2. Click **Report a vulnerability** (Security Advisories).
3. Describe the issue, affected version/commit, impact, and reproduction steps.

This opens a private advisory visible only to the maintainers and you. We will
acknowledge the report, investigate, and coordinate a fix and disclosure timeline
with you.

If you cannot use private reporting, open a minimal public issue that says only
*"security report — please enable a private channel"* (no details) so we can reach
out.

## What to include

- A clear description and the security impact.
- The affected component (e.g. `harness/guardrails/…`, `api/…`) and commit SHA.
- Reproduction steps or a proof of concept.
- Any suggested remediation.

## Scope

In scope: the harness (`harness/`), the API/UI (`api/`), onboarding
(`harness/onboarding/`), and the guardrail/prompt/output engines — anything where a
control can be bypassed, a guardrail weakened, a sandbox escaped, an injection
succeed, or secrets/PII leak.

Out of scope: issues that require already-privileged local access unrelated to the
harness's controls, vulnerabilities in third-party dependencies (report those
upstream; we track them via Dependabot), and theoretical findings without a
realistic exploit path. Portable agents under `ftes/` are tenant content, not the
fortress itself.

## Our commitments

- We enforce hard constraints in code, fail closed, and audit every decision — a
  reported bypass of any of these is treated as high severity.
- We will keep you informed through the advisory and credit you if you wish.

## Supported versions

The project is pre-1.0 and evolves on `main`. Fixes land on `main`; please report
against the latest commit.
