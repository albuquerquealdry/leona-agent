"use client";
import { useEffect, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agente, Meta, Papel, Skill } from "@/lib/types";
import { Cat, ACCESSORY_LABEL, PATTERN_LABEL, SHAPE_LABEL, type Accessory, type Pattern, type Shape } from "@/components/Cat";
import { AgentCat } from "@/components/AgentCat";
import { ESPECIALIDADE, PAPEL } from "@/lib/labels";

type Draft = Omit<Agente, "max_tokens" | "budget_usd"> & { novo?: boolean };

const blank = (papel: Papel, model: string): Draft => ({
  novo: true, name: "", nick: "", model, papel, especialidade: papel === "lider" ? "produto" : "fullstack", role: "", personality: "",
  system: "", memory: [], temperature: papel === "lider" ? 0.4 : 0.3, daily_budget_usd: 1, skills: [],
  cat: { shape: "sitting", pattern: "none", accessory: papel === "lider" ? "glasses" : "none" },
});
const slug = (s: string) => s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);

export default function Gatos() {
  const list = useApi<Agente[]>("/api/agentes");
  const meta = useApi<Meta>("/api/meta").data;
  const models = useApi<string[]>("/api/modelos");
  const [draft, setDraft] = useState<Draft | null>(null);

  useEffect(() => {   // /gatos/?novo=lider abre o formulário de um líder novo; ?g=nome abre um gato
    const q = new URLSearchParams(window.location.search);
    const novo = q.get("novo");
    if (novo === "lider" || novo === "time") setDraft(blank(novo, ""));
  }, []);
  useEffect(() => {
    const g = new URLSearchParams(window.location.search).get("g");
    const a = list.data?.find((x) => x.name === g);
    if (a) setDraft(a);
  }, [list.data]);

  const lideres = (list.data ?? []).filter((a) => a.papel === "lider");
  const time = (list.data ?? []).filter((a) => a.papel === "time");

  if (draft && meta) return <Editor key={draft.name || "novo"} initial={draft} meta={meta} models={models.data ?? []} modelsErr={models.error}
    onDone={() => { setDraft(null); list.reload(); history.replaceState(null, "", "/gatos/"); }} />;

  const Group = ({ title, lead, items, papel }: { title: string; lead: string; items: Agente[]; papel: Papel }) => (
    <section className="stack">
      <div><h2 style={{ marginBottom: 2 }}>{title}</h2><p className="muted" style={{ margin: 0 }}>{lead}</p></div>
      <div className="gallery">
        {items.map((a) => (
          <button key={a.name} className="card catcard" onClick={() => setDraft(a)}>
            <AgentCat a={a} size={84} />
            <h3>{a.nick}</h3>
            <span className="tag">{ESPECIALIDADE[a.especialidade] ?? a.especialidade}</span>
            <p>{a.role || "sem descrição"}</p>
          </button>
        ))}
        <button className="card catcard adopt" onClick={() => setDraft(blank(papel, models.data?.[0] ?? ""))}><span className="plus">+</span>{papel === "lider" ? "Novo líder" : "Novo gato no time"}</button>
      </div>
    </section>
  );

  return (
    <div className="page">
      <header className="page-head">
        <h1>Gatos</h1>
        <p className="lead">Cada gato é um agente com cérebro (modelo), especialidade e jeito próprios. O líder conversa com você e planeja; o time é quem vai executar os cards.</p>
      </header>
      {list.error && <div className="callout"><span className="ic">!</span><span>{list.error}</span></div>}
      <Group title="Líderes" lead="Conduzem a conversa e montam o projeto com você." items={lideres} papel="lider" />
      <Group title="Time" lead="O líder enxerga estes gatos e distribui os cards pelo que cada um sabe." items={time} papel="time" />
    </div>
  );
}

function Editor({ initial, meta, models, modelsErr, onDone }: { initial: Draft; meta: Meta; models: string[]; modelsErr: string | null; onDone: () => void }) {
  const [d, setD] = useState<Draft>(initial);
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [note, setNote] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState(false);
  useEffect(() => { if (!d.model && models[0]) setD((x) => ({ ...x, model: models[0] })); }, [d.model, models]);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const setCat = (k: "shape" | "pattern" | "accessory", v: string) => setD((x) => ({ ...x, cat: { ...x.cat, [k]: v } }));
  const name = d.novo ? (d.name || slug(d.nick)) : d.name;

  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      const r = await api<{ aviso: string }>("/api/agentes", { ...d, name });
      if (r.aviso) { setNote(r.aviso); setBusy(false); setD((x) => ({ ...x, novo: false, name })); } else onDone();
    } catch (e2) { setErr((e2 as Error).message); setBusy(false); }
  };
  const remove = async () => { setBusy(true); try { await api(`/api/agentes/${d.name}/apagar`, {}); onDone(); } catch (e2) { setErr((e2 as Error).message); setBusy(false); } };

  return (
    <div className="page">
      <header className="page-head">
        <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onDone}>← Gatos</button>
        <h1>{d.novo ? (d.papel === "lider" ? "Novo líder" : "Novo gato no time") : d.nick}</h1>
      </header>
      <form className="editor" onSubmit={save} onInvalidCapture={(e) => { const box = (e.target as HTMLElement).closest("details"); if (box) box.open = true; }}>
        <div className="preview card">
          <Cat {...d.cat} mood="happy" size={130} label={d.nick || "gato"} className="alive" />
          <b>{d.nick || "sem nome"}</b>
          <span className="muted" style={{ fontSize: ".84rem", textAlign: "center" }}>{PAPEL[d.papel]} · {ESPECIALIDADE[d.especialidade]}</span>
          <details className="appearance" open={d.novo}>
            <summary>Aparência</summary>
            {(["shape", "pattern", "accessory"] as const).map((k) => (
              <div className="group" key={k}><b>{k === "shape" ? "Formato" : k === "pattern" ? "Pelagem" : "Acessório"}</b>
                <div className="seg">{(k === "shape" ? meta.cat.shapes : k === "pattern" ? meta.cat.patterns : meta.cat.accessories).map((v) => (
                  <button type="button" key={v} className={d.cat[k] === v ? "on" : ""} onClick={() => setCat(k, v)}>
                    {k === "shape" ? SHAPE_LABEL[v as Shape] : k === "pattern" ? PATTERN_LABEL[v as Pattern] : ACCESSORY_LABEL[v as Accessory]}
                  </button>))}</div>
              </div>))}
          </details>
        </div>

        <div className="stack">
          <div className="card stack">
            <div className="group"><b>Papel</b>
              <div className="seg">{meta.papeis.map((p) => (
                <button type="button" key={p} className={d.papel === p ? "on" : ""} onClick={() => set("papel", p)}>
                  <b>{PAPEL[p]}</b><span className="muted">{p === "lider" ? "planeja com você" : "executa os cards"}</span>
                </button>))}</div>
            </div>
            <div className="row">
              <label className="field">Apelido<input required value={d.nick} onChange={(e) => set("nick", e.target.value)} placeholder="ex: Pipoca" /></label>
              <label className="field">Nome técnico<input value={name} disabled={!d.novo} onChange={(e) => set("name", slug(e.target.value))} placeholder="gerado do apelido" /></label>
            </div>
            <div className="row">
              <label className="field">Especialidade
                <select value={d.especialidade} onChange={(e) => set("especialidade", e.target.value)}>{meta.especialidades.map((s) => <option key={s} value={s}>{ESPECIALIDADE[s] ?? s}</option>)}</select>
              </label>
              <label className="field">Cérebro (modelo)
                <select value={d.model} onChange={(e) => set("model", e.target.value)}>
                  {!models.includes(d.model) && d.model && <option value={d.model}>{d.model}</option>}
                  {models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </label>
            </div>
            {modelsErr && <span className="warn-line">{modelsErr}</span>}
            <span className="faint" style={{ fontSize: ".8rem" }}>Quer outro provider ou modelo (ex: os grátis do OpenRouter)? Adicione na tela <a href="/modelos/">Modelos</a>.</span>
            <label className="field">O que ele faz, em uma frase<input value={d.role} onChange={(e) => set("role", e.target.value)} placeholder={d.papel === "lider" ? "Transforma ideias em projetos com cards prontos" : "APIs e banco de dados em Python"} /></label>
            <label className="field">Jeito dele (personalidade)<textarea className="prose" rows={2} value={d.personality} onChange={(e) => set("personality", e.target.value)} placeholder="ex: Direto, pergunta pouco e propõe cedo." /></label>
          </div>

          <SkillsPicker nick={d.nick || "este gato"} value={d.skills ?? []} onChange={(v) => set("skills", v)} />

          <details className="card">
            <summary className="summary">Avançado: instruções, memória, criatividade e orçamento</summary>
            <div className="stack" style={{ marginTop: 14 }}>
              <label className="field">Instruções extras (entram no prompt dele)<textarea className="prose" rows={4} value={d.system} onChange={(e) => set("system", e.target.value)}
                placeholder={d.papel === "lider" ? "ex: Sempre inclua um segmento de testes. Prefira Python no back." : "ex: Use FastAPI e pytest."} /></label>
              <label className="field">O que ele lembra (um fato por linha)<textarea className="prose" rows={3} value={d.memory.join("\n")} onChange={(e) => set("memory", e.target.value.split("\n"))} /></label>
              <div className="row">
                <label className="field">Criatividade: {d.temperature.toFixed(1)}<input type="range" min={0} max={1} step={0.1} value={d.temperature} onChange={(e) => set("temperature", Number(e.target.value))} /></label>
                <label className="field">Teto por dia (US$)<input type="number" min={0.01} max={20} step="any" value={d.daily_budget_usd} onChange={(e) => set("daily_budget_usd", Number(e.target.value))} /></label>
              </div>
            </div>
          </details>

          {err && <div className="msg err">{err}</div>}
          {note && <div className="msg">{note}</div>}
          <div className="actions">
            <button className="btn" disabled={busy || !d.nick.trim() || !d.model}>{busy ? "Salvando…" : "Salvar gato"}</button>
            <button type="button" className="btn ghost" onClick={onDone}>Cancelar</button>
            {!d.novo && (confirmDel
              ? <span className="actions" style={{ marginLeft: "auto" }}><span className="muted">Apagar {d.nick}? Não dá para desfazer.</span><button type="button" className="btn sm" onClick={remove}>Apagar</button><button type="button" className="btn ghost sm" onClick={() => setConfirmDel(false)}>Não</button></span>
              : <button type="button" className="btn ghost" style={{ marginLeft: "auto" }} onClick={() => setConfirmDel(true)}>Apagar gato</button>)}
          </div>
        </div>
      </form>
    </div>
  );
}

/** Skills que este gato recebe: marca as existentes ou cria uma nova já dada para ele (vale ao salvar o gato). */
function SkillsPicker({ nick, value, onChange }: { nick: string; value: string[]; onChange: (v: string[]) => void }) {
  const all = useApi<Skill[]>("/api/skills");
  const [novo, setNovo] = useState<{ titulo: string; descricao: string; corpo: string } | null>(null);
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id]);
  const create = async () => {
    if (!novo) return;
    setBusy(true); setErr(null);
    try { const s = await api<Skill>("/api/skills", { ...novo, novo: true }); await all.reload(); onChange([...value, s.id]); setNovo(null); }
    catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="card stack">
      <div className="group"><b>Skills</b> <span className="faint" style={{ fontSize: ".8rem" }}>o que você ensinou e quer que {nick} siga (no chat e no OpenHands)</span></div>
      {all.data?.length === 0 && !novo && <span className="muted" style={{ fontSize: ".86rem" }}>Nenhuma skill criada ainda.</span>}
      {all.data?.map((s) => (
        <label key={s.id} style={{ display: "flex", gap: 8, alignItems: "flex-start", cursor: "pointer" }}>
          <input type="checkbox" checked={value.includes(s.id)} onChange={() => toggle(s.id)} style={{ marginTop: 3 }} />
          <span><b style={{ fontSize: ".9rem" }}>{s.titulo}</b>{s.descricao && <span className="muted" style={{ fontSize: ".84rem" }}> · {s.descricao}</span>}</span>
        </label>
      ))}
      {err && <span className="warn-line">{err}</span>}
      {novo ? (
        <div className="stack" style={{ borderTop: "1px solid var(--line)", paddingTop: 10 }}>
          <label className="field">Título<input value={novo.titulo} onChange={(e) => setNovo({ ...novo, titulo: e.target.value })} placeholder="ex: Diagnosticar o site fora do ar" /></label>
          <label className="field">Quando usar<input value={novo.descricao} onChange={(e) => setNovo({ ...novo, descricao: e.target.value })} placeholder="ex: quando o dono disser que o site caiu" /></label>
          <label className="field">Passo a passo<textarea className="prose mono" rows={6} value={novo.corpo} onChange={(e) => setNovo({ ...novo, corpo: e.target.value })} placeholder={"1. systemctl status nginx\n2. journalctl -u nginx -n 50 --no-pager\nNunca reiniciar o postgres sem perguntar."} /></label>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn sm" disabled={busy || !novo.titulo.trim() || !novo.corpo.trim()} onClick={create}>{busy ? "Criando…" : `Criar e dar para ${nick}`}</button>
            <button type="button" className="btn ghost sm" onClick={() => setNovo(null)}>Cancelar</button>
          </div>
        </div>
      ) : <div><button type="button" className="btn ghost sm" onClick={() => setNovo({ titulo: "", descricao: "", corpo: "" })}>+ Criar skill nova</button></div>}
    </div>
  );
}
