"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, useApi, usd } from "@/lib/api";
import type { Agent, Office } from "@/lib/types";
import { OfficeCat, byName } from "@/components/office/OfficeCat";
import { CatDrawer } from "@/components/office/CatDrawer";
import { Approvals } from "@/components/Approvals";

const EXAMPLES = ["Adicionar uma página /admin que lista as mensagens recebidas", "Criar um app de lista de compras", "Mostrar o frete pelo CEP na página do produto"];

export default function Escritorio() {
  const router = useRouter();
  const o = useApi<Office>("/api/office", 5000);
  const [text, setText] = useState(""), [project, setProject] = useState(""), [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null), [open, setOpen] = useState<string | null>(null);
  const cards = byName(o.data?.team ?? []);
  const agents = useApi<Agent[]>("/api/agents").data ?? [];
  const agentMap = Object.fromEntries(agents.map((a) => [a.name, a]));

  const delegate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await api<{ id: number }>("/api/delegate", { text, project });
      router.push(`/sala/?id=${r.id}`);
    } catch (e2) { setErr((e2 as Error).message); setBusy(false); }
  };

  const team = (o.data?.team ?? []).slice().sort((a, b) => Number(!!b.busy) - Number(!!a.busy) || Number(a.nick === a.name) - Number(b.nick === b.name));

  return (
    <div className="page of-page">
      <header className="page-head">
        <span className="of-eyebrow">Escritório dos gatos{o.data ? ` · hoje ${usd(o.data.spend_today)}` : ""}</span>
        <h1>O que o time faz agora?</h1>
      </header>

      <form className="of-ask" onSubmit={delegate}>
        <label htmlFor="of-task" className="muted" style={{ fontSize: ".86rem" }}>Uma tarefa, uma feature ou algo novo. O gerente abre a sala e chama quem precisa.</label>
        <textarea id="of-task" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="ex: página de contato com formulário e uma API que guarda as mensagens"
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) delegate(e as unknown as React.FormEvent); }} />
        <div className="of-ask-row">
          <select id="of-proj" aria-label="projeto" value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">o gerente escolhe o projeto</option>
            {(o.data?.projects ?? []).map((p) => <option key={p} value={p}>{p}</option>)}
            <option value="novo">criar um projeto novo</option>
          </select>
          <span className="muted" style={{ fontSize: ".82rem" }}>Você aprova a entrega.</span>
          <button className="btn" disabled={busy || text.trim().length < 4}>{busy ? "Abrindo a sala…" : "Delegar"}</button>
        </div>
        {err && <div className="msg err">{err}</div>}
      </form>
      <div className="of-chips">{EXAMPLES.map((t) => <button key={t} type="button" className="of-chip" onClick={() => setText(t)}>{t}</button>)}</div>

      <Approvals agents={agentMap} />

      <section className="of-section">
        <div className="of-section-head"><h2>Salas</h2><span className="muted">{o.data ? `${o.data.rooms.length} recentes` : ""}</span>
          <Link href="/historico/" className="muted" style={{ marginLeft: "auto", fontSize: ".86rem" }}>histórico completo</Link></div>
        {o.error && <div className="callout"><span className="ic">!</span><span>{o.error}</span></div>}
        <div className="of-rooms">
          {(o.data?.rooms ?? []).map((r) => (
            <Link key={r.id} href={`/sala/?id=${r.id}`} className={`of-room tone-${r.tone}`}>
              <div className="of-room-cats">{r.people.filter((p) => cards[p] && !cards[p].system).slice(0, 7).map((p) => (
                <OfficeCat key={p} card={cards[p]} size={40} mood={r.speaking === p ? "talk" : r.tone === "ready" || r.tone === "done" ? "happy" : r.tone === "stop" ? "sad" : "idle"} className={r.speaking === p ? "alive" : ""} />))}
              </div>
              <div><b className="of-room-title">{r.title}</b><div className="muted" style={{ fontSize: ".84rem" }}>{r.project || "leona-agent"} · #{r.id}</div></div>
              <div className="of-bar"><i style={{ width: `${r.progress}%` }} /></div>
              <div className="of-room-meta"><span className={`of-pill tone-${r.tone}`}><span className="of-dot" />{r.status_label}</span><span>{usd(r.cost)}</span></div>
            </Link>
          ))}
          {o.data && o.data.rooms.length === 0 && <div className="card empty"><p style={{ margin: 0 }}>Nenhuma sala aberta. Delegue alguma coisa aí em cima.</p></div>}
        </div>
      </section>

      <section className="of-section">
        <div className="of-section-head"><h2>O time</h2><span className="muted">cada gato tem personalidade, memória e um computador próprio</span></div>
        <div className="of-team">
          {team.map((c) => (
            <button key={c.name} type="button" className="of-desk" onClick={() => setOpen(c.name)}>
              <OfficeCat card={c} size={68} mood={c.busy ? "think" : "idle"} className={c.busy ? "alive" : ""} />
              <span className="of-desk-line" />
              <b>{c.nick}</b>
              <span className="of-desk-role">{c.role || "sem descrição"}</span>
              <span className={`of-pill ${c.busy ? "tone-live" : ""}`}><span className="of-dot" />{c.busy ? "numa sala" : "livre"}</span>
            </button>
          ))}
        </div>
      </section>
      {open && <CatDrawer name={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
