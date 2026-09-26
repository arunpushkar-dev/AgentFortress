# AgentFortress Web (React + Vite + TypeScript)

The enterprise UI SPA. It talks only to the FastAPI backend's JSON API; the same
guardrail engine enforces server-side.

## Dev

```bash
cd web
npm install
npm run dev        # http://localhost:5173, proxies /api -> http://localhost:8000
```

Run the API in another terminal: `uvicorn api.main:app --reload`.

## Build

```bash
npm run build      # emits web/dist/, which the FastAPI app serves at / if present
```

## Screens

A messaging-style layout: a left panel lists the AI FTEs (avatar + role + a
one-line role description); the right panel is a chat with the selected agent.
Each agent's avatar can be changed from the icon library (`icons/`) via the
header's **Change icon** picker. The left panel's lower section opens the
fortress screens: Guardrails, Interaction Matrix, Scope Authorization, Audit
ledger, Evals, and Agent Import.

> Note: a zero-build fallback dashboard ships in `api/static/index.html`, served
> by FastAPI when `web/dist/` is absent — so the UI works even without Node.
