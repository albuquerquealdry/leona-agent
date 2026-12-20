"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import { ESPECIALIDADE } from "@/lib/labels";
import type { Meta, Skill } from "@/lib/types";

/** O que o dono ensina aos gatos: runbooks em skills/<id>.md, entram no prompt de quem tem a especialidade. */
export default function Skills() {
  const list = useApi<Skill[]>("/api/skills");
  const meta = useApi<Meta>("/api/meta").data;
  const [draft, setDraft] = useState<(Skill & { novo?: boolean }) | null>(null);
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const blank = { id: "", titulo: "", descricao: "", especialidades: [], corpo: "", novo: true };

  const save = async () => {
    if (!draft) return;
    setBusy(true); setErr(null);
    try { await api("/api/skills", draft); setDraft(null); list.reload(); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const remove = async (id: string) => { setBusy(true); try { await api(`/api/skills/${id}/apagar`, {}); setDraft(null); list.reload(); } catch (e) { setErr((e as Error).message); } setBusy(false); };

  if (draft && meta) return (
    <div className="page">
      <header className="page-head">
        <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={() => setDraft(null)}>← Skills</button>
        <h1>{draft.novo ? "Nova skill" : draft.titulo}</h1>
      </header>
      {err && <div className="callout"><span className="ic">!</span><span>{err}</span></div>}
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <label className="field">Título<input required value={draft.titulo} onChange={(e) => setDraft({ ...draft, titulo: e.target.value })} placeholder="ex: Diagnosticar o site fora do ar" /></label>
        <label className="field">Quando usar (uma frase)<input value={draft.descricao} onChange={(e) => setDraft({ ...draft, descricao: e.target.value })} placeholder="ex: quando o dono disser que o site caiu ou está lento" /></label>
        <div className="group"><b>Quem aprende</b> <span className="faint" style={{ fontSize: ".8rem" }}>nenhuma marcada = todos os gatos</span>
          <div className="seg">{meta.especialidades.map((s) => {
            const on = draft.especialidades.includes(s);
            return <button type="button" key={s} className={on ? "on" : ""} onClick={() => setDraft({ ...draft, especialidades: on ? draft.especialidades.filter((x) => x !== s) : [...draft.especialidades, s] })}>{ESPECIALIDADE[s] ?? s}</button>;
          })}</div>
        </div>
        <label className="field">Passo a passo (markdown)<textarea className="prose mono" rows={14} value={draft.corpo} onChange={(e) => setDraft({ ...draft, corpo: e.target.value })}
          placeholder={"1. Ver se o nginx está de pé: systemctl status nginx\n2. Últimos erros: journalctl -u nginx -n 50 --no-pager\n3. Se for o app: systemctl restart app e conferir curl -sI localhost:3000\nNunca: reiniciar o postgres sem me perguntar."} /></label>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" disabled={busy}>{busy ? "Salvando…" : "Salvar skill"}</button>
          <button type="button" className="btn ghost" onClick={() => setDraft(null)}>Cancelar</button>
          {!draft.novo && <button type="button" className="btn ghost" style={{ marginLeft: "auto" }} disabled={busy} onClick={() => remove(draft.id)}>Apagar skill</button>}
        </div>
      </form>
    </div>
  );

  return (
    <div className="page">
      <header className="page-head">
        <h1>Skills</h1>
        <p className="lead">O que você ensina aos gatos: runbooks, jeitos de fazer, o que nunca fazer. Cada skill entra no prompt dos gatos da especialidade marcada, no chat e no OpenHands. Ficam em <span className="mono">skills/</span> no repo.</p>
      </header>
      {(list.error || err) && <div className="callout"><span className="ic">!</span><span>{list.error || err}</span></div>}
      <div><button className="btn" onClick={() => setDraft(blank)}>+ Nova skill</button></div>
      <div className="stack" style={{ marginTop: 16 }}>
        {list.data?.length === 0 && <p className="muted">Nenhuma skill ainda.</p>}
        {list.data?.map((s) => (
          <button key={s.id} className="card" style={{ textAlign: "left", cursor: "pointer" }} onClick={() => setDraft(s)}>
            <b>{s.titulo}</b> <span className="faint" style={{ fontSize: ".82rem" }}>{s.especialidades.length ? s.especialidades.map((e) => ESPECIALIDADE[e] ?? e).join(", ") : "todos os gatos"}</span>
            {s.descricao && <div className="muted" style={{ fontSize: ".86rem" }}>{s.descricao}</div>}
          </button>
        ))}
      </div>
    </div>
  );
}
