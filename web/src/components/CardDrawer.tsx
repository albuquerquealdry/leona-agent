"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Agente, Aprovacao, Card, ExecCard, Plano, Projeto } from "@/lib/types";
import { EXEC } from "@/lib/labels";
import { AgentCat } from "./AgentCat";
import { Computer } from "./Computer";

/** Um card por inteiro: o que pedir, critérios, e a execução (ao vivo, o que mudou, aprovar/ajustar). */
export function CardDrawer({ p, c, cat, onClose, onChange }: { p: Projeto; c: Card; cat?: Agente; onClose: () => void; onChange: (p: Projeto) => void }) {
  const ex: ExecCard = p.execucao.cards[c.id] ?? { status: c.status };
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const [fb, setFb] = useState(""), [showFb, setShowFb] = useState(false);
  const [diff, setDiff] = useState<string | null>(null), [log, setLog] = useState<string | null>(null), [replay, setReplay] = useState(false);

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  useEffect(() => { setDiff(null); setLog(null); }, [ex.status, ex.tentativa]);

  const act = async (path: string, body: object = {}) => {
    setBusy(true); setErr(null);
    try {
      await api(`/api/projetos/${p.slug}/${path}`, body);
      onChange(await api<Projeto>(`/api/projetos/${p.slug}`));
      setShowFb(false); setFb("");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const load = async (what: "diff" | "log") => {
    const r = await api<{ texto: string }>(`/api/projetos/${p.slug}/cards/${c.id}/${what}`);
    (what === "diff" ? setDiff : setLog)(r.texto || "(vazio)");
  };
  const deps = c.depende_de.filter((d) => p.execucao.cards[d]?.status !== "feito");
  const canRun = p.etapa === "pronto" && ex.status === "pronto" && !deps.length && !p.execucao.rodando;

  return (
    <>
      <div className="drawer-bg" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label={`${c.id} ${c.titulo}`}>
        <div className="drawer-top">
          <span className="tag mono">{c.id}</span><span className="size">{c.tamanho}</span>
          <StatusTag s={ex.status} />
          <button className="btn ghost sm" style={{ marginLeft: "auto" }} onClick={onClose}>Fechar</button>
        </div>
        <h2>{c.titulo}</h2>
        <div className="pcard-who"><AgentCat a={cat} size={30} mood={ex.status === "fazendo" ? "think" : ex.status === "feito" ? "happy" : "idle"} className={ex.status === "fazendo" ? "alive" : ""} />
          <span><b>{cat?.nick ?? c.responsavel}</b> <span className="muted">· {cat?.especialidade}</span></span>
          {c.depende_de.length > 0 && <span className="faint">· depois de {c.depende_de.join(", ")}</span>}</div>
        {c.descricao && <p className="desc">{c.descricao}</p>}
        <span className="lbl">Critérios de aceite</span>
        <ul className="crit">{c.criterios.map((k, i) => <li key={i}>{k}</li>)}</ul>

        {ex.status === "pronto" && p.etapa === "pronto" && (
          <div className="exec-box">
            {deps.length ? <span className="muted">Espera {deps.join(", ")} ser aprovado.</span>
              : p.execucao.rodando ? <span className="muted">O card {p.execucao.rodando} está rodando{p.execucao.passo ? ` (${p.execucao.passo})` : ""}; um de cada vez.</span>
              : <span className="muted">{cat?.nick ?? "O gato"} programa este card com o OpenHands, numa branch separada. Nada entra no projeto sem você aprovar.</span>}
            {ex.feedback && <span className="muted">Ajuste pendente: {ex.feedback}</span>}
            <button className="btn" disabled={busy || !canRun} onClick={() => act("executar", { card: c.id })}>{busy ? "Começando…" : `Executar ${c.id}`}</button>
          </div>
        )}

        {ex.status === "fazendo" && (
          <div className="exec-box">
            <b><span className="dot spin" /> {cat?.nick} está trabalhando{ex.tentativa && ex.tentativa > 1 ? ` (tentativa ${ex.tentativa})` : ""} · <Elapsed from={ex.inicio} /></b>
            <Computer slug={p.slug} card={c.id} live nick={cat?.nick ?? c.responsavel} />
          </div>
        )}

        {(ex.status === "revisar" || ex.status === "feito" || ex.status === "falhou") && (
          <div className="exec-box">
            <span className="lbl">{ex.status === "falhou" ? "O que deu errado" : `O que ${cat?.nick ?? "ele"} disse`}</span>
            <pre className="said">{ex.resultado}</pre>
            {!!ex.arquivos?.length && <><span className="lbl">Arquivos ({ex.arquivos.length})</span>
              <ul className="files">{ex.arquivos.map((f) => <li key={f.arquivo}><span className="mono faint">{f.status === "A" ? "novo" : f.status === "D" ? "apagado" : "mudou"}</span> {f.arquivo}</li>)}</ul></>}
            <div className="actions">
              {ex.status !== "falhou" && <button className="btn ghost sm" onClick={() => (diff ? setDiff(null) : load("diff"))}>{diff ? "Esconder mudanças" : "Ver mudanças"}</button>}
              <button className="btn ghost sm" onClick={() => setReplay(!replay)}>{replay ? "Esconder o passo a passo" : "Ver o trabalho passo a passo"}</button>
              <button className="btn ghost sm" onClick={() => (log ? setLog(null) : load("log"))}>{log ? "Esconder log" : "Log bruto"}</button>
              {!!ex.custo && <span className="faint" style={{ fontSize: ".8rem" }}>US$ {ex.custo.toFixed(4)}</span>}
            </div>
            {replay && <Computer slug={p.slug} card={c.id} live={false} nick={cat?.nick ?? c.responsavel} tentativa={ex.tentativa} />}
            {diff && <Diff text={diff} />}
            {log && <pre className="log">{log}</pre>}
            {ex.iac && <PlanBox pl={ex.iac} />}
            <Decisions items={(p.aprovacoes ?? []).filter((a) => (a.tipo === "card" || a.tipo === "apply") && a.chave === c.id)} />
            {ex.status === "revisar" && (
              <div className="actions decide">
                {ex.iac?.aplicado === false
                  ? <button className="btn" disabled={busy || !!p.execucao.rodando} onClick={() => act(`cards/${c.id}/ajustar`, { feedback: "O apply falhou (o erro vai junto). Corrija o código para o apply passar." })}>Refazer com esse erro</button>
                  : <button className="btn" disabled={busy || (!!ex.iac && !ex.iac.ok) || p.execucao.rodando === c.id} onClick={() => act(`cards/${c.id}/aprovar`)}>
                      {p.execucao.rodando === c.id ? "Aplicando na infraestrutura…" : ex.iac && !ex.iac.sem_mudanca ? "Aprovar e aplicar na infraestrutura" : "Aprovar e juntar ao projeto"}</button>}
                {ex.iac && !ex.iac.ok && <button className="btn ghost" disabled={busy || !!p.execucao.rodando} title="roda o plano sobre o código que já está na branch (rede ou trava falharam, não o código)" onClick={() => act(`cards/${c.id}/replanejar`)}>Rodar o plano de novo</button>}
                <button className="btn ghost" disabled={busy} onClick={() => setShowFb(!showFb)}>Pedir ajuste</button>
                <button className="btn ghost" disabled={busy} onClick={() => act(`cards/${c.id}/fila`)}>Descartar</button>
              </div>
            )}
            {ex.status === "falhou" && (
              <div className="actions decide">
                <button className="btn" disabled={busy || !!p.execucao.rodando} onClick={() => act(`cards/${c.id}/fila`).then(() => act("executar", { card: c.id }))}>Tentar de novo</button>
                <button className="btn ghost" disabled={busy} onClick={() => setShowFb(!showFb)}>Tentar com uma orientação</button>
              </div>
            )}
            {showFb && (
              <form className="fb" onSubmit={(e) => { e.preventDefault(); act(`cards/${c.id}/ajustar`, { feedback: fb }); }}>
                <textarea className="prose" rows={3} autoFocus value={fb} onChange={(e) => setFb(e.target.value)} placeholder="O que precisa mudar? Ex: a lista tem que ordenar por nome e o e-mail é opcional." />
                <button className="btn sm" disabled={busy || !fb.trim()}>Mandar refazer</button>
              </form>
            )}
          </div>
        )}
        {err && <div className="msg err">{err}</div>}

        {(ex.historico?.length ?? 0) > 1 && (
          <details className="hist"><summary>Tentativas anteriores ({ex.historico!.length - 1})</summary>
            {ex.historico!.slice(0, -1).reverse().map((h) => (
              <div key={h.tentativa} className="hist-item"><b>#{h.tentativa} · {EXEC[h.status] ?? h.status}</b>
                {h.feedback && <span className="muted">ajuste pedido: {h.feedback}</span>}<span>{h.resultado.slice(0, 400)}</span></div>
            ))}
          </details>
        )}
      </aside>
    </>
  );
}

export function StatusTag({ s }: { s: string }) {
  const cls = s === "revisar" ? "solid" : s === "pronto" || s === "rascunho" ? "line" : s === "falhou" ? "line strong" : "";
  return <span className={`tag ${cls}`}>{s === "fazendo" && <span className="dot spin" />}{s === "feito" && "✓ "}{EXEC[s] ?? s}</span>;
}

function Elapsed({ from }: { from?: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  if (!from) return null;
  const s = Math.max(0, Math.floor((now - new Date(from).getTime()) / 1000));
  return <span className="mono">{Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}</span>;
}

function Diff({ text }: { text: string }) {
  return (
    <pre className="diff">{text.split("\n").map((l, i) => (
      <span key={i} className={l.startsWith("+++") || l.startsWith("---") || l.startsWith("diff ") ? "h" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : l.startsWith("@@") ? "at" : ""}>{l}{"\n"}</span>
    ))}</pre>
  );
}

/** O plano do OpenTofu: o que vai mudar na infraestrutura se o dono aprovar. */
function PlanBox({ pl }: { pl: Plano }) {
  const [open, setOpen] = useState(false);
  const m = pl.mudancas || {};
  const lines = (["criar", "mudar", "recriar", "destruir"] as const).filter((k) => m[k]?.length);
  return (
    <div className="stack" style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 10 }}>
      <span className="lbl">Infraestrutura {pl.aplicado ? "(aplicada)" : pl.aplicado === false ? "(o apply falhou)" : "(plano, ainda não aplicado)"}</span>
      {!pl.ok && <div className="callout"><span className="ic">!</span><span>O plano falhou: o código não roda contra a infraestrutura. Peça um ajuste.</span></div>}
      {pl.ok && pl.sem_mudanca && <span className="muted">Nada muda: a infraestrutura já está como o código descreve.</span>}
      {pl.ok && lines.map((k) => <div key={k} style={{ fontSize: ".86rem" }}><b>{k === "criar" ? "Vai criar" : k === "mudar" ? "Vai mudar" : k === "recriar" ? "Vai recriar (apaga e cria de novo)" : "Vai DESTRUIR"}:</b> <span className="mono">{m[k].join(", ")}</span></div>)}
      {pl.destroi && <div className="callout"><span className="ic">!</span><span>Este plano apaga recurso de verdade. Confira antes de aprovar.</span></div>}
      {pl.saida_apply && pl.aplicado === false && <pre className="log err" style={{ maxHeight: 200 }}>{pl.saida_apply}</pre>}
      <div><button className="btn ghost sm" onClick={() => setOpen(!open)}>{open ? "Esconder o plano" : pl.ok ? "Ver o plano completo" : "Ver o erro"}</button></div>
      {open && <pre className="log" style={{ maxHeight: 360 }}>{pl.texto}</pre>}
    </div>
  );
}

const TIPO_APROV: Record<string, string> = { card: "juntar ao projeto", apply: "aplicar na infraestrutura", comando: "comando perigoso", deploy: "implantar" };

/** Histórico de decisões do dono sobre este card (registro em aprovacoes). */
function Decisions({ items }: { items: Aprovacao[] }) {
  if (!items.length) return null;
  return (
    <div className="stack" style={{ gap: 4 }}>
      <span className="lbl">Decisões</span>
      {items.map((a) => (
        <div key={a.id} style={{ fontSize: ".82rem" }} className="muted">
          {a.status === "recusado" ? "Recusado" : "Aprovado"} ({TIPO_APROV[a.tipo] ?? a.tipo}) por {a.decidido_por || "dono"}
          {a.decidido ? ` em ${a.decidido.slice(0, 16).replace("T", " ")}` : ""}
          {a.status === "consumido" ? " · executado" : a.status === "aprovado" ? " · na fila" : ""}
        </div>
      ))}
    </div>
  );
}
