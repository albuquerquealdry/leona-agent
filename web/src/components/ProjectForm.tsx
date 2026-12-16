"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Agent, Gate, Project, ProjectsMeta, Requirement, TeamMember } from "@/lib/types";
import { TeamEditor } from "@/components/TeamEditor";

const GATES: Gate[] = ["plan", "sandbox", "deliver"];

export function ProjectForm({ initial, meta, agents, onSaved, onCancel }: { initial?: Project; meta: ProjectsMeta; agents: Agent[]; onSaved: () => void; onCancel?: () => void }) {
  const isNew = !initial;
  const [name, setName] = useState(initial?.name ?? ""), [desc, setDesc] = useState(initial?.description ?? "");
  const [reqs, setReqs] = useState<Requirement[]>(initial?.requirements?.length ? initial.requirements : [{ text: "", accept: "" }]);
  const [level, setLevel] = useState(initial?.level ?? 1), [gates, setGates] = useState<Record<Gate, boolean>>(initial?.gates ?? meta.levels["1"].gates);
  const [team, setTeam] = useState<TeamMember[]>(initial?.team ?? []);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [busy, setBusy] = useState(false);

  const pickLevel = (l: number) => { setLevel(l); setGates({ ...meta.levels[String(l)].gates }); };
  const overrides = Object.fromEntries(GATES.filter((g) => gates[g] !== meta.levels[String(level)].gates[g]).map((g) => [g, gates[g]]));
  const setReq = (i: number, patch: Partial<Requirement>) => setReqs((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const save = async () => {
    setBusy(true);
    try {
      const body = { name, description: desc, level, overrides, requirements: reqs.filter((r) => r.text.trim()),
        team: team.map((m) => ({ ...m, area: m.area.map((a) => a.trim()).filter(Boolean) })) };
      await api(isNew ? "/api/projects" : `/api/projects/${initial!.name}`, body);
      setMsg({ ok: true, text: isNew ? "Projeto criado." : "Salvo." }); onSaved();
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(false);
  };

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <h2 style={{ margin: 0 }}>{isNew ? "Novo projeto" : `Editar ${initial!.name}`}</h2>
      <div className="row">
        {isNew && <label className="field">Nome (minúsculas, sem espaço)<input value={name} onChange={(e) => setName(e.target.value.toLowerCase().trim())} placeholder="ex: site-teclados" /></label>}
        <label className="field" style={{ flex: 2 }}>O que é este projeto<input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="ex: loja de teclados mecânicos, moderna" /></label>
      </div>

      <div className="group"><b>Requisitos</b>
        <span className="muted" style={{ fontSize: ".84rem" }}>Cada requisito vira pelo menos um teste. O critério de aceite diz como saber que está pronto.</span>
        {reqs.map((r, i) => (
          <div className="row" key={i} style={{ alignItems: "center" }}>
            <span className="mono faint fit" style={{ width: 28 }}>R{i + 1}</span>
            <input style={{ flex: 2 }} value={r.text} onChange={(e) => setReq(i, { text: e.target.value })} placeholder="o que o app precisa fazer" aria-label={`requisito ${i + 1}`} />
            <input value={r.accept} onChange={(e) => setReq(i, { accept: e.target.value })} placeholder="critério de aceite (opcional)" aria-label={`aceite ${i + 1}`} />
            <button className="btn ghost sm fit" onClick={() => setReqs((x) => x.filter((_, j) => j !== i))} aria-label={`remover requisito ${i + 1}`}>×</button>
          </div>
        ))}
        <div><button className="btn ghost sm" onClick={() => setReqs((x) => [...x, { text: "", accept: "" }])}>+ Requisito</button></div>
      </div>

      <TeamEditor team={team} setTeam={setTeam} agents={agents} motors={meta.motors} manager={initial?.manager ?? "gerente"} />

      <div className="group"><b>Autonomia</b>
        <div className="seg">{[0, 1, 2, 3].map((l) => (
          <button key={l} type="button" className={l === level ? "on" : ""} onClick={() => pickLevel(l)} aria-pressed={l === level}>
            <span style={{ fontWeight: 600 }}>Nível {l}</span><span className="muted">{meta.levels[String(l)].label}</span>
          </button>))}
        </div>
        <span className="muted" style={{ fontSize: ".84rem" }}>Pedir a minha aprovação antes de:</span>
        <div className="row" style={{ gap: "6px 22px" }}>{GATES.map((g) => (
          <label className="check" key={g} style={{ flex: "none", minWidth: 0 }}>
            <input type="checkbox" checked={gates[g]} onChange={(e) => setGates((p) => ({ ...p, [g]: e.target.checked }))} />{meta.gate_labels[g]}
          </label>))}
        </div>
        {Object.keys(overrides).length > 0 && <span className="tag line" style={{ alignSelf: "flex-start" }}>nível {level} com ajuste fino</span>}
        <span className="muted" style={{ fontSize: ".84rem" }}>Em qualquer nível valem os tetos de custo e de iterações. A entrega é a mescla do trabalho na branch main do projeto.</span>
      </div>

      <div className="row"><button className="btn fit" disabled={busy || (isNew && !name)} onClick={save}>{isNew ? "Criar projeto" : "Salvar"}</button>{onCancel && <button className="btn ghost fit" onClick={onCancel}>Cancelar</button>}</div>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </div>
  );
}
