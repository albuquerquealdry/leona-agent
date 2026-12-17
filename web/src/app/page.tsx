"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, useApi, usd } from "@/lib/api";
import type { Agente, Projeto, ProjetoItem } from "@/lib/types";
import { AgentCat, byName } from "@/components/AgentCat";
import { Steps } from "@/components/Steps";

export default function Projetos() {
  const router = useRouter();
  const list = useApi<ProjetoItem[]>("/api/projetos");
  const ag = useApi<Agente[]>("/api/agentes");
  const cats = byName(ag.data);
  const lideres = (ag.data ?? []).filter((a) => a.papel === "lider");
  const time = (ag.data ?? []).filter((a) => a.papel === "time");
  const [nome, setNome] = useState(""), [lider, setLider] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const chosen = lider || lideres[0]?.name || "";

  const create = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const p = await api<Projeto>("/api/projetos", { nome, lider: chosen }); router.push(`/projeto/?p=${p.slug}`); }
    catch (e2) { setErr((e2 as Error).message); setBusy(false); }
  };

  return (
    <div className="page">
      <header className="page-head">
        <h1>Projetos</h1>
        <p className="lead">Comece um projeto conversando com um líder. Ele entende a ideia, divide em partes, vê quem do time cuida de cada uma e monta os cards prontos para executar.</p>
      </header>

      {ag.data && lideres.length === 0 ? (
        <div className="callout"><span className="ic">i</span><span>Você ainda não tem um gato líder. <Link href="/gatos/?novo=lider">Crie um líder</Link> para começar.</span></div>
      ) : (
        <form className="card new-proj" onSubmit={create}>
          <div className="row">
            <label className="field">Nome do projeto (pode deixar o líder sugerir)<input value={nome} onChange={(e) => setNome(e.target.value)} placeholder="ex: Agenda de contatos" /></label>
            <label className="field fit" style={{ minWidth: 220 }}>Quem conduz
              <select value={chosen} onChange={(e) => setLider(e.target.value)}>{lideres.map((l) => <option key={l.name} value={l.name}>{l.nick} · líder</option>)}</select>
            </label>
            <button className="btn fit" disabled={busy || !chosen}>{busy ? "Abrindo…" : "Começar conversa"}</button>
          </div>
          <div className="team-strip">
            <span className="muted">Time disponível para o líder:</span>
            {time.length ? time.map((a) => <span key={a.name} className="team-chip" title={a.role}><AgentCat a={a} size={26} />{a.nick}<span className="faint">{a.especialidade}</span></span>)
              : <span className="muted">ninguém ainda. <Link href="/gatos/?novo=time">Criar um gato</Link></span>}
          </div>
          {err && <div className="msg err">{err}</div>}
        </form>
      )}

      <section className="stack">
        {list.error && <div className="callout"><span className="ic">!</span><span>{list.error}</span></div>}
        {(list.data ?? []).map((p) => (
          <Link key={p.slug} href={`/projeto/?p=${p.slug}`} className="proj-row">
            <AgentCat a={cats[p.lider]} size={40} />
            <div className="proj-main">
              <b>{p.nome}</b>
              <span className="muted">{p.objetivo || "ainda entendendo a ideia"}</span>
            </div>
            <Steps etapa={p.etapa} />
            <span className="proj-meta">{p.segmentos} segmentos · {p.cards} cards · {usd(p.custo)}</span>
          </Link>
        ))}
        {list.data?.length === 0 && <p className="muted">Nenhum projeto ainda.</p>}
      </section>
    </div>
  );
}
