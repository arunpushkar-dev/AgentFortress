import { useEffect, useRef, useState } from "react";
import { API, Fte, IconItem } from "./api";

// The AgentFortress SPA, styled as a messaging app: a left panel of AI FTEs
// (avatar + role + one-line role description), a chat panel on the right, and an
// icon picker so each agent's avatar can be changed from the icon library.
// Fortress screens (guardrails, matrix, scope, audit, evals, import) live in the
// left panel's lower section. It talks only to the JSON API; the same guardrail
// engine enforces server-side.

type Msg =
  | { who: "in" | "out" | "meta"; text: string }
  | { who: "tool"; tool: string; allowed: boolean; text: string };

const FORTRESS: [string, string][] = [
  ["Prompt Security", "🧱"], ["Guardrails", "🛡"], ["Interaction Matrix", "🔗"], ["Scope", "🎯"],
  ["Audit", "📜"], ["Evals", "🧪"], ["Import", "📦"],
];

const CONTROL_LABELS: Record<string, string> = {
  hidden_prompt_detection: "Hidden Prompt Detection", policy_injection: "Policy Injection Detection",
  jailbreak_detection: "Jailbreak Detection", system_prompt_isolation: "System Prompt Isolation",
  instruction_locking: "Instruction Locking", context_boundaries: "Context Boundary Enforcement",
  role_separation: "Role Separation", prompt_rewriting: "Prompt Rewriting Validation",
  template_validation: "Prompt Template Validation",
};

export default function App() {
  const [ftes, setFtes] = useState<Fte[]>([]);
  const [icons, setIcons] = useState<IconItem[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [view, setView] = useState<string>("agent");
  const [q, setQ] = useState("");
  const [picker, setPicker] = useState<Fte | null>(null);

  useEffect(() => {
    API.ftes().then((f: Fte[]) => { setFtes(f); if (f[0]) setSel(f[0].folder); }).catch(() => {});
    API.icons().then(setIcons).catch(() => {});
  }, []);

  const chooseIcon = async (fte: Fte, file: string) => {
    await API.setIcon(fte.folder, file);
    setFtes((prev) => prev.map((x) => (x.folder === fte.folder ? { ...x, icon_url: `/icons/${file}`, icon_file: file } : x)));
    setPicker(null);
  };

  const agent = ftes.find((f) => f.folder === sel) || null;
  const shown = ftes.filter((f) => !q || f.role.toLowerCase().includes(q.toLowerCase()) || (f.intent || "").toLowerCase().includes(q.toLowerCase()));

  return (
    <div className="flex h-screen overflow-hidden bg-white text-[#111114]">
      {/* left panel */}
      <aside className="w-[320px] min-w-[280px] bg-[#f6f6f8] border-r border-[#e6e6ea] flex flex-col">
        <div className="p-3.5 pb-2">
          <div className="flex items-center gap-2 font-bold text-[15px] mb-2.5 px-1">🏰 AgentFortress <span className="font-normal text-[#8a8a90] text-xs">· the fortress</span></div>
          <input className="w-full bg-[#ececf0] rounded-[10px] px-3 py-2 text-[13px] outline-none" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="flex-1 overflow-y-auto px-2">
          <div className="text-[11px] uppercase tracking-wide text-[#8a8a90] px-2.5 pt-2.5 pb-1">AI FTEs</div>
          {shown.map((f) => (
            <div key={f.folder} onClick={() => { setSel(f.folder); setView("agent"); }}
              className={`flex gap-3 items-center px-2.5 py-2 rounded-xl cursor-pointer ${view === "agent" && sel === f.folder ? "bg-[#e7e7fb]" : "hover:bg-[#ececf1]"}`}>
              <Avatar fte={f} size={40} />
              <div className="flex-1 min-w-0">
                <div className="font-semibold text-sm flex justify-between gap-1.5">{f.role}<span className={`font-normal text-[11px] whitespace-nowrap ${f.role === "Manager" ? "text-[#6c5cf0] font-semibold" : "text-[#8a8a90]"}`}>{f.role === "Manager" ? "orchestrator" : f.guardrail_profile}</span></div>
                <div className="text-[#8a8a90] text-[12.5px] truncate">{desc(f)}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="border-t border-[#e6e6ea] p-2">
          <div className="flex gap-2.5 items-center px-3 py-2 text-[#8a8a90]">
            <span className="w-[26px] h-[26px] rounded-full bg-[#6c5cf0] text-white flex items-center justify-center text-xs font-bold">OP</span> Operator
          </div>
        </div>
      </aside>

      {/* main panel: fortress nav on the RIGHT panel, then chat / fortress view */}
      <main className="flex-1 flex flex-col min-w-0">
        <div className="flex gap-1.5 overflow-x-auto px-4 py-2.5 border-b border-[#e6e6ea] bg-[#fbfbfd]">
          {FORTRESS.map(([name, ic]) => (
            <button key={name} onClick={() => setView(name)}
              className={`whitespace-nowrap border rounded-full px-3.5 py-1.5 text-[13px] flex gap-1.5 items-center ${view === name ? "bg-[#6c5cf0] text-white border-[#6c5cf0]" : "bg-white border-[#e6e6ea] hover:bg-[#ececf1]"}`}>
              <span>{ic}</span> {name}
            </button>
          ))}
        </div>
        <div className="flex-1 flex flex-col min-h-0">
          {view === "agent" && agent ? <Chat fte={agent} all={ftes} onChangeIcon={() => setPicker(agent)} /> : <FortressView name={view} />}
        </div>
      </main>

      {picker && <IconPicker fte={picker} icons={icons} onPick={chooseIcon} onClose={() => setPicker(null)} />}
    </div>
  );
}

function desc(f: Fte) {
  const s = (f.intent || "").replace(/\s+/g, " ").trim().split(". ")[0];
  return s.length > 64 ? s.slice(0, 64) + "…" : s;
}

function Avatar({ fte, size }: { fte: Fte; size: number }) {
  const s = { width: size, height: size, flex: `0 0 ${size}px` } as React.CSSProperties;
  if (fte.icon_url) return <img style={s} className="rounded-full object-cover bg-[#dcdce4]" src={fte.icon_url} alt="" />;
  return <div style={s} className="rounded-full bg-[#dcdce4] flex items-center justify-center text-xl">{fte.icon || "🧩"}</div>;
}

function Chat({ fte, all, onChangeIcon }: { fte: Fte; all: Fte[]; onChangeIcon: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [task, setTask] = useState("");
  const [busy, setBusy] = useState(false);
  const bodyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let intro: string;
    if (fte.role === "Manager") {
      const team = all.filter((x) => x.role !== "Manager");
      const callable = team.filter((x) => x.callable_by_peers).map((x) => x.role);
      intro = `🧭 I'm the Manager — your orchestrator.\nTell me what you want to accomplish and I'll activate the right agent(s) for you.\n\n`
        + (team.length ? `I currently know ${team.length} agent(s).` : `No specialist agents yet — add one and I'll know about it automatically.`)
        + (callable.length ? `\nI can activate: ${callable.join(", ")}.` : "")
        + `\n\nWhenever a new agent is added to the harness, I'm told its role and purpose automatically.`;
    } else {
      intro = `${fte.icon || ""} I'm the ${fte.role}.\n${(fte.intent || "").trim()}\n\nGuardrail profile: ${fte.guardrail_profile}. Tools: ${(fte.tools || []).join(", ") || "none"}.`;
    }
    setMsgs([{ who: "in", text: intro }]);
  }, [fte.folder]);

  useEffect(() => { bodyRef.current?.scrollTo(0, bodyRef.current.scrollHeight); }, [msgs]);

  const send = async () => {
    const t = task.trim(); if (!t || busy) return;
    setTask(""); setBusy(true);
    setMsgs((m) => [...m, { who: "out", text: t }, { who: "meta", text: `${fte.role} is thinking…` }]);
    try {
      const r = await API.run(fte.role, t);
      const tools: Msg[] = (r.tool_calls || []).map((c: any) => ({ who: "tool", tool: c.tool, allowed: c.allowed, text: (c.observation || "").slice(0, 300) }));
      setMsgs((m) => [...m.filter((x) => !("text" in x && x.text.endsWith("is thinking…"))), ...tools, { who: "in", text: r.final || "(no response)" }]);
    } catch {
      setMsgs((m) => [...m.filter((x) => !("text" in x && x.text.endsWith("is thinking…"))), { who: "in", text: "⚠️ Could not reach a live backend. Configure one (Ollama/OpenAI/Kimi) or try the offline demo: `agentfortress demo example.com`." }]);
    } finally { setBusy(false); }
  };

  return (
    <>
      <div className="flex items-center gap-3 px-5 py-3 border-b border-[#e6e6ea]">
        <div className="cursor-pointer" onClick={onChangeIcon}><Avatar fte={fte} size={34} /></div>
        <div className="flex-1 min-w-0">
          <div className="font-bold">{fte.role}</div>
          <div className="text-[#8a8a90] text-xs">{fte.guardrail_profile} · {(fte.tools || []).length} tools · backend: {fte.backend || "not set"}</div>
        </div>
        <button onClick={onChangeIcon} className="border border-[#e6e6ea] bg-white rounded-[9px] px-3 py-1.5 text-[12.5px] hover:bg-[#ececf1]">Change icon</button>
      </div>
      <div ref={bodyRef} className="flex-1 overflow-y-auto px-6 py-5" style={{ paddingRight: "16%" }}>
        <div className="text-center text-[#8a8a90] text-xs my-3.5">{fte.role} · AI FTE</div>
        {msgs.map((m, i) => <Bubble key={i} m={m} />)}
      </div>
      <div className="border-t border-[#e6e6ea] px-5 py-3 flex gap-2.5 items-center">
        <button className="w-[34px] h-[34px] rounded-full border border-[#e6e6ea] bg-white text-lg text-[#666]">+</button>
        <input className="flex-1 border border-[#e6e6ea] rounded-[20px] px-4 py-2.5 outline-none" placeholder={`Message ${fte.role}`}
          value={task} onChange={(e) => setTask(e.target.value)} onKeyDown={(e) => e.key === "Enter" && send()} />
        <button disabled={busy} onClick={send} className="w-[38px] h-[38px] rounded-full bg-[#6c5cf0] text-white disabled:opacity-50">➤</button>
      </div>
    </>
  );
}

function Bubble({ m }: { m: Msg }) {
  if (m.who === "meta") return <div className="text-[#8a8a90] text-[11.5px] text-center my-2">{m.text}</div>;
  if (m.who === "tool")
    return (
      <div className="flex my-1.5">
        <div className={`max-w-[78%] rounded-xl px-3 py-2 text-[12.5px] text-[#444] border ${m.allowed ? "bg-[#f2f2f6] border-[#e6e6ea]" : "bg-[#fdecef] border-[#f2c0c8]"}`}>
          <b>🔧 {m.tool}</b> <span className={m.allowed ? "text-[#1a9e5c]" : "text-[#d1435b]"}>{m.allowed ? "allowed" : "DENIED"}</span><br />{m.text}
        </div>
      </div>
    );
  const out = m.who === "out";
  return (
    <div className={`flex my-2 ${out ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[78%] px-3.5 py-2.5 rounded-[18px] whitespace-pre-wrap break-words ${out ? "bg-[#111114] text-white rounded-br-md" : "bg-[#eaeaec] text-[#111114] rounded-bl-md"}`}>{m.text}</div>
    </div>
  );
}

function IconPicker({ fte, icons, onPick, onClose }: { fte: Fte; icons: IconItem[]; onPick: (f: Fte, file: string) => void; onClose: () => void }) {
  return (
    <div className="fixed inset-0 bg-black/35 flex items-center justify-center z-50" onClick={onClose}>
      <div className="bg-white rounded-2xl p-5 w-[min(560px,92vw)] max-h-[80vh] overflow-auto" onClick={(e) => e.stopPropagation()}>
        <button onClick={onClose} className="float-right bg-[#eee] rounded-lg px-3 py-1.5">Close</button>
        <h3 className="m-0">Choose an icon for {fte.role}</h3>
        <div className="text-[#8a8a90] text-[13px] mb-3.5">Pick any avatar from the icon library. The choice is saved for this agent.</div>
        <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(84px,1fr))" }}>
          {icons.map((ic) => {
            const cur = fte.icon_url?.endsWith("/" + ic.file);
            return (
              <button key={ic.file} onClick={() => onPick(fte, ic.file)}
                className={`rounded-[14px] p-2.5 flex flex-col items-center gap-1.5 border-2 ${cur ? "border-[#6c5cf0] bg-[#ece9ff]" : "border-transparent bg-[#f4f4f8] hover:border-[#6c5cf0]"}`}>
                <img src={ic.url} alt="" className="w-14 h-14 rounded-full object-cover" />
                <span className="text-[11px] text-[#8a8a90]">{ic.file}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function FortressView({ name }: { name: string }) {
  const [data, setData] = useState<any>(null);
  useEffect(() => {
    const load: Record<string, () => Promise<any>> = {
      Guardrails: API.guardrails, "Interaction Matrix": API.matrix, Scope: API.scope,
      Audit: () => API.audit(100), Evals: API.evals, Import: async () => ({ import: true }),
    };
    (load[name] || (async () => null))().then(setData).catch(() => setData(null));
  }, [name]);

  if (name === "Prompt Security") return <PromptSecurity />;

  return (
    <div className="p-6 overflow-y-auto">
      <h2 className="text-lg font-semibold mb-3.5">{name}</h2>
      {name === "Guardrails" && (data || []).map((p: any) => (
        <div key={p.name} className="bg-[#fafafd] border border-[#e6e6ea] border-l-4 border-l-[#6c5cf0] rounded-xl p-3.5 mb-3">
          <b>{p.name}</b><div className="text-[#8a8a90]">{p.description}</div>
          <div className="mt-1.5 text-sm text-[#8a8a90]">allow: {(p.tools?.allow || []).join(", ")}</div>
          <div className="text-[#d1435b] text-sm">deny: {(p.tools?.deny || []).join(", ") || "(none)"}</div>
        </div>
      ))}
      {name === "Interaction Matrix" && data && <Table head={["caller", "may delegate to"]} rows={Object.entries(data).map(([k, v]: any) => [k, (v || []).join(", ") || "(no one)"])} />}
      {name === "Scope" && <ScopeView data={data} />}
      {name === "Audit" && <AuditView data={data} />}
      {name === "Evals" && <Table head={["case", "result", "detail"]} rows={(data || []).map((c: any) => [c.name, c.passed ? "PASS" : "FAIL", c.detail])} />}
      {name === "Import" && <ImportView />}
    </div>
  );
}

function PromptSecurity() {
  const [ps, setPs] = useState<any>(null);
  const [ftes, setFtes] = useState<Fte[]>([]);
  useEffect(() => {
    API.promptSecurity().then(setPs).catch(() => setPs(null));
    API.ftes().then(setFtes).catch(() => setFtes([]));
  }, []);
  if (!ps) return <div className="p-6">loading…</div>;
  return (
    <div className="p-6 overflow-y-auto">
      <h2 className="text-lg font-semibold mb-3.5">Prompt Security</h2>
      <div className="bg-[#fafafd] border border-[#e6e6ea] border-l-4 border-l-[#d1435b] rounded-xl p-3.5 mb-4">
        <b>Fortress Controls</b>{" "}
        <span className="text-[11px] bg-[#efeff4] rounded-full px-2 py-0.5">enforced · administrator-controlled</span>
        <div className="text-[#8a8a90] text-sm mt-1 mb-2">
          Mandatory controls cannot be disabled by an agent or a profile. Master: {ps.enabled ? "enabled" : "disabled"} · fail-closed: {String(ps.fail_closed)}
        </div>
        <Table head={["control", "status", "action", "mandatory"]}
          rows={Object.entries(ps.controls).map(([k, c]: any) => [
            CONTROL_LABELS[k] || k, c.enabled ? "✓ on" : "✗ off", c.action, c.mandatory ? "🔒 yes" : "no",
          ])} />
      </div>
      <div className="bg-[#fafafd] border border-[#e6e6ea] border-l-4 border-l-[#6c5cf0] rounded-xl p-3.5">
        <b>Agent Configuration</b>{" "}
        <span className="text-[11px] bg-[#efeff4] rounded-full px-2 py-0.5">agent-defined · requests</span>
        <div className="text-[#8a8a90] text-sm mt-1 mb-2">The agent declares; the Fortress decides. Requested context must be a subset of what the profile permits.</div>
        <Table head={["agent", "role", "protected instructions", "requested context", "rewrite ops"]}
          rows={ftes.map((f: any) => [
            `${f.icon || ""} ${f.role}`, f.prompt?.role || "",
            (f.prompt?.protected_instructions || []).join(", ") || "none",
            (f.prompt?.requested_context || []).join(", ") || "none",
            (f.prompt?.rewriting?.enabled ? f.prompt.rewriting.allowed_operations : []).join(", ") || "—",
          ])} />
      </div>
    </div>
  );
}

function Table({ head, rows }: { head: string[]; rows: any[][] }) {
  return (
    <table className="w-full text-sm"><thead><tr className="text-[#8a8a90]">{head.map((h) => <th key={h} className="text-left p-2">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-[#e6e6ea]">{r.map((c, j) => <td key={j} className="p-2">{String(c)}</td>)}</tr>)}</tbody></table>
  );
}

function ScopeView({ data }: { data: any }) {
  const [t, setT] = useState("");
  const auth = async () => { if (t.trim()) { await API.authorize(t.trim()); location.reload(); } };
  return (
    <>
      <div className="flex gap-2 mb-3">
        <input className="flex-1 bg-[#ececf0] rounded-[10px] px-3 py-2" placeholder="target (e.g. example.com)" value={t} onChange={(e) => setT(e.target.value)} />
        <button className="bg-[#6c5cf0] text-white rounded-[9px] px-4 font-semibold" onClick={auth}>Authorize</button>
      </div>
      <Table head={["target", "scopes", "approved_by"]} rows={(data || []).map((a: any) => [a.target, (a.scopes || []).join(", "), a.approved_by])} />
    </>
  );
}

function AuditView({ data }: { data: any }) {
  const detail = (e: any) => e.type === "guardrail_decision" ? `${e.decision?.effect} [${e.decision?.control}] ${e.action?.tool || e.action?.kind}`
    : e.type === "a2a_delegation" ? `${e.effect} ${e.caller}→${e.callee}` : e.tool || e.model || "";
  return <Table head={["ts", "type", "actor", "detail"]} rows={[...(data || [])].reverse().map((e: any) => [String(e.ts).slice(0, 19), e.type, e.actor, detail(e)])} />;
}

function ImportView() {
  const [yaml, setYaml] = useState("");
  const [out, setOut] = useState("");
  const val = async () => {
    const r = await API.validate(yaml);
    setOut(r.ok ? `OK — role "${r.role}"${r.warnings?.length ? "\nwarnings:\n- " + r.warnings.join("\n- ") : ""}` : `INVALID:\n- ${(r.errors || []).join("\n- ")}`);
  };
  return (
    <div className="bg-[#fafafd] border border-[#e6e6ea] rounded-xl p-3.5">
      <textarea className="w-full border border-[#e6e6ea] rounded-[10px] p-2.5 font-mono text-sm" rows={12} value={yaml} onChange={(e) => setYaml(e.target.value)} placeholder="paste agent.yaml here" />
      <div className="mt-2"><button className="bg-[#6c5cf0] text-white rounded-[9px] px-4 py-2 font-semibold" onClick={val}>Validate against schema</button></div>
      {out && <pre className="bg-[#f4f4f8] border border-[#e6e6ea] p-3 rounded-[10px] mt-2.5 whitespace-pre-wrap text-[12.5px]">{out}</pre>}
    </div>
  );
}
