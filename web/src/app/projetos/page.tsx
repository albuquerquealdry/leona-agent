"use client";
import Link from "next/link";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, Gate, Project, ProjectsMeta } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";
import { ProjectForm } from "@/components/ProjectForm";
import { ProjectGuidelines } from "@/components/ProjectGuidelines";

export default function Projetos() {
  const list = useApi<Project[]>("/api/projects", 10000), meta = useApi<ProjectsMeta>("/api/projects/meta"), ag = useApi<Agent[]>("/api/agents");
  const agents = ag.data ?? [], byName = Object.fromEntries(agents.map((a) => [a.name, a]));
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const stop = async (name: string) => { await api(`/api/projects/${name}/stop`, {}); list.reload(); };
  const done = () => { setEditing(null); list.reload(); };
  return (
    <div className="page">
      <PageHead title="Projetos" lead="Cada projeto é um app com repositório próprio, requisitos e regras de autonomia. Os gatinhos constroem, testam e deixam o app rodando num sandbox Docker." cat={<Cat shape="box" pattern="stripes" accessory="hat" mood="happy" size={64} className="alive" />} />
      {list.error && <div className="callout"><span className="ic">!</span><span>{list.error}</span></div>}
      {editing === "new" && meta.data && <ProjectForm meta={meta.data} agents={agents} onSaved={done} onCancel={() => setEditing(null)} />}
      {editing === null && <div><button className="btn" onClick={() => setEditing("new")}>+ Novo projeto</button></div>}
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {(list.data ?? []).map((p) => editing === p.name && meta.data
          ? <ProjectForm key={p.name} initial={p} meta={meta.data} agents={agents} onSaved={done} onCancel={() => setEditing(null)} />
          : (
            <section className="card" key={p.name} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "baseline" }}>
                <h2 style={{ margin: 0 }}>{p.name}</h2>
                <span className="tag">nível {p.level} · {p.level_label}</span>
                {p.app.running ? <span className="tag solid"><span className="dot fill" />no ar</span> : <span className="tag line">app parado</span>}
              </div>
              <p className="muted" style={{ margin: 0 }}>{p.description || "sem descrição"}</p>
              <div className="chips">
                {(["plan", "sandbox", "deliver"] as Gate[]).map((g) => <span key={g} className={`tag ${p.gates[g] ? "" : "line"}`}>{p.gates[g] ? "pede aprovação: " : "automático: "}{meta.data?.gate_labels[g] ?? g}</span>)}
              </div>
              <ol style={{ margin: 0, paddingLeft: 20 }}>{p.requirements.map((r, i) => <li key={i}><b className="mono">{r.id}</b> {r.text}{r.accept && <span className="muted"> · aceite: {r.accept}</span>}</li>)}</ol>
              {p.team?.length > 0 ? (
                <div className="team-view">
                  <span className="team-mgr">{byName[p.manager] && <Cat {...byName[p.manager].cat} size={34} />}<span><b>{p.manager}</b><span className="muted"> distribui</span></span></span>
                  {p.team.map((m) => (
                    <span key={m.agente} className="team-chip">
                      {byName[m.agente] && <Cat {...byName[m.agente].cat} size={34} />}
                      <span><b>{m.papel}</b> · {m.agente}<br /><span className="mono faint">{m.area.join(", ") || "projeto todo"} · {m.motor}</span></span>
                    </span>))}
                </div>
              ) : <span className="muted" style={{ fontSize: ".84rem" }}>Sem time: um programador faz tudo (fluxo {p.flow}). Em Editar você monta o time.</span>}
              <div className="mono faint">{p.path} · porta {p.port} · fluxo {p.flow}</div>
              <div className="actions">
                <Link className="btn sm" href={`/#project=${p.name}`}>Nova tarefa neste projeto</Link>
                {p.app.url && <a className="btn ghost sm" href={p.app.url} target="_blank" rel="noopener noreferrer">Abrir app ↗</a>}
                {p.app.running && <button className="btn ghost sm" onClick={() => stop(p.name)}>Parar o app</button>}
                <button className="btn ghost sm" onClick={() => setEditing(p.name)}>Editar</button>
              </div>
              <ProjectGuidelines name={p.name} />
            </section>
          ))}
        {list.data?.length === 0 && editing !== "new" && <div className="card empty"><Cat shape="round" mood="sleep" size={84} /><p style={{ margin: 0 }}>Nenhum projeto ainda. Crie o primeiro e descreva o que ele precisa fazer.</p></div>}
      </div>
    </div>
  );
}
