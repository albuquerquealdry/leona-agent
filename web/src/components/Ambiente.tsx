"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Host, OpsEntry, Projeto } from "@/lib/types";
import Alvos from "./Alvos";

/** As máquinas do projeto que o time de operações cuida (o dono ensina onde estão) + a chave SSH do leona. */
export default function Ambiente({ p, onChange, base = `/api/projetos/${p.slug}`, geral = false }: { p: Projeto; onChange: (p: Projeto) => void; base?: string; geral?: boolean }) {
  const key = useApi<{ chave: { publica: string; fingerprint: string } | null }>("/api/ops/chave");
  const hist = useApi<{ historico: OpsEntry[] }>(`${base}/ops`, 8000);
  const hosts = p.ambiente?.hosts ?? [];
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, { ok: boolean; saida: string }>>({});
  const [adding, setAdding] = useState(false), [copied, setCopied] = useState(false);
  const blank: Host = { nome: "", endereco: "", porta: 22, usuario: "leona-ops", papel: "", notas: "" };
  const [h, setH] = useState<Host>(blank);

  const act = async (what: string, fn: () => Promise<void>) => { setBusy(what); setErr(null); try { await fn(); } catch (e) { setErr((e as Error).message); } setBusy(null); };
  const save = () => act("save", async () => { onChange(await api<Projeto>(`${base}/hosts`, h)); setH(blank); setAdding(false); });
  const test = (n: string) => act(`t-${n}`, async () => { const r = await api<{ ok: boolean; saida: string }>(`${base}/hosts/${n}/testar`, {}); setTests((x) => ({ ...x, [n]: r })); hist.reload(); });
  const pub = key.data?.chave?.publica;

  return (
    <div className="plan-block">
      {!geral && <h2>Ambiente <span className="muted" style={{ fontWeight: 400, fontSize: ".9rem" }}>máquinas do time de operações{(p.alvos ?? []).some((a) => a.origem === "geral") || (p.ambiente?.hosts ?? []).some((h) => h.origem === "geral") ? " · inclui o ambiente geral" : ""}</span></h2>}
      {err && <div className="callout"><span className="ic">!</span><span>{err}</span></div>}

      <details className="appearance" open={!pub}>
        <summary>Chave SSH do leona {pub ? <span className="faint mono" style={{ fontSize: ".8rem" }}>{key.data?.chave?.fingerprint}</span> : "(ainda não gerada)"}</summary>
        {pub ? (
          <div className="stack" style={{ marginTop: 8 }}>
            <span className="muted" style={{ fontSize: ".84rem" }}>Coloque esta chave pública no <span className="mono">~/.ssh/authorized_keys</span> do usuário que o time usa em cada máquina (de preferência um usuário só dele, ex: <span className="mono">leona-ops</span>). Para revogar, é só tirar a linha.</span>
            <div className="cmd mono" style={{ margin: 0, wordBreak: "break-all", fontSize: ".78rem" }}>{pub}</div>
            <div><button className="btn ghost sm" onClick={() => { navigator.clipboard.writeText(pub); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copiada" : "Copiar chave pública"}</button></div>
          </div>
        ) : (
          <div className="stack" style={{ marginTop: 8 }}>
            <span className="muted" style={{ fontSize: ".84rem" }}>O time entra nas máquinas com uma chave só dele (ed25519), guardada fora do repo. Nunca usa as suas chaves.</span>
            <div><button className="btn sm" disabled={!!busy} onClick={() => act("key", async () => { await api("/api/ops/chave", {}); key.reload(); })}>Gerar chave do leona</button></div>
          </div>
        )}
      </details>

      <Alvos p={p} onChange={onChange} base={base} />

      <b style={{ fontSize: ".92rem", display: "block", marginTop: 14 }}>Máquinas (SSH) <span className="faint" style={{ fontWeight: 400, fontSize: ".8rem" }}>onde o time diagnostica e faz manutenção; as criadas por IaC entram aqui sozinhas</span></b>
      {hosts.length === 0 && !adding && <p className="muted">Nenhuma máquina ainda. Cadastre onde estão as VMs deste projeto (rede de casa, Mac mini ou nuvem) para o time de operações cuidar.</p>}
      <div className="stack">
        {hosts.map((x) => (
          <div key={x.nome} className="seg-card">
            <div className="seg-top">
              <span className="tag mono">{x.nome}</span>{x.origem === "geral" && !geral && <span className="tag">geral</span>}
              <span className="mono muted" style={{ fontSize: ".84rem" }}>{x.usuario}@{x.endereco}{x.porta !== 22 ? `:${x.porta}` : ""}</span>
              <span style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
                <button className="btn ghost sm" disabled={!!busy || !pub} title={pub ? "" : "gere a chave primeiro"} onClick={() => test(x.nome)}>{busy === `t-${x.nome}` ? "Testando…" : "Testar conexão"}</button>
                {(geral || x.origem !== "geral") && <button className="btn ghost sm" disabled={!!busy} onClick={() => { setH(x); setAdding(true); }}>Editar</button>}
                {(geral || x.origem !== "geral") && <button className="btn ghost sm" disabled={!!busy} onClick={() => act(`rm-${x.nome}`, async () => onChange(await api<Projeto>(`${base}/hosts/${x.nome}/apagar`, {})))}>Remover</button>}
              </span>
            </div>
            {x.papel && <p>{x.papel}</p>}
            {x.notas && <p className="faint" style={{ fontSize: ".84rem", whiteSpace: "pre-wrap" }}>{x.notas}</p>}
            {tests[x.nome] && <pre className={`log ${tests[x.nome].ok ? "" : "err"}`} style={{ fontSize: ".76rem", maxHeight: 140, overflow: "auto" }}>{tests[x.nome].ok ? "conectou ✓\n" : "não conectou\n"}{tests[x.nome].saida}</pre>}
          </div>
        ))}
      </div>

      {adding ? (
        <form className="card stack" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="row">
            <label className="field">Nome<input required value={h.nome} onChange={(e) => setH({ ...h, nome: e.target.value.toLowerCase() })} placeholder="vm-web" /></label>
            <label className="field">Endereço (IP ou hostname)<input required value={h.endereco} onChange={(e) => setH({ ...h, endereco: e.target.value.trim() })} placeholder="192.168.0.20" /></label>
          </div>
          <div className="row">
            <label className="field">Usuário<input required value={h.usuario} onChange={(e) => setH({ ...h, usuario: e.target.value.trim() })} /></label>
            <label className="field">Porta SSH<input type="number" min={1} max={65535} step={1} value={h.porta} onChange={(e) => setH({ ...h, porta: Number(e.target.value) })} /></label>
          </div>
          <label className="field">Para que serve<input value={h.papel} onChange={(e) => setH({ ...h, papel: e.target.value })} placeholder="ex: nginx + app Next.js de produção" /></label>
          <label className="field">O que o time precisa saber (notas)<textarea className="prose" rows={3} value={h.notas} onChange={(e) => setH({ ...h, notas: e.target.value })} placeholder="ex: Ubuntu 24.04, app em /srv/app via systemd (app.service), logs em /var/log/app. Não reiniciar o postgres." /></label>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn" disabled={!!busy}>{busy === "save" ? "Salvando…" : "Salvar máquina"}</button>
            <button type="button" className="btn ghost" onClick={() => { setAdding(false); setH(blank); }}>Cancelar</button>
          </div>
        </form>
      ) : <div style={{ marginTop: 10 }}><button className="btn ghost sm" onClick={() => setAdding(true)}>+ Adicionar máquina</button></div>}

      {!!hist.data?.historico.length && (
        <details className="appearance" style={{ marginTop: 12 }}>
          <summary>Auditoria: o que rodou nas máquinas ({hist.data.historico.length})</summary>
          <div className="stack" style={{ marginTop: 8 }}>
            {[...hist.data.historico].reverse().slice(0, 40).map((e, i) => (
              <div key={i} style={{ fontSize: ".8rem" }}>
                <span className="faint">{e.em.slice(5, 16).replace("T", " ")}</span> <b>{e.quem}</b>@<span className="mono">{e.host}</span>{" "}
                <span className={`tag ${e.classe === "perigoso" || e.classe === "estrutural" ? "strong" : ""}`}>{e.classe}</span>{" "}
                <span className="mono">{e.comando}</span>{" "}
                <span className="faint">{e.recusado ? `recusado: ${e.recusado}` : e.pendente ? `esperando seu OK: ${e.pendente}` : `saída ${e.codigo}`}</span>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
