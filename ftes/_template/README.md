# AI FTE Template

This folder is the **standard, portable contract** for an AI FTE (an agent that
runs inside AgentFortress). Everything an agent needs lives here - nothing hides
in the harness. Zip this folder, drop it into any AgentFortress, and it works
(subject to that fortress's guardrails).

## How to create a new FTE

1. Copy this folder: `ftes/_template/` -> `ftes/<your-fte>/`
2. Edit `agent.yaml` (identity, intent, tools, guardrail profile, collaboration).
3. Rewrite `system_prompt.md` for your agent's four jobs.
4. (Optional) add custom tools under `tools/` and a RAG corpus under `knowledge/`.
5. Validate: `agentfortress fte validate ftes/<your-fte>` (CLI arrives in Phase 11).

## Files

| File | Purpose |
|------|---------|
| `agent.yaml` | The importable agent contract (validated on load). |
| `system_prompt.md` | Identity, capabilities, constraints, output conventions. |
| `icon.svg` | Optional richer icon shown in the UI/registry. |
| `tools/` | Optional custom tools for this FTE only. |
| `knowledge/` | Optional RAG corpus for this FTE only. |

## Principle: least agency

Grant the **minimum** tools, permissions, autonomy, and peers the job needs.
Hard limits are enforced in code by the fortress; the prompt is only a soft
guide. If your FTE must not do something dangerous, don't grant the tool.
