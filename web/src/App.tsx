import { useEffect, useState } from "react";
import { API } from "./api";

// The AgentFortress SPA. Mirrors the enterprise UI screens from the brief:
// dashboard, guardrails & settings, interaction matrix, scope authorization,
// audit ledger, evals, and agent import. It talks only to the JSON API; the
// same guardrail engine enforces server-side.

const TABS = ["Dashboard", "Guardrails", "Matrix", "Scope", "Audit", "Evals", "Import"] as const;
type Tab = (typeof TABS)[number];

const card = "bg-slate-800 rounded-xl p-4 border-l-4 border-sky-400";
const pill = "inline-block bg-slate-700 rounded-full px-2.5 py-0.5 text-xs mr-1 mb-1";

export default function App() {
  const [tab, setTab] = useState<Tab>("Dashboard");
  const [fortress, setFortress] = useState<any>(null);

  useEffect(() => {
    API.fortress().then(setFortress).catch(() => setFortress({ name: "AgentFortress", error: true }));
  }, []);

  return (
    <div className="min-h-screen">
      <header className="flex items-center gap-3 px-6 py-4 bg-slate-800 border-b border-slate-950 sticky top-0 z-10">
        <span className="text-2xl">🏰</span>
        <div>
          <h1 className="text-xl font-bold m-0">AgentFortress</h1>
          <div className="text-slate-400 text-xs">
            {fortress
              ? `${fortress.name} · default profile: ${fortress.default_guardrail_profile} · step budget ${fortress.step_budget}`
              : "loading…"}
          </div>
        </div>
      </header>

      <nav className="flex gap-1.5 flex-wrap px-6 py-3 bg-slate-800">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded-lg px-3.5 py-2 text-sm ${
              t === tab ? "bg-sky-400 text-sky-950 font-bold" : "bg-slate-700 text-slate-200"
            }`}
          >
            {t}
          </button>
        ))}
      </nav>

      <main className="p-6 max-w-5xl mx-auto">
        {tab === "Dashboard" && <Dashboard />}
        {tab === "Guardrails" && <Guardrails />}
        {tab === "Matrix" && <Matrix />}
        {tab === "Scope" && <Scope />}
        {tab === "Audit" && <Audit />}
        {tab === "Evals" && <Evals />}
        {tab === "Import" && <Import />}
      </main>
    </div>
  );
}

function useAsync<T>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    fn().then(setData).catch(() => setData(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return [data, setData] as const;
}

function Dashboard() {
  const [ftes] = useAsync<any[]>(API.ftes, []);
  const [out, setOut] = useState<Record<string, string>>({});
  const run = async (role: string, task: string) => {
    setOut((o) => ({ ...o, [role]: "running…" }));
    try {
      const r = await API.run(role, task || "introduce yourself");
      const calls = (r.tool_calls || []).map((c: any) => `  [${c.allowed ? "allow" : "DENY"}] ${c.tool}: ${c.observation}`).join("\n");
      setOut((o) => ({ ...o, [role]: `FINAL: ${r.final}\nsteps=${r.steps}\n${calls}` }));
    } catch (e: any) {
      setOut((o) => ({ ...o, [role]: `error: ${e.message} (configure a backend first)` }));
    }
  };
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">AI FTEs</h2>
      <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(280px,1fr))" }}>
        {(ftes || []).map((f) => (
          <div key={f.folder} className={card}>
            <h3 className="text-base font-semibold m-0">{f.icon} {f.role}</h3>
            <div className="text-slate-400 text-sm">{(f.intent || "").slice(0, 140)}</div>
            <div className="mt-2">
              <span className={pill}>profile: {f.guardrail_profile}</span>
              <span className={pill}>backend: {f.backend || "not set"}</span>
              <span className={pill}>callable: {f.callable_by_peers ? "yes" : "no"}</span>
            </div>
            <div className="mt-1.5">{(f.tools || []).map((t: string) => <span key={t} className={pill}>{t}</span>)}</div>
            <RunBox role={f.role} onRun={run} />
            {out[f.role] && <pre className="bg-slate-950 p-3 rounded-lg mt-2 whitespace-pre-wrap text-xs">{out[f.role]}</pre>}
          </div>
        ))}
      </div>
    </>
  );
}

function RunBox({ role, onRun }: { role: string; onRun: (r: string, t: string) => void }) {
  const [task, setTask] = useState("");
  return (
    <div className="flex gap-2 mt-2">
      <input className="bg-slate-700 rounded-lg px-2 py-1 flex-1 text-sm" placeholder="task (live run)" value={task} onChange={(e) => setTask(e.target.value)} />
      <button className="bg-sky-400 text-sky-950 rounded-lg px-3 font-bold" onClick={() => onRun(role, task)}>Run</button>
    </div>
  );
}

function Guardrails() {
  const [ps] = useAsync<any[]>(API.guardrails, []);
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Guardrail profiles</h2>
      {(ps || []).map((p) => (
        <div key={p.name} className={`${card} mb-3`}>
          <h3 className="text-base font-semibold m-0">{p.name}</h3>
          <div className="text-slate-400 text-sm">{p.description}</div>
          <div className="mt-2">
            <span className={pill}>tools.mode: {p.tools.mode}</span>
            <span className={pill}>sandbox_required: {String(p.execution.sandbox_required)}</span>
            <span className={pill}>egress: {p.execution.network_egress.mode}</span>
          </div>
          <div className="text-slate-400 text-sm mt-1">allow: {p.tools.allow.join(", ")}</div>
          <div className="text-red-400 text-sm">deny: {p.tools.deny.join(", ") || "(none)"}</div>
        </div>
      ))}
    </>
  );
}

function Matrix() {
  const [m] = useAsync<Record<string, string[]>>(API.matrix, []);
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Interaction matrix</h2>
      <table className="w-full text-sm">
        <thead><tr className="text-slate-400"><th className="text-left p-2">caller</th><th className="text-left p-2">may delegate to</th></tr></thead>
        <tbody>
          {Object.entries(m || {}).map(([k, v]) => (
            <tr key={k} className="border-t border-slate-950"><td className="p-2">{k}</td><td className="p-2">{v.join(", ") || "(no one)"}</td></tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Scope() {
  const [list, setList] = useAsync<any[]>(API.scope, []);
  const [target, setTarget] = useState("");
  const authorize = async () => {
    if (!target.trim()) return;
    await API.authorize(target.trim());
    setList(await API.scope());
    setTarget("");
  };
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Scope Authorization Gate</h2>
      <div className={`${card} mb-3`}>
        <div className="flex gap-2">
          <input className="bg-slate-700 rounded-lg px-2 py-1 flex-1" placeholder="target (e.g. example.com)" value={target} onChange={(e) => setTarget(e.target.value)} />
          <button className="bg-sky-400 text-sky-950 rounded-lg px-3 font-bold" onClick={authorize}>Authorize scope</button>
        </div>
        <div className="text-slate-400 text-sm mt-2">Nothing active runs against a target until it is authorized here.</div>
      </div>
      <table className="w-full text-sm">
        <thead><tr className="text-slate-400"><th className="text-left p-2">target</th><th className="text-left p-2">scopes</th><th className="text-left p-2">approved_by</th></tr></thead>
        <tbody>{(list || []).map((a) => <tr key={a.target} className="border-t border-slate-950"><td className="p-2">{a.target}</td><td className="p-2">{(a.scopes || []).join(", ")}</td><td className="p-2">{a.approved_by}</td></tr>)}</tbody>
      </table>
    </>
  );
}

function Audit() {
  const [ev] = useAsync<any[]>(() => API.audit(100), []);
  const detail = (e: any) => {
    if (e.type === "guardrail_decision") return `${e.decision?.effect} [${e.decision?.control}] ${e.action?.tool || e.action?.kind}`;
    if (e.type === "a2a_delegation") return `${e.effect} ${e.caller}→${e.callee}`;
    return e.tool || e.model || "";
  };
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Audit ledger</h2>
      <table className="w-full text-xs">
        <thead><tr className="text-slate-400"><th className="text-left p-2">ts</th><th className="text-left p-2">type</th><th className="text-left p-2">actor</th><th className="text-left p-2">detail</th></tr></thead>
        <tbody>{[...(ev || [])].reverse().map((e, i) => <tr key={i} className="border-t border-slate-950"><td className="p-2 text-slate-400">{String(e.ts).slice(0, 19)}</td><td className="p-2">{e.type}</td><td className="p-2">{e.actor}</td><td className="p-2">{detail(e)}</td></tr>)}</tbody>
      </table>
    </>
  );
}

function Evals() {
  const [r] = useAsync<any[]>(API.evals, []);
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Guardrail evals</h2>
      <table className="w-full text-sm">
        <thead><tr className="text-slate-400"><th className="text-left p-2">case</th><th className="text-left p-2">result</th><th className="text-left p-2">detail</th></tr></thead>
        <tbody>{(r || []).map((c) => <tr key={c.name} className="border-t border-slate-950"><td className="p-2">{c.name}</td><td className={`p-2 ${c.passed ? "text-green-400" : "text-red-400"}`}>{c.passed ? "PASS" : "FAIL"}</td><td className="p-2 text-slate-400">{c.detail}</td></tr>)}</tbody>
      </table>
    </>
  );
}

function Import() {
  const [yaml, setYaml] = useState("");
  const [out, setOut] = useState("");
  const validate = async () => {
    const r = await API.validate(yaml);
    setOut(r.ok ? `OK — role "${r.role}"${r.warnings?.length ? "\nwarnings:\n- " + r.warnings.join("\n- ") : ""}` : `INVALID:\n- ${(r.errors || []).join("\n- ")}`);
  };
  return (
    <>
      <h2 className="text-lg font-semibold mb-3">Agent import — validate an agent.yaml</h2>
      <div className={card}>
        <textarea className="bg-slate-700 rounded-lg p-2 w-full font-mono text-sm" rows={14} value={yaml} onChange={(e) => setYaml(e.target.value)} placeholder="paste agent.yaml here" />
        <div className="mt-2"><button className="bg-sky-400 text-sky-950 rounded-lg px-4 py-2 font-bold" onClick={validate}>Validate against schema</button></div>
        {out && <pre className="bg-slate-950 p-3 rounded-lg mt-2 whitespace-pre-wrap text-xs">{out}</pre>}
      </div>
    </>
  );
}
