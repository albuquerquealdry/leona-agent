"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, FlowDoc, FlowInfo, FlowYaml } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";
import { FlowDiagram } from "@/components/FlowDiagram";

export default function Fluxos() {
  const list = useApi<FlowInfo[]>("/api/flows"), ag = useApi<Agent[]>("/api/agents");
  const [sel, setSel] = useState("dev"), [raw, setRaw] = useState(""), [parsed, setParsed] = useState<FlowYaml | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [newName, setNewName] = useState("");
  const agents = useMemo(() => Object.fromEntries((ag.data ?? []).map((a) => [a.name, a])), [ag.data]);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const open = async (name: string) => {
    try { const f = await api<FlowDoc>(`/api/flow?name=${encodeURIComponent(name)}`); setSel(name); setRaw(f.raw); setParsed(f.steps); setMsg(null); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  useEffect(() => { open("dev"); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const edit = (text: string) => {
    setRaw(text); clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try { const r = await api<{ steps: FlowYaml }>("/api/flow/validate", { raw: text }); setParsed(r.steps); setMsg(null); }
      catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    }, 450);
  };
  const save = async () => { try { await api("/api/flow", { name: sel, raw }); setMsg({ ok: true, text: "Fluxo válido e salvo. A próxima rodada já usa." }); list.reload(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const create = async () => { try { await api("/api/flows", { name: newName }); setNewName(""); await list.reload(); await open(newName); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const remove = async () => { if (!confirm(`Apagar o fluxo ${sel}?`)) return; try { await api(`/api/flows/${sel}/delete`, {}); await list.reload(); await open("dev"); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const addStep = () => edit(raw.replace(/\s*$/, "\n") + `  novo_passo:\n    type: agent\n    agent: ${Object.keys(agents)[0] ?? "planner"}\n    include: [plan]\n    output: notas\n    next: end\n`);

  const lim = parsed?.limits;
  return (
    <div className="page">
      <PageHead title="Fluxos" lead="O caminho que uma tarefa percorre: quem faz cada passo e para onde ela vai quando dá certo ou errado. O desenho acompanha o que você escreve." cat={<Cat shape="box" accessory="magnifier" mood="idle" size={64} />} />
      <div className="pills">
        {(list.data ?? []).map((f) => <button key={f.name} className={`pill ${f.name === sel ? "on" : ""}`} onClick={() => open(f.name)}>{f.name}</button>)}
        <input value={newName} onChange={(e) => setNewName(e.target.value.toLowerCase())} placeholder="novo-fluxo" style={{ width: 160 }} />
        <button className="btn ghost sm" onClick={create} disabled={!newName}>+ Criar</button>
      </div>
      <section className="card">
        <h2>{sel} <span className="muted" style={{ fontSize: ".9rem", fontWeight: 400 }}>· até {lim?.max_iterations ?? 4} voltas, US$ {lim?.max_cost_usd ?? 0.3}, {lim?.max_steps ?? 40} passos</span></h2>
        <div className="diagram">{parsed && <FlowDiagram doc={parsed} agents={agents} />}</div>
      </section>
      <section className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 style={{ margin: 0 }} className="mono">flows/{sel}.yaml</h2>
        <textarea rows={24} value={raw} onChange={(e) => edit(e.target.value)} spellCheck={false} aria-label="YAML do fluxo" />
        <div className="row"><button className="btn fit" onClick={save}>Validar e salvar</button><button className="btn ghost fit" onClick={addStep}>+ Passo com gatinho</button>{sel !== "dev" && <button className="btn ghost fit" onClick={remove}>Apagar fluxo</button>}</div>
        {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
      </section>
    </div>
  );
}
