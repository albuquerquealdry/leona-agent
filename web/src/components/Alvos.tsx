"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Alvo, Projeto, TipoAlvo } from "@/lib/types";

type Teste = { ok: boolean; versao?: string; templates?: string[]; ids_em_uso?: number[]; erro?: string };

/** Onde o time de operações cria infraestrutura por IaC (ex: um Proxmox). Os tipos vêm do registro em alvos.py. */
export default function Alvos({ p, onChange, base = `/api/projetos/${p.slug}` }: { p: Projeto; onChange: (p: Projeto) => void; base?: string }) {
  const tipos = useApi<TipoAlvo[]>("/api/alvos/tipos").data ?? [];
  const list = p.alvos ?? [];
  const [form, setForm] = useState<Record<string, string> | null>(null);
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, Teste>>({});
  const tipo = tipos.find((t) => t.id === form?.tipo);

  const open = (a?: Alvo) => {
    setErr(null);
    if (a) { setEditing(true); setForm(Object.fromEntries(Object.entries(a).filter(([, v]) => typeof v === "string")) as Record<string, string>); }
    else { const t = tipos[0]; setEditing(false); setForm({ tipo: t?.id ?? "", nome: "", ...Object.fromEntries((t?.campos ?? []).map((c) => [c.id, c.padrao || ""])) }); }
  };
  const save = async () => {
    setBusy("save"); setErr(null);
    try { onChange(await api<Projeto>(`${base}/alvos`, form)); setForm(null); }
    catch (e) { setErr((e as Error).message); }
    setBusy(null);
  };
  const test = async (n: string) => {
    setBusy(`t-${n}`);
    try { setTests((x) => ({ ...x, [n]: { ...(x[n] ?? {}), ...{ erro: undefined } } })); const r = await api<Teste>(`${base}/alvos/${n}/testar`, {}); setTests((x) => ({ ...x, [n]: r })); }
    catch (e) { setTests((x) => ({ ...x, [n]: { ok: false, erro: (e as Error).message } })); }
    setBusy(null);
  };
  const remove = async (n: string) => { setBusy(`rm-${n}`); try { onChange(await api<Projeto>(`${base}/alvos/${n}/apagar`, {})); } catch (e) { setErr((e as Error).message); } setBusy(null); };

  return (
    <div className="stack" style={{ marginTop: 14 }}>
      <b style={{ fontSize: ".92rem" }}>Infraestrutura (IaC) <span className="faint" style={{ fontWeight: 400, fontSize: ".8rem" }}>onde o time cria containers e VMs com OpenTofu: plano na revisão, aplica quando você aprova</span></b>
      {err && <div className="callout"><span className="ic">!</span><span>{err}</span></div>}
      {list.length === 0 && !form && <span className="muted" style={{ fontSize: ".86rem" }}>Nenhum alvo ainda. Cadastre, por exemplo, o seu Proxmox.</span>}
      {list.map((a) => {
        const t = tipos.find((x) => x.id === a.tipo), r = tests[a.nome];
        return (
          <div key={a.nome} className="seg-card">
            <div className="seg-top">
              <span className="tag mono">{a.nome}</span>{a.origem === "geral" && !base.startsWith("/api/ambiente") && <span className="tag">geral</span>}
              <span className="muted" style={{ fontSize: ".84rem" }}>{t?.nome ?? a.tipo} · <span className="mono">{String(a.url ?? "")}</span></span>
              {Object.values(a.segredos_ok).some((v) => !v) && <span className="tag strong">falta segredo</span>}
              <span style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
                <button className="btn ghost sm" disabled={!!busy} onClick={() => test(a.nome)}>{busy === `t-${a.nome}` ? "Testando…" : "Testar conexão"}</button>
                {(a.origem !== "geral" || base.startsWith("/api/ambiente")) && <>
                  <button className="btn ghost sm" disabled={!!busy} onClick={() => open(a)}>Editar</button>
                  <button className="btn ghost sm" disabled={!!busy} onClick={() => remove(a.nome)}>Remover</button></>}
              </span>
            </div>
            {r && (r.ok
              ? <div style={{ fontSize: ".82rem" }}>conectou ✓ {r.versao} · {r.templates?.length ?? 0} templates de container{r.ids_em_uso?.length ? ` · IDs em uso: ${r.ids_em_uso.join(", ")}` : ""}</div>
              : <div className="warn-line">{r.erro}</div>)}
          </div>
        );
      })}

      {form && tipo ? (
        <form className="card stack" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="row">
            <label className="field">Tipo<select value={form.tipo} disabled={editing} onChange={(e) => setForm({ tipo: e.target.value, nome: form.nome })}>{tipos.map((t) => <option key={t.id} value={t.id}>{t.nome}</option>)}</select></label>
            <label className="field">Nome<input required value={form.nome} disabled={editing} onChange={(e) => setForm({ ...form, nome: e.target.value.toLowerCase() })} placeholder="proxmox-casa" /></label>
          </div>
          <details className="appearance" open={!editing}><summary>Como preparar o {tipo.nome}</summary><p className="muted" style={{ fontSize: ".84rem" }}>{tipo.como_preparar}</p></details>
          {tipo.campos.map((c) => c.tipo === "sim_nao" ? (
            <label key={c.id} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: ".88rem" }}>
              <input type="checkbox" checked={(form[c.id] ?? c.padrao) === "sim"} onChange={(e) => setForm({ ...form, [c.id]: e.target.checked ? "sim" : "nao" })} />{c.label}
            </label>
          ) : (
            <label key={c.id} className="field">{c.label}{!c.obrigatorio && <span className="faint"> (opcional)</span>}
              {c.id === "notas"
                ? <textarea className="prose" rows={2} value={form[c.id] ?? ""} onChange={(e) => setForm({ ...form, [c.id]: e.target.value })} placeholder={c.exemplo} />
                : <input type={c.tipo === "segredo" ? "password" : "text"} autoComplete="off" value={form[c.id] ?? ""} onChange={(e) => setForm({ ...form, [c.id]: e.target.value })}
                    placeholder={c.tipo === "segredo" && editing ? "deixe vazio para manter o atual" : c.exemplo} />}
              {c.ajuda && <span className="faint" style={{ fontSize: ".78rem" }}>{c.ajuda}</span>}
            </label>
          ))}
          <span className="faint" style={{ fontSize: ".78rem" }}>Segredos ficam no cofre do leona (fora do repo) e só chegam ao container que roda o OpenTofu. O gato nunca vê. Provider: {tipo.provider}.</span>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn" disabled={!!busy}>{busy === "save" ? "Salvando…" : "Salvar alvo"}</button>
            <button type="button" className="btn ghost" onClick={() => setForm(null)}>Cancelar</button>
          </div>
        </form>
      ) : <div><button className="btn ghost sm" disabled={!tipos.length} onClick={() => open()}>+ Adicionar alvo de infraestrutura</button></div>}
    </div>
  );
}
