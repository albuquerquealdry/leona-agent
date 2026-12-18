"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import type { CatalogoItem, Provedores, Provider } from "@/lib/types";

/** Providers e modelos do gateway. Os gatos (chat e OpenHands) escolhem pelo nome; aqui se decide o que existe. */
export default function Modelos() {
  const { data, error, setData } = useApi<Provedores>("/api/provedores");
  const [busy, setBusy] = useState<string | null>(null), [err, setErr] = useState<string | null>(null), [note, setNote] = useState<string | null>(null);

  const run = async (what: string, path: string, body: unknown = {}) => {
    setBusy(what); setErr(null); setNote(null);
    try { const r = await api<Provedores & { aviso?: string }>(path, body); setData(r); if (r.aviso) setNote(r.aviso); }
    catch (e) { setErr((e as Error).message); }
    setBusy(null);
  };

  return (
    <div className="page">
      <header className="page-head">
        <h1>Modelos</h1>
        <p className="lead">Todo gato fala com a IA pelo gateway (LiteLLM). Aqui você escolhe quais providers e modelos ele oferece; depois, na tela Gatos, cada gato escolhe o cérebro dele. Vale para o chat e para o OpenHands.</p>
      </header>
      {(error || err) && <div className="callout"><span className="ic">!</span><span>{error || err}</span></div>}
      {note && <div className="callout"><span className="ic">i</span><span>{note}</span></div>}
      {data?.pendente && (
        <div className="ready-bar">
          <span>O arquivo do gateway mudou e ainda não está no ar. Aplicar reinicia o LiteLLM (uns 20 s; recusa se tiver card rodando).</span>
          <button className="btn" disabled={!!busy} onClick={() => run("aplicar", "/api/provedores/aplicar")}>{busy === "aplicar" ? "Reiniciando o gateway…" : "Aplicar"}</button>
        </div>
      )}
      {data && !data.gateway_ok && <span className="warn-line">O gateway não respondeu. Dá para editar, e o Aplicar sobe ele de novo.</span>}

      {data?.providers.map((p) => {
        const mine = data.modelos.filter((m) => m.provider === p.id);
        return (
          <section className="card stack" key={p.id} style={{ marginTop: 16 }}>
            <div style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
              <h2 style={{ margin: 0 }}>{p.nome}</h2>
              <span className={`tag ${p.chave_ok ? "" : "strong"}`}>{p.chave_ok ? "chave configurada" : "sem chave"}</span>
            </div>
            <KeyField p={p} busy={busy === `key-${p.id}`} disabled={!!busy} onSave={(chave) => run(`key-${p.id}`, `/api/provedores/${p.id}/chave`, { chave })} />
            {mine.length === 0 && <span className="muted">Nenhum modelo deste provider liberado ainda. Abra &quot;Adicionar modelo&quot; abaixo.</span>}
            {mine.map((m) => (
              <div key={m.nome} className="kv" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <b className="mono">{m.nome}</b>
                <span className="muted mono" style={{ fontSize: ".84rem" }}>{m.id}</span>
                {m.gratis && <span className="tag">grátis</span>}
                {!m.no_ar && data.gateway_ok && <span className="tag strong">falta aplicar</span>}
                <span className="faint" style={{ fontSize: ".84rem" }}>{m.em_uso.length ? `usado por ${m.em_uso.join(", ")}` : "ninguém usa"}</span>
                <span style={{ flex: 1 }} />
                <label className="faint" style={{ fontSize: ".84rem", display: "flex", gap: 6, alignItems: "center" }}>se falhar, usa
                  <select value={m.reserva ?? ""} disabled={!!busy} onChange={(e) => run(`fb-${m.nome}`, `/api/provedores/modelos/${m.nome}/reserva`, { reserva: e.target.value })}>
                    <option value="">nenhum (avisa no chat)</option>
                    {data.modelos.filter((o) => o.nome !== m.nome).map((o) => <option key={o.nome} value={o.nome}>{o.nome}{o.gratis ? " (grátis)" : ""}</option>)}
                  </select>
                </label>
                <button className="btn ghost sm" disabled={!!busy || m.em_uso.length > 0} title={m.em_uso.length ? "troque o modelo de quem usa antes" : ""}
                  onClick={() => run(`rm-${m.nome}`, `/api/provedores/modelos/${m.nome}/apagar`)}>Remover</button>
              </div>
            ))}
            <AddModel provider={p.id} ajuda={p.ajuda} catalogo={p.tem_catalogo} busy={!!busy} existing={data.modelos.map((m) => m.nome)}
              onAdd={(id, nome) => run(`add-${p.id}`, "/api/provedores/modelos", { provider: p.id, id, nome })} />
          </section>
        );
      })}
    </div>
  );
}

function AddModel({ provider, ajuda, catalogo, busy, existing, onAdd }:
  { provider: string; ajuda: string; catalogo: boolean; busy: boolean; existing: string[]; onAdd: (id: string, nome: string) => void }) {
  const [id, setId] = useState(""), [nome, setNome] = useState("");
  const [open, setOpen] = useState(false);
  const cat = useApi<CatalogoItem[]>(open && catalogo ? `/api/provedores/${provider}/catalogo` : null);
  return (
    <details className="appearance" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>Adicionar modelo</summary>
      {catalogo && (
        <div className="stack" style={{ marginTop: 8 }}>
          <span className="muted" style={{ fontSize: ".84rem" }}>Modelos grátis agora no catálogo. OpenHands e o líder precisam de <b>ferramentas</b> (tool calling); os grátis têm limite diário de chamadas.</span>
          {cat.error && <span className="warn-line">{cat.error}</span>}
          {!cat.data && !cat.error && <span className="faint">carregando o catálogo…</span>}
          {cat.data?.map((m) => {
            const name = m.sugestao, has = existing.includes(name);
            return (
              <div key={m.id} style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <span className="mono" style={{ fontSize: ".86rem" }}>{m.id}</span>
                {m.ferramentas ? <span className="tag">ferramentas</span> : <span className="tag strong">sem ferramentas</span>}
                {m.contexto && <span className="faint" style={{ fontSize: ".8rem" }}>{Math.round(m.contexto / 1000)}k de contexto</span>}
                <span style={{ flex: 1 }} />
                <button className="btn ghost sm" disabled={busy || has} onClick={() => onAdd(m.id, name)}>{has ? "já tem" : `Adicionar como ${name}`}</button>
              </div>
            );
          })}
        </div>
      )}
      <form className="row" style={{ marginTop: 10, alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); onAdd(id.trim(), nome.trim()); setId(""); setNome(""); }}>
        <label className="field">Id no provider<input required value={id} onChange={(e) => setId(e.target.value)} placeholder={ajuda} /></label>
        <label className="field">Nome no leona (opcional)<input value={nome} onChange={(e) => setNome(e.target.value.toLowerCase())} placeholder="gerado do id" /></label>
        <button className="btn" disabled={busy || !id.trim()}>Adicionar</button>
      </form>
    </details>
  );
}

function KeyField({ p, busy, disabled, onSave }: { p: Provider; busy: boolean; disabled: boolean; onSave: (chave: string) => void }) {
  const [v, setV] = useState(""), [edit, setEdit] = useState(!p.chave_ok);
  if (p.chave_ok && !edit) return (
    <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
      <span className="mono muted">{p.chave} = ••••••••••</span>
      <button className="btn ghost sm" disabled={disabled} onClick={() => setEdit(true)}>Trocar chave</button>
      <button className="btn ghost sm" disabled={disabled} onClick={() => onSave("")}>Remover chave</button>
    </div>
  );
  return (
    <form className="row" style={{ alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); onSave(v.trim()); setV(""); setEdit(false); }}>
      <label className="field">Chave de API {p.onde && <a href={p.onde} target="_blank" rel="noreferrer" className="faint" style={{ fontSize: ".8rem" }}>(pegar a chave)</a>}
        <input type="password" autoComplete="off" value={v} onChange={(e) => setV(e.target.value)} placeholder="cole aqui; fica só em infra/.env" />
      </label>
      <button className="btn" disabled={disabled || v.trim().length < 10}>{busy ? "Conferindo e reiniciando…" : "Salvar chave"}</button>
      {p.chave_ok && <button type="button" className="btn ghost" onClick={() => setEdit(false)}>Cancelar</button>}
    </form>
  );
}
