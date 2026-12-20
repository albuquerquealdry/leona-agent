"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, useApi, usd } from "@/lib/api";
import type { Agente, Card, Fala, Projeto } from "@/lib/types";
import { ETAPA, ETAPAS, ESPECIALIDADE } from "@/lib/labels";
import { AgentCat, byName } from "@/components/AgentCat";
import { CardDrawer, StatusTag } from "@/components/CardDrawer";
import Ambiente from "@/components/Ambiente";

const STARTERS = ["Quero um app de agenda de contatos com uma API e uma tela simples", "Tenho uma ideia, mas ainda está crua. Me ajuda a pensar?", "Quero adicionar uma feature num projeto que já existe"];

export default function ProjetoPage() {
  const [slug, setSlug] = useState<string | null>(null);
  useEffect(() => { setSlug(new URLSearchParams(window.location.search).get("p")); }, []);
  const [p, setP] = useState<Projeto | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [text, setText] = useState(""), [busy, setBusy] = useState(false), [pending, setPending] = useState<string | null>(null);
  const cats = byName(useApi<Agente[]>("/api/agentes").data);
  const lider = p ? cats[p.lider] : undefined;

  const load = useCallback(async () => {
    if (!slug) return;
    try { setP(await api<Projeto>(`/api/projetos/${slug}`)); setErr(null); } catch (e) { setErr((e as Error).message); }
  }, [slug]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {   // enquanto o líder pensa, o projeto vai mudando: busca de 1,5 em 1,5 s
    if (!busy) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [busy, load]);
  const running = !!p?.execucao.rodando;
  const thinking = p?.pensando ? cats[p.pensando] : null;   // gato respondendo em segundo plano
  useEffect(() => {   // os gatos falam sozinhos (card começou/terminou, app no ar): 1,5 s pensando, 3 s rodando, 6 s parado
    if (busy) return;
    const t = setInterval(load, p?.pensando ? 1500 : running ? 3000 : 6000);
    return () => clearInterval(t);
  }, [running, busy, load, p?.pensando]);

  const send = async (msg: string) => {
    if (!slug || !msg.trim() || busy) return;
    setBusy(true); setPending(msg); setText(""); setErr(null);
    try { setP(await api<Projeto>(`/api/projetos/${slug}/mensagem`, { texto: msg })); }
    catch (e) { setErr((e as Error).message); setText(msg); }
    finally { setBusy(false); setPending(null); }
  };
  const ready = async () => {
    if (!slug) return;
    try { setP(await api<Projeto>(`/api/projetos/${slug}/pronto`, {})); } catch (e) { setErr((e as Error).message); }
  };

  if (!slug && p === null && !err) return <div className="page"><p className="muted">Carregando…</p></div>;
  if (!p) return <div className="page">{err ? <div className="callout"><span className="ic">!</span><span>{err} · <Link href="/">voltar</Link></span></div> : <p className="muted">Carregando…</p>}</div>;

  // a fala otimista do dono some quando a conversa salva já tem ela
  const saved = p.chat ?? p.conversa;
  const convo: Fala[] = pending && !saved.slice(-3).some((m) => m.quem === "voce" && m.texto === pending.trim()) ? [...saved, { quem: "voce", texto: pending, em: "" }] : saved;
  const team = Object.values(cats);
  const who = (m: Fala) => (m.quem === "lider" ? lider : cats[m.quem]);
  const last = saved.at(-1);
  const asking = last && last.quem !== "voce" && last.quem !== "lider" && (last.pergunta || last.texto.trim().endsWith("?")) ? last : null;
  // quem vai responder a mensagem que está sendo enviada (para mostrar a carinha certa pensando)
  const target = (() => {
    const t = (pending ?? "").toLowerCase();
    const cited = team.find((a) => t.includes("@" + a.name) || t.includes("@" + a.nick.toLowerCase()));
    return cited ?? (asking && !/@/.test(t) ? cats[asking.quem] : lider);
  })();

  return (
    <div className="proj">
      <header className="proj-head">
        <Link href="/" className="muted back">← Projetos</Link>
        <div className="proj-title"><h1>{p.nome}</h1><span className="muted">conduzido por {lider?.nick ?? p.lider} · {usd(p.custo)}</span></div>
        <ol className="stepper">
          {ETAPAS.map((e, i) => {
            const at = ETAPAS.indexOf(p.etapa);
            return <li key={e} className={i < at ? "done" : i === at ? "on" : ""}><span className="n">{i < at ? "✓" : i + 1}</span><span><b>{ETAPA[e].label}</b><small>{ETAPA[e].hint}</small></span></li>;
          })}
        </ol>
      </header>

      <div className="proj-body">
        <section className="chat-col">
          <div className="chat-scroll">
            {convo.length === 0 && (
              <div className="talk"><AgentCat a={lider} size={44} mood="happy" />
                <div className="col"><span className="who">{lider?.nick}</span>
                  <div className="bubble"><pre>Oi! Me conta o que você quer construir. Pode ser uma ideia crua: eu pergunto o que faltar, divido em partes, vejo quem do time cuida de cada uma e monto os cards.</pre></div>
                  <div className="chips">{STARTERS.map((s) => <button key={s} className="chip" onClick={() => setText(s)}>{s}</button>)}</div>
                </div>
              </div>
            )}
            {convo.map((m, i) => <Msg key={i} m={m} cat={who(m)} isLeader={m.quem === "lider"} />)}
            {busy && <div className="talk"><AgentCat a={target} size={44} mood="think" className="alive" /><div className="col"><span className="who">{target?.nick}</span><div className="bubble thinking"><span /><span /><span /></div></div></div>}
            {!busy && thinking && <div className="talk"><AgentCat a={thinking} size={44} mood="think" className="alive" /><div className="col"><span className="who">{thinking.nick}</span><div className="bubble thinking"><span /><span /><span /></div></div></div>}
            {!busy && !thinking && asking && <QuickReplies m={asking} nick={cats[asking.quem]?.nick ?? asking.quem} onSend={send} onFill={setText} />}
            <AutoScroll dep={convo.length + (busy ? 1 : 0)} />
          </div>
          {p.app?.subindo && (
            <div className="app-strip">
              <span className="dot" /> <span>Subindo o app{p.app.card !== "main" ? ` (${p.app.card})` : " (main)"}: instalando dependências, leva de 1 a 3 min. A URL aparece aqui e no chat quando responder.</span>
            </div>
          )}
          {p.app?.url && (
            <div className="app-strip">
              <span className="dot fill" /> <span>App rodando{p.app.card !== "main" ? ` (${p.app.card})` : " (main)"}:</span>
              <a href={p.app.url} target="_blank" rel="noreferrer" className="mono">{p.app.url}</a>
              <button className="btn ghost sm" onClick={async () => setP(await api<Projeto>(`/api/projetos/${p.slug}/app/parar`, {}))}>Parar</button>
            </div>
          )}
          <ChatInput text={text} setText={setText} busy={busy} err={err} send={send} cats={team} placeholder={busy ? `${target?.nick ?? "o gato"} está pensando…` : "Fale com o líder, ou com um gato usando @ (ex: @pipoca como está?)"} />
        </section>

        <section className="plan-col">
          <Plan p={p} cats={cats} onReady={ready} onAsk={(t) => setText(t)} onChange={setP} />
        </section>
      </div>
    </div>
  );
}

function AutoScroll({ dep }: { dep: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.scrollIntoView({ block: "end" }); }, [dep]);
  return <div ref={ref} />;
}

function Linkify({ text }: { text: string }) {
  const parts = text.replace(/\*\*(.+?)\*\*/g, "$1").split(/(https?:\/\/[^\s)]+)/g);
  return <pre>{parts.map((x, i) => (/^https?:\/\//.test(x) ? <a key={i} href={x} target="_blank" rel="noreferrer">{x}</a> : x))}</pre>;
}

function Msg({ m, cat, isLeader }: { m: Fala; cat?: Agente; isLeader: boolean }) {
  const mine = m.quem === "voce";
  const acoes = (m.acoes ?? []).filter((a) => !a.resultado.startsWith("ERRO"));
  return (
    <div className={`talk ${mine ? "right" : ""} ${!mine && !isLeader ? "team" : ""}`}>
      {!mine && <AgentCat a={cat} size={44} mood={m.pergunta === "tentar" ? "sad" : m.url ? "happy" : "talk"} />}
      <div className="col">
        <span className="who">{mine ? (m.para ? `Você → ${m.para}` : "Você") : cat?.nick ?? m.quem}{m.card && <span className="tag mono">{m.card}</span>}{!mine && !isLeader && cat && <span className="faint"> · {cat.especialidade}</span>}</span>
        <div className="bubble"><Linkify text={m.texto} /></div>
        {acoes.length > 0 && <details className="did"><summary>{isLeader ? `anotou ${acoes.length} ${acoes.length === 1 ? "mudança" : "mudanças"} no projeto` : `fez ${acoes.length} ${acoes.length === 1 ? "ação" : "ações"}`}</summary>{acoes.map((a, i) => <span key={i} className="tag line">{a.resultado}</span>)}</details>}
      </div>
    </div>
  );
}

function QuickReplies({ m, nick, onSend, onFill }: { m: Fala; nick: string; onSend: (t: string) => void; onFill: (t: string) => void }) {
  const at = "@" + nick.toLowerCase() + " ";
  const opts: [string, () => void][] =
    m.pergunta === "rodar_local" ? [["Sim, roda local", () => onSend("sim, roda local")], ["Não precisa, pode aprovar", () => onSend(at + "não precisa rodar, pode aprovar")], ["Quero mudar algo", () => onFill(at)]]
    : m.pergunta === "validar" ? [["Aprova", () => onSend(at + "aprova")], ["Quero mudar algo", () => onFill(at)]]
    : m.pergunta === "tentar" ? [["Sim, tenta de novo", () => onSend("sim, tenta de novo")], ["Tenta com uma orientação", () => onFill(at + "tenta de novo, mas ")]]
    : [["Sim", () => onSend("sim")], ["Não", () => onSend("não")]];
  return <div className="quick">{opts.map(([label, fn]) => <button key={label} className="chip" onClick={fn}>{label}</button>)}</div>;
}

function ChatInput({ text, setText, busy, err, send, cats, placeholder }: { text: string; setText: (t: string) => void; busy: boolean; err: string | null; send: (t: string) => void; cats: Agente[]; placeholder: string }) {
  const m = text.match(/@([\wÀ-ÿ-]*)$/);
  const q = m ? m[1].toLowerCase() : null;
  const sugg = q === null ? [] : cats.filter((a) => a.nick.toLowerCase().startsWith(q) || a.name.startsWith(q)).slice(0, 6);
  const pick = (a: Agente) => setText(text.replace(/@([\wÀ-ÿ-]*)$/, "@" + a.nick.toLowerCase() + " "));
  return (
    <form className="chat-input" onSubmit={(e) => { e.preventDefault(); send(text); }}>
      {err && <div className="msg err">{err}</div>}
      {sugg.length > 0 && (
        <div className="mentions">{sugg.map((a) => (
          <button type="button" key={a.name} className="mention" onMouseDown={(e) => { e.preventDefault(); pick(a); }}>
            <AgentCat a={a} size={24} /><b>{a.nick}</b><span className="faint">{a.papel === "lider" ? "líder" : a.especialidade}</span>
          </button>))}</div>
      )}
      <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder}
        onKeyDown={(e) => {
          if (sugg.length && (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey))) { e.preventDefault(); pick(sugg[0]); return; }
          if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); }
        }} />
      <button className="btn" disabled={busy || !text.trim()}>Enviar</button>
    </form>
  );
}

function Plan({ p, cats, onReady, onAsk, onChange }: { p: Projeto; cats: Record<string, Agente>; onReady: () => void; onAsk: (t: string) => void; onChange: (p: Projeto) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const openCard = open ? p.cards.find((c) => c.id === open) : undefined;
  const r = p.resumo;
  const fields: [string, string][] = [["Problema", r.problema], ["Objetivo", r.objetivo], ["Para quem", r.publico], ["Stack", r.stack], ["Fora do escopo", r.fora_do_escopo], ["Notas", r.notas]];
  const filled = fields.filter(([, v]) => v);
  const team = Object.values(cats).filter((a) => a.papel === "time");

  return (
    <div className="plan">
      <div className="plan-block">
        <h2>Ideia</h2>
        {filled.length ? <dl className="kv">{filled.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          : <p className="muted">O líder anota aqui o que entender da conversa.</p>}
      </div>

      <div className="plan-block">
        <h2>Segmentos e time</h2>
        {p.segmentos.length === 0 && <p className="muted">As partes do projeto aparecem aqui.</p>}
        <div className="segs">
          {p.segmentos.map((s) => (
            <div key={s.id} className="seg-card">
              <div className="seg-top"><span className="tag mono">{s.id}</span><b>{s.nome}</b><span className="faint" style={{ marginLeft: "auto" }}>{p.cards.filter((c) => c.segmento === s.id).length} cards</span></div>
              {s.objetivo && <p>{s.objetivo}</p>}
              <div className="seg-team">{s.time.length ? s.time.map((n) => <span key={n} className="team-chip"><AgentCat a={cats[n]} size={22} />{cats[n]?.nick ?? n}</span>) : <span className="faint">sem gato ainda</span>}</div>
            </div>
          ))}
        </div>
        {p.lacunas.length > 0 && (
          <div className="callout"><span className="ic">!</span><span>
            <b>Falta no time:</b> {p.lacunas.map((l) => `${ESPECIALIDADE[l.especialidade] ?? l.especialidade}${l.motivo ? ` (${l.motivo})` : ""}`).join("; ")}.{" "}
            <Link href="/gatos/?novo=time">Criar um gato</Link> e depois avisar o líder.
          </span></div>
        )}
        {p.etapa !== "ideia" && team.length > 0 && <div className="team-strip"><span className="muted">Time disponível:</span>{team.map((a) => <span key={a.name} className="team-chip" title={a.role}><AgentCat a={a} size={22} />{a.nick}<span className="faint">{a.especialidade}</span></span>)}</div>}
      </div>

      <div className="plan-block">
        <h2>Cards <span className="muted" style={{ fontWeight: 400, fontSize: ".9rem" }}>{p.cards.length ? `${p.cards.length} · ${p.etapa === "pronto" ? "prontos para o time" : "rascunho"}` : ""}</span></h2>
        {p.cards.length === 0 && <p className="muted">Os cards entram aqui por segmento, cada um com responsável e critério de aceite.</p>}
        <div className="lanes">
          {p.segmentos.filter((s) => p.cards.some((c) => c.segmento === s.id)).map((s) => (
            <div key={s.id} className="lane">
              <div className="lane-head">{s.id} · {s.nome}</div>
              {p.ordem.map((id) => p.cards.find((c) => c.id === id)).filter((c): c is Card => !!c && c.segmento === s.id).map((c) => <CardView key={c.id} c={c} cat={cats[c.responsavel]} st={p.execucao.cards[c.id]?.status ?? c.status} onOpen={() => setOpen(c.id)} />)}
            </div>
          ))}
        </div>
      </div>

      {(team.some((a) => a.especialidade === "sre" || a.especialidade === "redes") || (p.ambiente?.hosts?.length ?? 0) > 0 || (p.alvos?.length ?? 0) > 0) && <Ambiente p={p} onChange={onChange} />}

      {p.etapa === "pronto" || p.execucao.feitos > 0 ? <ExecBar p={p} cats={cats} onOpen={setOpen} onChange={onChange} /> : <ReadyBar p={p} onReady={onReady} onAsk={onAsk} />}
      {openCard && <CardDrawer p={p} c={openCard} cat={cats[openCard.responsavel]} onClose={() => setOpen(null)} onChange={onChange} />}
    </div>
  );
}

function ReadyBar({ p, onReady, onAsk }: { p: Projeto; onReady: () => void; onAsk: (t: string) => void }) {
  return (
    <div className="ready-bar">
      {p.cards.length === 0 ? (
        <span className="muted">Quando os cards estiverem montados, você revisa e deixa pronto aqui.</span>
      ) : p.problemas.length ? (
        <><b>Falta pouco:</b><ul>{p.problemas.slice(0, 6).map((x) => <li key={x}>{x}</li>)}</ul>
          <button className="btn ghost sm" onClick={() => onAsk("Resolve o que falta para deixar os cards prontos: " + p.problemas.join("; "))}>Pedir ao líder para resolver</button></>
      ) : (
        <><b>Tudo conferido.</b><span className="muted">Cada card tem responsável e critério de aceite.</span><button className="btn" onClick={onReady}>Deixar pronto para o time</button></>
      )}
    </div>
  );
}

function ExecBar({ p, cats, onOpen, onChange }: { p: Projeto; cats: Record<string, Agente>; onOpen: (id: string) => void; onChange: (p: Projeto) => void }) {
  const ex = p.execucao;
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const find = (st: string) => p.cards.find((c) => ex.cards[c.id]?.status === st);
  const review = find("revisar"), failed = find("falhou"), next = p.cards.find((c) => c.id === ex.proximo);
  const doing = p.cards.find((c) => c.id === ex.rodando);
  const nick = (c: Card) => cats[c.responsavel]?.nick ?? c.responsavel;
  const run = async () => {
    setBusy(true); setErr(null);
    try { await api(`/api/projetos/${p.slug}/executar`, {}); onChange(await api<Projeto>(`/api/projetos/${p.slug}`)); if (next) onOpen(next.id); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className={`ready-bar exec ${ex.feitos === ex.total ? "ok" : ""}`}>
      <span className="progress"><i style={{ width: `${(ex.feitos / Math.max(1, ex.total)) * 100}%` }} /></span>
      <b>{ex.feitos} de {ex.total} feitos</b><span className="muted">· US$ {ex.custo.toFixed(4)} · código em <span className="mono">{ex.repo.replace(/^\/Users\/[^/]+/, "~")}</span></span>
      <span className="grow" />
      {doing ? <button className="btn ghost" onClick={() => onOpen(doing.id)} title={ex.passo ?? ""}><span className="dot spin" /> {doing.id} com {nick(doing)}{ex.passo ? `: ${ex.passo}` : ": ver ao vivo"}</button>
        : review ? <button className="btn" onClick={() => onOpen(review.id)}>Revisar {review.id} de {nick(review)}</button>
        : failed ? <button className="btn" onClick={() => onOpen(failed.id)}>{failed.id} falhou: ver</button>
        : next ? <button className="btn" disabled={busy} onClick={run}>{busy ? "Começando…" : `Executar ${next.id} · ${nick(next)}`}</button>
        : ex.feitos === ex.total ? <span><b>Todos os cards feitos.</b></span>
        : <span className="muted">Nada pronto para executar.</span>}
      {err && <div className="msg err" style={{ flexBasis: "100%" }}>{err}</div>}
    </div>
  );
}

function CardView({ c, cat, st, onOpen }: { c: Card; cat?: Agente; st: string; onOpen: () => void }) {
  return (
    <button type="button" className={`pcard st-${st}`} onClick={onOpen}>
      <span className="pcard-top"><span className="tag mono">{c.id}</span><span className="size">{c.tamanho}</span>{st !== "rascunho" && <StatusTag s={st} />}</span>
      <b>{c.titulo}</b>
      <span className="pcard-who"><AgentCat a={cat} size={22} mood={st === "fazendo" ? "think" : st === "feito" ? "happy" : "idle"} className={st === "fazendo" ? "alive" : ""} />{cat?.nick ?? (c.responsavel || "sem responsável")}{c.depende_de.length > 0 && <span className="faint">· depois de {c.depende_de.join(", ")}</span>}</span>
    </button>
  );
}
