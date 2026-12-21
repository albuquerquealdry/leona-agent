"use client";
import { useMemo, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agente, Skill } from "@/lib/types";
import { AgentCat } from "@/components/AgentCat";
import Markdown from "@/components/Markdown";

type Draft = Skill & { novo?: boolean };
const blank: Draft = { id: "", titulo: "", descricao: "", corpo: "", gatos: [], novo: true };
const lines = (s: string) => (s || "").split("\n").filter((l) => l.trim()).length;

/** O que o dono ensina aos gatos. Grade de cartões; editor com pré-visualização e escolha dos gatos ali mesmo. */
export default function Skills() {
  const list = useApi<Skill[]>("/api/skills");
  const cats = useApi<Agente[]>("/api/agentes").data ?? [];
  const byName = Object.fromEntries(cats.map((a) => [a.name, a]));
  const [draft, setDraft] = useState<Draft | null>(null);
  const [q, setQ] = useState("");
  const shown = useMemo(() => (list.data ?? []).filter((s) => !q.trim() || `${s.titulo} ${s.descricao} ${s.corpo}`.toLowerCase().includes(q.toLowerCase())), [list.data, q]);

  if (draft) return <Editor initial={draft} cats={cats} onDone={() => { setDraft(null); list.reload(); }} />;

  return (
    <div className="page">
      <header className="page-head">
        <h1>Skills</h1>
        <p className="lead">O que você ensina aos gatos: receitas testadas, jeitos de fazer, o que nunca fazer. Quem recebe uma skill segue ela no chat e no OpenHands.</p>
      </header>
      {list.error && <div className="callout"><span className="ic">!</span><span>{list.error}</span></div>}
      <div className="sk-bar">
        <input className="sk-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar nas skills…" aria-label="Buscar nas skills" />
        <span className="faint">{list.data ? `${list.data.length} skills` : ""}</span>
        <span style={{ flex: 1 }} />
        <button className="btn" onClick={() => setDraft(blank)}>+ Nova skill</button>
      </div>
      <div className="sk-grid">
        {shown.map((s) => (
          <button key={s.id} className="sk-card" onClick={() => setDraft({ ...s })}>
            <div className="sk-card-top">
              <h3>{s.titulo}</h3>
              <span className="faint mono" style={{ fontSize: ".72rem" }}>{lines(s.corpo)} linhas</span>
            </div>
            {s.descricao && <p className="sk-when">{/^quando\b/i.test(s.descricao) ? s.descricao.charAt(0).toUpperCase() + s.descricao.slice(1) : `Quando: ${s.descricao}`}</p>}
            <div className="sk-peek">{s.corpo.split("\n").filter((l) => l.trim() && !l.startsWith("#")).slice(0, 3).join("\n")}</div>
            <div className="sk-cats">
              {s.gatos?.length ? s.gatos.map((g) => <span key={g} className="sk-cat" title={byName[g]?.nick ?? g}><AgentCat a={byName[g]} size={22} />{byName[g]?.nick ?? g}</span>)
                : <span className="faint" style={{ fontSize: ".8rem" }}>nenhum gato tem ainda</span>}
            </div>
          </button>
        ))}
        {list.data && !shown.length && <p className="muted">Nenhuma skill {q ? "com esse texto" : "ainda"}.</p>}
      </div>
    </div>
  );
}

function Editor({ initial, cats, onDone }: { initial: Draft; cats: Agente[]; onDone: () => void }) {
  const [d, setD] = useState<Draft>(initial);
  const [gatos, setGatos] = useState<string[]>(initial.gatos ?? []);
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [confirmDel, setConfirmDel] = useState(false);
  const toggle = (n: string) => setGatos((g) => (g.includes(n) ? g.filter((x) => x !== n) : [...g, n]));
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const s = await api<Skill>("/api/skills", d);
      await api(`/api/skills/${s.id}/gatos`, { gatos });
      onDone();
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  const remove = async () => {
    setBusy(true);
    try { await api(`/api/skills/${d.id}/gatos`, { gatos: [] }); await api(`/api/skills/${d.id}/apagar`, {}); onDone(); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <div className="page wide">
      <header className="page-head">
        <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onDone}>← Skills</button>
        <h1>{d.novo ? "Nova skill" : d.titulo || "Skill"}</h1>
      </header>
      {err && <div className="callout"><span className="ic">!</span><span>{err}</span></div>}
      <div className="sk-meta card">
        <label className="field" htmlFor="sk-titulo">Título
          <input id="sk-titulo" value={d.titulo} onChange={(e) => setD({ ...d, titulo: e.target.value })} placeholder="ex: Diagnosticar o site fora do ar" /></label>
        <label className="field" htmlFor="sk-desc">Quando o gato deve usar
          <input id="sk-desc" value={d.descricao} onChange={(e) => setD({ ...d, descricao: e.target.value })} placeholder="ex: quando o dono disser que o site caiu ou está lento" /></label>
        <div className="sk-who">
          <span className="sk-label">Quem segue esta skill</span>
          <div className="sk-who-list">
            {cats.map((a) => (
              <button type="button" key={a.name} className={`sk-who-cat ${gatos.includes(a.name) ? "on" : ""}`} onClick={() => toggle(a.name)} aria-pressed={gatos.includes(a.name)}>
                <AgentCat a={a} size={26} mood={gatos.includes(a.name) ? "happy" : "idle"} />{a.nick}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="sk-split">
        <div className="sk-pane">
          <span className="sk-label">Passo a passo (markdown)</span>
          <textarea className="sk-text" value={d.corpo} onChange={(e) => setD({ ...d, corpo: e.target.value })} spellCheck={false}
            placeholder={"## Antes de mexer\n1. `systemctl status nginx`\n2. `journalctl -u nginx -n 50 --no-pager`\n\n## Nunca\n- reiniciar o postgres sem perguntar ao dono"} />
        </div>
        <div className="sk-pane">
          <span className="sk-label">Como o gato vai ler</span>
          <div className="sk-preview">{d.corpo.trim() ? <Markdown text={d.corpo} /> : <span className="faint">A pré-visualização aparece aqui.</span>}</div>
        </div>
      </div>
      <div className="actions">
        <button className="btn" disabled={busy || !d.titulo.trim() || !d.corpo.trim()} onClick={save}>{busy ? "Salvando…" : "Salvar skill"}</button>
        <button className="btn ghost" onClick={onDone}>Cancelar</button>
        {!d.novo && (confirmDel
          ? <span className="actions" style={{ marginLeft: "auto" }}><span className="muted">Apagar "{d.titulo}"? Os gatos deixam de seguir.</span><button className="btn sm" onClick={remove}>Apagar</button><button className="btn ghost sm" onClick={() => setConfirmDel(false)}>Não</button></span>
          : <button className="btn ghost" style={{ marginLeft: "auto" }} onClick={() => setConfirmDel(true)}>Apagar skill</button>)}
      </div>
    </div>
  );
}
