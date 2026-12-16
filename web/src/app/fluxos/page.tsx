"use client";
import { useEffect, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, FlowDoc, FlowInfo } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";
import { FlowBuilder } from "@/components/FlowBuilder";

export default function Fluxos() {
  const list = useApi<FlowInfo[]>("/api/flows"), ag = useApi<Agent[]>("/api/agents");
  const [sel, setSel] = useState("dev"), [doc, setDoc] = useState<FlowDoc | null>(null), [newName, setNewName] = useState(""), [msg, setMsg] = useState("");
  const open = async (name: string) => { try { setDoc(await api<FlowDoc>(`/api/flow?name=${encodeURIComponent(name)}`)); setSel(name); setMsg(""); } catch (e) { setMsg((e as Error).message); } };
  useEffect(() => { open(new URLSearchParams(location.hash.slice(1)).get("flow") ?? "dev"); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const create = async () => { try { await api("/api/flows", { name: newName }); setNewName(""); await list.reload(); await open(newName); } catch (e) { setMsg((e as Error).message); } };
  const remove = async () => { if (!confirm(`Apagar o fluxo ${sel}?`)) return; try { await api(`/api/flows/${sel}/delete`, {}); await list.reload(); await open("dev"); } catch (e) { setMsg((e as Error).message); } };
  return (
    <div className="page" style={{ maxWidth: 1180 }}>
      <PageHead title="Fluxos" lead="Monte o caminho de uma tarefa com cliques: quem planeja, quem gerencia o time, quem programa, como testa e quem revisa. Um passo Gerente quebra o pedido em tarefas e distribui." cat={<Cat shape="box" accessory="magnifier" mood="idle" size={64} />} />
      <div className="pills">
        {(list.data ?? []).map((f) => <button key={f.name} className={`pill ${f.name === sel ? "on" : ""}`} onClick={() => open(f.name)}>{f.name}</button>)}
        <input value={newName} onChange={(e) => setNewName(e.target.value.toLowerCase())} placeholder="novo-fluxo" style={{ width: 160 }} />
        <button className="btn ghost sm" onClick={create} disabled={!newName}>+ Criar</button>
        {sel !== "dev" && <button className="btn ghost sm" onClick={remove}>Apagar este fluxo</button>}
      </div>
      {msg && <div className="msg err">{msg}</div>}
      {doc && ag.data && <FlowBuilder key={sel} name={sel} initial={doc.steps} agents={ag.data.filter((a) => a.name !== "concierge")} onSaved={() => list.reload()} />}
    </div>
  );
}
