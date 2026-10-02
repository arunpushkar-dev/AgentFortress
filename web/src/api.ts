// Thin API client for the AgentFortress FastAPI backend.
const get = (p: string) => fetch(p).then((r) => r.json());
const post = (p: string, body: unknown) =>
  fetch(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());

export const API = {
  fortress: () => get("/api/fortress"),
  ftes: () => get("/api/ftes"),
  icons: () => get("/api/icons"),
  setIcon: (folder: string, icon: string) => post(`/api/ftes/${encodeURIComponent(folder)}/icon`, { icon }),
  guardrails: () => get("/api/guardrails"),
  matrix: () => get("/api/matrix"),
  audit: (n = 100) => get(`/api/audit?limit=${n}`),
  scope: () => get("/api/scope"),
  authorize: (target: string) => post("/api/scope", { target }),
  evals: () => get("/api/evals"),
  promptSecurity: () => get("/api/prompt-security"),
  validate: (yaml: string) => post("/api/ftes/validate", { yaml }),
  run: (fte: string, task: string) => post("/api/session/run", { fte, task }),
};

export type Fte = {
  folder: string; role: string; icon: string; icon_url: string | null; icon_file: string | null;
  intent: string; guardrail_profile: string; tools: string[];
  callable_by_peers: boolean; may_call: string[]; backend: string | null;
};
export type IconItem = { file: string; url: string };
