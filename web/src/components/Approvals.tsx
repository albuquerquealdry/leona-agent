"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, Approval } from "@/lib/types";
import { AgentCat } from "./ui";

/** Ações que um gatinho PROPÔS e que só acontecem se você aprovar (escrita externa, ex: criar issue no GitHub). */
export function Approvals({ agents }: { agents: Record<string, Agent> }) {
  const list = useApi<Approval[]>("/api/approvals", 8000);
  const [busy, setBusy] = useState<number | null>(null), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const items = list.data ?? [];
  if (!items.length && !msg) return null;
  const act = async (id: number, what: "approve" | "reject") => {
    if (what === "approve" && !confirm("Executar esta ação agora, com a sua credencial?")) return;
    setBusy(id); setMsg(null);
    try {
      const r = await api<{ ok: boolean; result?: string }>(`/api/approvals/${id}/${what}`, {});
      setMsg({ ok: r.ok !== false, text: what === "approve" ? (r.result ?? "feito") : "Recusada. Nada foi executado." });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(null); list.reload();
  };
  return (
    <section className="card" style={{ borderColor: "var(--strong)", borderWidth: 2 }}>
      <h2>Ações esperando a sua aprovação <span className="tag solid">{items.length}</span></h2>
      <p className="muted" style={{ marginTop: -6 }}>Os gatinhos só <b>propuseram</b> estas ações. Nada foi enviado para fora ainda.</p>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {items.map((a) => (
          <div key={a.id} className="approval">
            <AgentCat agents={agents} name={a.agent} size={48} />
            <div style={{ minWidth: 0 }}>
              <div><b>{a.agent}</b> quer: <b>{a.label}</b> <span className="tag solid">{a.risk}</span>{a.job && <span className="muted"> · tarefa #{a.job}{a.project ? ` (${a.project})` : ""}</span>}</div>
              <pre className="mono args">{Object.entries(a.args).map(([k, v]) => `${k}: ${String(v)}`).join("\n")}</pre>
              <div className="muted" style={{ fontSize: ".8rem" }}>conexão: {a.connection ?? "nenhuma"}</div>
            </div>
            <div className="actions"><button className="btn sm" disabled={busy === a.id} onClick={() => act(a.id, "approve")}>Aprovar e executar</button>
              <button className="btn ghost sm" disabled={busy === a.id} onClick={() => act(a.id, "reject")}>Recusar</button></div>
          </div>))}
      </div>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </section>
  );
}
