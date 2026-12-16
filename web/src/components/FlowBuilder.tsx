"use client";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Agent, FlowYaml, Step } from "@/lib/types";
import { FlowDiagram } from "./FlowDiagram";
import { AgentCat } from "./ui";

type Kind = Step["type"];
export const STEP_TYPES: Record<Kind, { label: string; desc: string; agent: boolean }> = {
  manager: { label: "Gerente", desc: "Quebra o pedido em tarefas, distribui para o time e revisa o que volta.", agent: true },
  plan: { label: "Planejador", desc: "Escreve o plano que os próximos vão seguir.", agent: true },
  code: { label: "Programador", desc: "Altera o código com as ferramentas dele.", agent: true },
  harness: { label: "OpenHands", desc: "Um harness externo escreve o código.", agent: true },
  tests: { label: "Testes", desc: "Roda o pytest. Sem modelo.", agent: false },
  guardian: { label: "Guardião", desc: "Confere a definição de pronto das diretrizes (README, segredos, testes). Sem modelo.", agent: false },
  sandbox: { label: "Sandbox Docker", desc: "Sobe o app do projeto e confere se responde.", agent: false },
  review: { label: "Revisor", desc: "Aprova ou reprova o trabalho.", agent: true },
  agent: { label: "Agente livre", desc: "Qualquer gatinho, com o contexto que você escolher.", agent: true },
};
const ROUTE_LABEL: Record<string, string> = { next: "Depois vai para", on_pass: "Se passar", on_fail: "Se falhar", on_approve: "Se aprovar", on_reject: "Se reprovar" };
const routesOf = (st: Step): string[] => st.type === "agent" ? (st.verdict ? ["on_approve", "on_reject"] : ["next"])
  : ({ plan: ["next"], code: ["next"], harness: ["next"], manager: ["next"], guardian: ["on_pass", "on_fail"], tests: ["on_pass", "on_fail"], sandbox: ["on_pass", "on_fail"], review: ["on_approve", "on_reject"] } as Record<string, string[]>)[st.type];
const INCLUDES = [["plan", "o plano"], ["test_output", "saída dos testes"], ["review", "parecer anterior"], ["diff", "o diff"]];

function defaultStep(kind: Kind, agents: Agent[]): Step {
  const pick = (re: RegExp) => agents.find((a) => re.test(a.name))?.name ?? agents[0]?.name;
  const base: Step = { type: kind };
  if (kind === "manager") return { ...base, agent: pick(/gerente/), team: agents.filter((a) => !/gerente|concierge/.test(a.name)).slice(0, 2).map((a) => a.name), max_rounds: 4, max_tasks: 8 };
  if (kind === "plan") return { ...base, agent: pick(/planner|planejador/) };
  if (kind === "code") return { ...base, agent: pick(/dev-coder|codador|coder/) };
  if (kind === "harness") return { ...base, agent: pick(/dev-coder/), harness: "openhands" };
  if (kind === "review") return { ...base, agent: pick(/reviewer|revisor/) };
  if (kind === "agent") return { ...base, agent: agents[0]?.name, include: ["plan"] };
  return base;
}

export function FlowBuilder({ name, initial, agents, onSaved }: { name: string; initial: FlowYaml; agents: Agent[]; onSaved: () => void }) {
  const [doc, setDoc] = useState<FlowYaml>(initial), [sel, setSel] = useState<string | null>(initial.start ?? null);
  const [raw, setRaw] = useState(""), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [adding, setAdding] = useState(false);
  const byName = Object.fromEntries(agents.map((a) => [a.name, a]));
  const t = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => { setDoc(initial); setSel(initial.start ?? null); }, [initial]);
  useEffect(() => {   // valida enquanto você mexe
    clearTimeout(t.current);
    t.current = setTimeout(async () => {
      try { const r = await api<{ raw: string }>("/api/flow/validate", { doc }); setRaw(r.raw); setMsg(null); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    }, 400);
  }, [doc]);

  const names = Object.keys(doc.steps ?? {});
  const step = sel ? doc.steps[sel] : null;
  const setStep = (n: string, patch: Partial<Step>) => setDoc((d) => ({ ...d, steps: { ...d.steps, [n]: { ...d.steps[n], ...patch } } }));
  const target = (v?: string) => (v && (v === "end" || names.includes(v)) ? v : "end");

  const add = (kind: Kind) => {
    const baseName = { manager: "gerente", plan: "planejar", code: "programar", harness: "openhands", tests: "testar", guardian: "guardiao", sandbox: "sandbox", review: "revisar", agent: "agente" }[kind];
    let n = baseName, i = 2; while (doc.steps[n]) n = `${baseName}${i++}`;
    const st: Step = { ...defaultStep(kind, agents) };
    for (const r of routesOf(st)) (st as unknown as Record<string, string>)[r] = "end";
    if (sel && routesOf(doc.steps[sel])?.includes("next") && doc.steps[sel].next === "end") setStep(sel, { next: n });   // encaixa depois do passo escolhido
    setDoc((d) => ({ ...d, start: d.start && d.steps[d.start] ? d.start : n, steps: { ...d.steps, [n]: st } }));
    setSel(n); setAdding(false);
  };
  const remove = (n: string) => {
    const steps = Object.fromEntries(Object.entries(doc.steps).filter(([k]) => k !== n).map(([k, st]) => {
      const c = { ...st } as unknown as Record<string, unknown>;
      for (const r of ["next", "on_pass", "on_fail", "on_approve", "on_reject"]) if (c[r] === n) c[r] = "end";
      return [k, c as unknown as Step];
    }));
    setDoc((d) => ({ ...d, steps, start: d.start === n ? Object.keys(steps)[0] ?? "" : d.start })); setSel(null);
  };
  const rename = (old: string, neu: string) => {
    neu = neu.toLowerCase().replace(/[^a-z0-9_-]/g, ""); if (!neu || neu === old || doc.steps[neu]) return;
    const steps = Object.fromEntries(Object.entries(doc.steps).map(([k, st]) => {
      const c = { ...st } as unknown as Record<string, unknown>;
      for (const r of ["next", "on_pass", "on_fail", "on_approve", "on_reject"]) if (c[r] === old) c[r] = neu;
      return [k === old ? neu : k, c as unknown as Step];
    }));
    setDoc((d) => ({ ...d, steps, start: d.start === old ? neu : d.start })); setSel(neu);
  };
  const move = (n: string, dir: -1 | 1) => {
    const e = Object.entries(doc.steps), i = e.findIndex(([k]) => k === n), j = i + dir;
    if (j < 0 || j >= e.length) return; [e[i], e[j]] = [e[j], e[i]]; setDoc((d) => ({ ...d, steps: Object.fromEntries(e) }));
  };
  const save = async () => { try { await api("/api/flow", { name, doc }); setMsg({ ok: true, text: "Fluxo salvo. A próxima tarefa já usa." }); onSaved(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const lim = doc.limits ?? {};

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8 }}>
          <h2 style={{ margin: 0 }}>{name}</h2><span className="muted" style={{ fontSize: ".84rem" }}>clique num gatinho para configurar</span></div>
        <div className="diagram" style={{ marginTop: 10 }}><FlowDiagram doc={doc} agents={byName} selected={sel} onSelect={setSel} /></div>
      </section>

      <div className="fb">
        <section className="card fb-list">
          <h3>Passos</h3>
          {names.map((n, i) => (
            <div key={n} className={`fb-item ${sel === n ? "on" : ""}`} onClick={() => setSel(n)} role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSel(n)}>
              <AgentCat agents={byName} name={doc.steps[n].type === "tests" ? "tester" : doc.steps[n].type === "sandbox" ? "sandbox" : doc.steps[n].type === "guardian" ? "guardiao" : doc.steps[n].agent ?? ""} size={30} />
              <span style={{ minWidth: 0 }}><b>{n}</b><span className="muted">{STEP_TYPES[doc.steps[n].type]?.label}{doc.start === n ? " · começa aqui" : ""}</span></span>
              <span className="fb-move"><button className="btn ghost sm" onClick={(e) => { e.stopPropagation(); move(n, -1); }} disabled={i === 0} aria-label="subir">↑</button>
                <button className="btn ghost sm" onClick={(e) => { e.stopPropagation(); move(n, 1); }} disabled={i === names.length - 1} aria-label="descer">↓</button></span>
            </div>))}
          {adding ? (
            <div className="fb-types">{(Object.keys(STEP_TYPES) as Kind[]).map((k) => (
              <button key={k} type="button" className="tmpl" onClick={() => add(k)}><span><b>{STEP_TYPES[k].label}</b><span className="muted">{STEP_TYPES[k].desc}</span></span></button>))}
              <button className="btn ghost sm" onClick={() => setAdding(false)}>cancelar</button></div>
          ) : <button className="btn ghost" onClick={() => setAdding(true)}>+ Adicionar passo{sel ? ` depois de ${sel}` : ""}</button>}
          <div className="group" style={{ marginTop: 10 }}><b>Limites do fluxo</b>
            <div className="row">
              <label className="field">Voltas<input type="number" min={1} value={lim.max_iterations ?? 4} onChange={(e) => setDoc({ ...doc, limits: { ...lim, max_iterations: Number(e.target.value) } })} /></label>
              <label className="field">Teto US$<input type="number" step="0.05" value={lim.max_cost_usd ?? 0.3} onChange={(e) => setDoc({ ...doc, limits: { ...lim, max_cost_usd: Number(e.target.value) } })} /></label>
              <label className="field">Passos<input type="number" min={2} value={lim.max_steps ?? 40} onChange={(e) => setDoc({ ...doc, limits: { ...lim, max_steps: Number(e.target.value) } })} /></label>
            </div></div>
        </section>

        <section className="card fb-insp">
          {!step || !sel ? <p className="muted">Escolha um passo para configurar.</p> : (<>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
              <h3 style={{ margin: 0 }}>{STEP_TYPES[step.type]?.label}</h3>
              <div className="actions">{doc.start !== sel && <button className="btn ghost sm" onClick={() => setDoc({ ...doc, start: sel })}>Começar por aqui</button>}
                <button className="btn ghost sm" onClick={() => remove(sel)}>Remover passo</button></div></div>
            <p className="muted" style={{ marginTop: 4 }}>{STEP_TYPES[step.type]?.desc}</p>
            <div className="row">
              <label className="field">Nome do passo<input defaultValue={sel} key={sel} onBlur={(e) => rename(sel, e.target.value)} /></label>
              {STEP_TYPES[step.type]?.agent && (
                <label className="field">{step.type === "manager" ? "Quem gerencia" : "Gatinho"}<select value={step.agent ?? ""} onChange={(e) => setStep(sel, { agent: e.target.value })}>
                  {agents.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}</select></label>)}
            </div>

            {step.type === "manager" && (<>
              <div className="group" style={{ marginTop: 12 }}><b>Time (para quem o gerente distribui)</b>
                <div className="team">{agents.filter((a) => a.name !== step.agent).map((a) => {
                  const on = (step.team ?? []).includes(a.name);
                  return <button key={a.name} type="button" className={`member ${on ? "on" : ""}`} onClick={() => setStep(sel, { team: on ? (step.team ?? []).filter((x) => x !== a.name) : [...(step.team ?? []), a.name] })}>
                    <AgentCat agents={byName} name={a.name} size={34} /><span><b>{a.name}</b><span className="muted">{a.role}</span></span></button>;
                })}</div></div>
              <div className="row" style={{ marginTop: 12 }}>
                <label className="field">Rodadas de gestão<input type="number" min={1} max={10} value={step.max_rounds ?? 4} onChange={(e) => setStep(sel, { max_rounds: Number(e.target.value) })} /></label>
                <label className="field">Máximo de tarefas no quadro<input type="number" min={1} max={20} value={step.max_tasks ?? 8} onChange={(e) => setStep(sel, { max_tasks: Number(e.target.value) })} /></label>
              </div>
              <p className="muted" style={{ fontSize: ".84rem" }}>O gerente cria as tarefas num quadro, cada uma para um membro. O membro trabalha com as ferramentas dele e devolve o resultado; o gerente aceita ou manda refazer com um motivo. As tarefas aparecem ao vivo no job.</p>
            </>)}

            {step.type === "agent" && (<>
              <div className="group" style={{ marginTop: 12 }}><b>O que ele recebe</b><div className="pills">{INCLUDES.map(([k, l]) => {
                const on = (step.include ?? []).includes(k);
                return <button key={k} type="button" className={`pill ${on ? "on" : ""}`} onClick={() => setStep(sel, { include: on ? (step.include ?? []).filter((x) => x !== k) : [...(step.include ?? []), k] })}>{l}</button>;
              })}</div></div>
              <label className="field" style={{ marginTop: 10 }}>Instrução para este passo<textarea rows={2} value={step.instruction ?? ""} onChange={(e) => setStep(sel, { instruction: e.target.value })} style={{ fontFamily: "var(--sans)" }} /></label>
              <label className="check" style={{ marginTop: 8 }}><input type="checkbox" checked={!!step.verdict} onChange={(e) => {
                const v = e.target.checked; setStep(sel, v ? { verdict: true, on_approve: step.next ?? "end", on_reject: sel, next: undefined } : { verdict: false, next: step.on_approve ?? "end", on_approve: undefined, on_reject: undefined });
              }} /> ele julga (aprova ou reprova) e o fluxo segue conforme o veredito</label>
            </>)}

            <div className="group" style={{ marginTop: 14 }}><b>Para onde vai</b>
              <div className="row">{routesOf(step).map((r) => (
                <label key={r} className="field">{ROUTE_LABEL[r]}
                  <select value={target((step as unknown as Record<string, string>)[r])} onChange={(e) => setStep(sel, { [r]: e.target.value } as Partial<Step>)}>
                    {names.map((n) => <option key={n} value={n}>{n}{n === sel ? " (repete)" : ""}</option>)}<option value="end">Fim (pronto)</option></select></label>))}
              </div></div>
          </>)}
        </section>
      </div>

      <div className="row"><button className="btn fit" onClick={save} disabled={!!msg && !msg.ok}>Salvar fluxo</button>
        {msg && <div className={`msg ${msg.ok ? "" : "err"}`} style={{ marginTop: 0, flex: 1 }}>{msg.text}</div>}</div>
      <details className="card"><summary style={{ cursor: "pointer", fontWeight: 600 }}>Avançado: ver o YAML gerado</summary><pre className="mono" style={{ whiteSpace: "pre-wrap", marginTop: 10 }}>{raw}</pre></details>
    </div>
  );
}
