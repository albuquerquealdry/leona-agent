"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, useApi, usd } from "@/lib/api";
import type { CatCard, Msg, Room } from "@/lib/types";
import { OfficeCat, byName, nick } from "@/components/office/OfficeCat";
import { CatDrawer } from "@/components/office/CatDrawer";

/** Posição de cada lugar ao redor da mesa (elipse), em % da cena. */
function seats(n: number): [number, number][] {
  if (n <= 0) return [];
  return Array.from({ length: n }, (_, i) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
    return [50 + 40 * Math.cos(a), 50 + 31 * Math.sin(a)];
  });
}

const KIND_NOTE: Record<string, string> = { action: "no computador dele", block: "barrou", ok: "conferiu", start: "começou", owner: "", say: "" };

export default function Sala() {
  const [id, setId] = useState<number | null>(null);
  useEffect(() => { const v = new URLSearchParams(window.location.search).get("id"); setId(v ? Number(v) : null); }, []);
  const r = useApi<Room>(id ? `/api/rooms/${id}` : null, 3000);
  const [open, setOpen] = useState<string | null>(null);
  const [say, setSay] = useState(""), [note, setNote] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const [replying, setReplying] = useState(false), [expanded, setExpanded] = useState<number | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const room = r.data;
  const n = room?.messages.length ?? 0;
  useEffect(() => { const el = logRef.current; if (el) el.scrollTop = el.scrollHeight; }, [n]);

  if (id === null) return <div className="page"><p className="muted">Abra uma sala pelo <Link href="/">Escritório</Link>.</p></div>;
  if (r.error) return <div className="page"><div className="callout"><span className="ic">!</span><span>{r.error}</span></div></div>;
  if (!room) return <div className="page"><p className="muted">Abrindo a sala…</p></div>;

  const cards = byName(room.people);
  const atTable = room.people;
  const pos = seats(atTable.length);
  const live = room.status === "running";
  const last = [...room.messages].reverse().find((m) => m.who !== "voce");
  const speaker = live ? room.speaking : null;
  const bubbleOf = speaker ? last?.text : null;

  const send = async (text: string) => {
    setBusy(true); setNote(null);
    try { const x = await api<{ msg?: string; id?: number }>(`/api/rooms/${room.id}/say`, { text }); setSay(""); setReplying(false); setNote(x.msg ?? "Enviado."); r.reload();
      if (x.id && x.id !== room.id) window.location.href = `/sala/?id=${x.id}`; }
    catch (e) { setNote((e as Error).message); }
    setBusy(false);
  };
  const act = async (action: string) => {
    if (action === "reply") { setReplying(true); return; }
    setBusy(true); setNote(null);
    try { const x = await api<{ msg?: string; note?: string }>(`/api/jobs/${room.id}/${action}`, {}); setNote(x.msg ?? x.note ?? "Feito."); r.reload(); }
    catch (e) { setNote((e as Error).message); }
    setBusy(false);
  };

  return (
    <div className="page of-page of-room-page">
      <header className="of-room-head">
        <div style={{ minWidth: 0 }}>
          <span className="of-eyebrow">Sala #{room.id} · {room.project || "leona-agent"}</span>
          <h1 className="of-room-h1">{room.title}</h1>
          <div className="of-facts">
            <span className={`of-pill tone-${room.tone}`}><span className="of-dot" />{room.status_label}</span>
            <span className="of-pill">{room.minutes} min</span><span className="of-pill">{usd(room.cost)}</span>
          </div>
        </div>
        <Link className="btn ghost sm" href="/">← Escritório</Link>
      </header>

      {room.question && (
        <div className="of-question">
          <OfficeCat card={cards.gerente ?? room.people[0]} mood="think" size={52} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <b>{room.question.text}</b>
            {room.question.detail && <details style={{ marginTop: 6 }}><summary className="muted">ver {room.question.kind === "plan" ? "o plano" : "detalhes"}</summary><pre className="of-pre">{room.question.detail}</pre></details>}
            <div className="of-actions" style={{ marginTop: 10 }}>{room.question.options.map((o) => <button key={o.action} className={`btn ${o.action === "approve" || o.action === "retry" ? "" : "ghost"}`} disabled={busy} onClick={() => act(o.action)}>{o.label}</button>)}</div>
            {replying && <form className="of-say-inline" onSubmit={(e) => { e.preventDefault(); if (say.trim()) send(say); }}>
              <input autoFocus value={say} onChange={(e) => setSay(e.target.value)} placeholder="o que mudar?" /><button className="btn sm" disabled={busy}>Mandar</button></form>}
          </div>
        </div>
      )}

      {room.delivery && <DeliveryBox room={room} cards={cards} busy={busy} act={act} send={send} />}

      <div className="of-room-grid">
        <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="of-scene" aria-label="a sala de reunião">
            <svg className="of-table" viewBox="0 0 460 150" aria-hidden="true"><ellipse cx="230" cy="75" rx="215" ry="62" className="of-table-top" /><ellipse cx="230" cy="75" rx="195" ry="50" className="of-table-in" />
              <rect x="196" y="58" width="68" height="34" rx="4" className="of-table-doc" /><path d="M206 68h30M206 76h48M206 84h22" className="of-table-lines" /></svg>
            {atTable.map((p, i) => (
              <button key={p.name} type="button" className={`of-seat ${speaker === p.name ? "speaking" : ""}`} style={{ left: `${pos[i][0]}%`, top: `${pos[i][1]}%` }} onClick={() => setOpen(p.name)} title={p.role}>
                <OfficeCat card={p} size={atTable.length > 6 ? 56 : 66} mood={speaker === p.name ? "talk" : room.tone === "ready" || room.tone === "done" ? "happy" : room.tone === "stop" ? "sad" : "idle"} />
                <span>{p.nick}</span>
              </button>
            ))}
            {speaker && bubbleOf && (() => { const i = atTable.findIndex((p) => p.name === speaker); if (i < 0) return null;
              return <div className="of-bubble" style={{ left: `${Math.min(76, Math.max(24, pos[i][0]))}%`, top: `calc(${pos[i][1]}% - 46px)` }}>{bubbleOf.length > 120 ? bubbleOf.slice(0, 117) + "…" : bubbleOf}</div>; })()}
          </div>

          <section className="of-meeting">
            <div className="of-meeting-head"><h2 style={{ margin: 0 }}>Reunião</h2>{live && <span className="of-pill tone-live"><span className="of-dot" />ao vivo</span>}</div>
            <div className="of-log" ref={logRef} aria-live="polite">
              {room.messages.length === 0 && <p className="muted" style={{ padding: "8px 10px", margin: 0 }}>{room.status === "queued" ? "Na fila: a reunião começa quando o worker pegar este pedido." : "Ninguém falou ainda."}</p>}
              {room.messages.map((m, i) => <Line key={i} m={m} cards={cards} open={expanded === i} toggle={() => setExpanded(expanded === i ? null : i)} />)}
            </div>
            <form className="of-say" onSubmit={(e) => { e.preventDefault(); if (say.trim()) send(say); }}>
              <input value={replying ? "" : say} onChange={(e) => setSay(e.target.value)} placeholder={live ? "Falar com a sala… os gatos leem na próxima fala" : room.delivery ? "Pedir um ajuste ou o próximo passo…" : "Falar com a sala…"} aria-label="falar com a sala" />
              <button className="btn sm" disabled={busy || !say.trim()}>Enviar</button>
            </form>
            {note && <div className="muted" style={{ padding: "0 12px 10px", fontSize: ".86rem" }}>{note}</div>}
          </section>
        </div>

        <aside className="of-side">
          {room.board.length > 0 && <div className="of-panel"><h2 className="of-h">Quadro</h2>
            {room.board.map((t) => (
              <div key={t.num} className={`of-task st-${t.status}`} title={t.description}>
                <span className="of-box">{t.status === "done" ? "✓" : t.status === "blocked" ? "×" : ""}</span>
                <span className="of-task-t">#{t.num} {t.title}</span><span className="of-owner">{nick(cards, t.assignee)}</span>
              </div>))}
          </div>}
          {room.computers.length > 0 && <div className="of-panel"><h2 className="of-h">Computadores</h2>
            {room.computers.map((c) => (
              <div key={c.who} className="of-pc"><OfficeCat card={cards[c.who]} size={28} /><b>{nick(cards, c.who)}</b>
                <span className={`of-pill ${c.on ? "tone-live" : ""}`}><span className="of-dot" />{c.on ? `ligado há ${c.since.replace(" ago", "")}` : "desligado"}</span></div>))}
            <span className="muted" style={{ fontSize: ".76rem" }}>Cada gato trabalha no próprio container: vê só o projeto e sai só para npm, PyPI e GitHub.</span>
          </div>}
          <div className="of-panel"><h2 className="of-h">Travas de segurança</h2>
            {room.checks.map((c) => (
              <div key={c.key} className={`of-check st-${c.state}`}><i>{c.state === "ok" ? "✓" : c.state === "fixed" ? "!" : c.state === "stop" ? "×" : "·"}</i>
                <span>{c.label}{c.state === "fixed" && <span className="muted"> · barrou e foi corrigido</span>}{c.note && <span className="muted"> · {c.note}</span>}</span></div>))}
          </div>
        </aside>
      </div>
      {open && <CatDrawer name={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Line({ m, cards, open, toggle }: { m: Msg; cards: Record<string, CatCard>; open: boolean; toggle: () => void }) {
  const long = m.full && m.full.length > m.text.length + 20;
  return (
    <div className={`of-msg k-${m.kind}`}>
      <div className="of-av">{m.who === "voce" ? <i>eu</i> : <OfficeCat card={cards[m.who]} size={34} mood={m.kind === "block" ? "idle" : "talk"} />}</div>
      <div style={{ minWidth: 0 }}>
        <div className="of-who">{nick(cards, m.who)}<small>{KIND_NOTE[m.kind] || cards[m.who]?.role?.split(/[:(]/)[0] || ""}{m.cost > 0 ? ` · ${usd(m.cost)}` : ""}</small></div>
        <div className="of-txt">{m.text}</div>
        {long && <button className="of-more" onClick={toggle}>{open ? "esconder" : "ver tudo"}</button>}
        {open && <pre className="of-pre">{m.full}</pre>}
      </div>
    </div>
  );
}

function DeliveryBox({ room, cards, busy, act, send }: { room: Room; cards: Record<string, CatCard>; busy: boolean; act: (a: string) => void; send: (t: string) => void }) {
  const d = room.delivery!;
  const [adj, setAdj] = useState(""), [showAdj, setShowAdj] = useState(false);
  return (
    <section className="of-delivery">
      <div className="of-delivery-head">
        <div><span className="of-eyebrow">{d.delivered ? "Entregue" : "Entrega"}</span><h2 style={{ margin: "2px 0 0" }}>{d.delivered ? "Isso já está no projeto." : "Pronto para você ver."}</h2></div>
        <div className="of-stats">
          <div><b>{d.tests_ok === null ? "—" : d.tests_ok ? "passando" : "falhando"}</b><span>testes</span></div>
          <div><b>{d.minutes} min</b><span>do pedido até aqui</span></div>
          <div><b>{usd(d.cost)}</b><span>custo</span></div>
        </div>
      </div>
      <div className="of-delivery-grid">
        <div className="of-preview">
          {d.sandbox_url ? <>
            <div className="of-chrome"><i /><i /><i /><span>{d.sandbox_url.replace(/^https?:\/\//, "")}</span><a href={d.sandbox_url} target="_blank" rel="noopener noreferrer">abrir ↗</a></div>
            <iframe src={d.sandbox_url} title="o app rodando" sandbox="allow-scripts allow-forms allow-same-origin" />
          </> : <div className="of-noapp muted">Este pedido não sobe um app. Veja abaixo o que mudou.</div>}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 12, minWidth: 0 }}>
          <b>O que cada um fez</b>
          {d.by.map((x) => <div key={x.who} className="of-done"><OfficeCat card={cards[x.who]} size={36} mood="happy" /><div style={{ minWidth: 0 }}><b>{nick(cards, x.who)}</b><p>{x.text}</p></div></div>)}
          {d.files.length > 0 && <details><summary className="muted">{d.files.length} arquivo(s) mudaram</summary><ul className="of-list mono">{d.files.map((f) => <li key={f}>{f}</li>)}</ul></details>}
          {!d.delivered && <div className="of-actions">
            <button className="btn" disabled={busy} onClick={() => act("approve")}>Aprovar e entregar</button>
            <button className="btn ghost" disabled={busy} onClick={() => setShowAdj(true)}>Pedir ajuste</button>
            <button className="btn ghost" disabled={busy} onClick={() => act("reject")}>Descartar</button>
          </div>}
          {d.pr_url && <a className="btn ghost sm" href={d.pr_url} target="_blank" rel="noopener noreferrer">Ver o PR ↗</a>}
          {showAdj && <form className="of-say-inline" onSubmit={(e) => { e.preventDefault(); if (adj.trim()) send(adj); }}>
            <input autoFocus value={adj} onChange={(e) => setAdj(e.target.value)} placeholder="ex: mostra a lista de mensagens numa página /admin" /><button className="btn sm" disabled={busy}>Mandar para a sala</button></form>}
        </div>
      </div>
    </section>
  );
}
