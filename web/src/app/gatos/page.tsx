"use client";
import { useEffect, useMemo, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agente, Capacidade, Catalogo, Meta, ModeloGato, Papel, Regra, Skill } from "@/lib/types";
import { Cat, ACCESSORY_LABEL, PATTERN_LABEL, SHAPE_LABEL, type Accessory, type Pattern, type Shape } from "@/components/Cat";
import { AgentCat } from "@/components/AgentCat";
import { ESPECIALIDADE, PAPEL } from "@/lib/labels";

type Draft = Omit<Agente, "max_tokens" | "budget_usd"> & { novo?: boolean };

const slug = (s: string) => s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)];

// que grupos de regras fazem sentido para cada especialidade (o resto fica em "outras")
const RULE_GROUPS: Record<string, string[]> = {
  front: ["front"], design: ["front"], mobile: ["front"], back: ["back"], dados: ["back"], fullstack: ["front", "back"],
  qa: ["qa"], docs: ["docs"], sre: ["ops"], redes: ["ops"], infra: ["ops"], produto: ["lider"],
};
const GROUP_LABEL: Record<string, string> = { geral: "Gerais", front: "Front-end", back: "Back-end", qa: "Qualidade", docs: "Documentação", ops: "Operações", lider: "Liderança" };
const TABS: { id: string; label: string; test: (m: ModeloGato) => boolean }[] = [
  { id: "todos", label: "Todos", test: () => true },
  { id: "lider", label: "Líderes", test: (m) => m.papel === "lider" },
  { id: "dev", label: "Desenvolvimento", test: (m) => m.papel === "time" && ["front", "back", "fullstack", "mobile", "dados", "design"].includes(m.especialidade) },
  { id: "ops", label: "Operações", test: (m) => ["sre", "redes", "infra"].includes(m.especialidade) },
  { id: "qa", label: "Qualidade e docs", test: (m) => ["qa", "docs"].includes(m.especialidade) },
];

/** As instruções do gato = uma linha por regra ligada + texto livre. Lendo de volta: regra ligada se a linha dela está lá. */
function splitSystem(system: string, regras: Regra[]) {
  const lines = (system || "").split("\n");
  const on = regras.filter((r) => lines.some((l) => l.replace(/^-\s*/, "").trim() === r.texto)).map((r) => r.id);
  const texts = new Set(regras.filter((r) => on.includes(r.id)).map((r) => r.texto));
  const extra = lines.filter((l) => !texts.has(l.replace(/^-\s*/, "").trim())).join("\n").trim();
  return { on, extra };
}
function joinSystem(on: string[], extra: string, regras: Regra[]) {
  const lines = regras.filter((r) => on.includes(r.id)).map((r) => `- ${r.texto}`);
  return [...lines, ...(extra.trim() ? ["", extra.trim()] : [])].join("\n").trim();
}

function fromTemplate(m: ModeloGato | null, papel: Papel, model: string, cat: Catalogo, taken: string[]): Draft {
  const regras = cat.regras;
  const free = cat.nomes.filter((n) => !taken.includes(slug(n)));
  const nick = pick(free.length ? free : cat.nomes) ?? "";
  const jeito = cat.jeitos.find((j) => j.id === m?.jeito);
  return {
    novo: true, name: "", nick, model, papel: m?.papel ?? papel, especialidade: m?.especialidade ?? (papel === "lider" ? "produto" : "fullstack"),
    role: m?.role ?? "", personality: jeito?.texto ?? "", system: joinSystem(m?.regras ?? [], "", regras), memory: [],
    temperature: m?.temperature ?? (papel === "lider" ? 0.4 : 0.3), daily_budget_usd: 1, skills: [],
    capacidades: ["sre", "redes"].includes(m?.especialidade ?? "") ? ["cards", "maquinas", "iac", "deploy"] : ["cards", "rodar_local"],
    cat: m?.cat ?? { shape: "sitting", pattern: "none", accessory: papel === "lider" ? "glasses" : "none" },
  };
}

export default function Gatos() {
  const list = useApi<Agente[]>("/api/agentes");
  const meta = useApi<Meta>("/api/meta").data;
  const models = useApi<string[]>("/api/modelos");
  const cat = useApi<Catalogo>("/api/gatos/catalogo").data;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [gallery, setGallery] = useState<string | null>(null);   // aba da galeria aberta (novo gato)

  useEffect(() => {   // /gatos/?novo=lider|time abre a galeria; ?g=nome abre um gato
    const novo = new URLSearchParams(window.location.search).get("novo");
    if (novo === "lider") setGallery("lider");
    if (novo === "time") setGallery("todos");
  }, []);
  useEffect(() => {
    const g = new URLSearchParams(window.location.search).get("g");
    const a = list.data?.find((x) => x.name === g);
    if (a) setDraft(a);
  }, [list.data]);

  const close = () => { setDraft(null); setGallery(null); list.reload(); history.replaceState(null, "", "/gatos/"); };
  const taken = (list.data ?? []).map((a) => a.name);

  if (draft && meta && cat) return <Editor key={draft.name || "novo"} initial={draft} meta={meta} cat={cat} models={models.data ?? []} modelsErr={models.error} onDone={close} />;
  if (gallery && cat) return <Gallery cat={cat} tab={gallery} setTab={setGallery} onBack={close}
    onPick={(m, papel) => { setDraft(fromTemplate(m, papel, models.data?.[0] ?? "", cat, taken)); setGallery(null); }} />;

  const lideres = (list.data ?? []).filter((a) => a.papel === "lider");
  const time = (list.data ?? []).filter((a) => a.papel === "time");
  const Group = ({ title, lead, items, tab }: { title: string; lead: string; items: Agente[]; tab: string }) => (
    <section className="stack">
      <div><h2 style={{ marginBottom: 2 }}>{title}</h2><p className="muted" style={{ margin: 0 }}>{lead}</p></div>
      <div className="gallery">
        {items.map((a) => (
          <button key={a.name} className="card catcard" onClick={() => setDraft(a)}>
            <AgentCat a={a} size={84} />
            <h3>{a.nick}</h3>
            <span className="tag">{ESPECIALIDADE[a.especialidade] ?? a.especialidade}</span>
            <p>{a.role || "sem descrição"}</p>
            <span className="faint mono" style={{ fontSize: ".72rem" }}>{a.model}{a.skills?.length ? ` · ${a.skills.length} skill${a.skills.length > 1 ? "s" : ""}` : ""}</span>
          </button>
        ))}
        <button className="card catcard adopt" onClick={() => setGallery(tab)}><span className="plus">+</span>{tab === "lider" ? "Novo líder" : "Novo gato no time"}</button>
      </div>
    </section>
  );

  return (
    <div className="page">
      <header className="page-head">
        <h1>Gatos</h1>
        <p className="lead">Cada gato é um agente com cérebro (modelo), especialidade e jeito próprios. O líder conversa com você e planeja; o time executa os cards.</p>
      </header>
      {list.error && <div className="callout"><span className="ic">!</span><span>{list.error}</span></div>}
      <Group title="Líderes" lead="Conduzem a conversa e montam o projeto com você." items={lideres} tab="lider" />
      <Group title="Time" lead="O líder enxerga estes gatos e distribui os cards pelo que cada um sabe." items={time} tab="todos" />
    </div>
  );
}

function Gallery({ cat, tab, setTab, onPick, onBack }: { cat: Catalogo; tab: string; setTab: (t: string) => void; onPick: (m: ModeloGato | null, papel: Papel) => void; onBack: () => void }) {
  const t = TABS.find((x) => x.id === tab) ?? TABS[0];
  const items = cat.modelos.filter(t.test);
  const jeito = (id: string) => cat.jeitos.find((j) => j.id === id)?.label ?? id;
  return (
    <div className="page">
      <header className="page-head">
        <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onBack}>← Gatos</button>
        <h1>Que gato você quer?</h1>
        <p className="lead">Escolha um modelo pronto: ele já vem com especialidade, jeito e regras. Depois é só dar um nome e escolher o cérebro.</p>
      </header>
      <div className="tpl-tabs">{TABS.map((x) => <button key={x.id} className={`chip ${x.id === t.id ? "on" : ""}`} onClick={() => setTab(x.id)}>{x.label}</button>)}</div>
      <div className="tpl-grid">
        {items.map((m) => (
          <button key={m.id} className="card tpl" onClick={() => onPick(m, m.papel)}>
            <Cat {...m.cat} mood="happy" size={104} label={m.titulo} className="alive" />
            <h3>{m.titulo}</h3>
            <p>{m.resumo}</p>
            <div className="tpl-meta">
              <span className="tag">{m.papel === "lider" ? "líder" : ESPECIALIDADE[m.especialidade] ?? m.especialidade}</span>
              <span className="tag">{jeito(m.jeito)}</span>
              <span className="faint">{m.regras.length} regras</span>
            </div>
          </button>
        ))}
        <button className="card tpl blank" onClick={() => onPick(null, t.id === "lider" ? "lider" : "time")}>
          <span className="plus">+</span><h3>Do zero</h3><p>Um gato em branco para você montar do seu jeito.</p>
        </button>
      </div>
    </div>
  );
}

function Editor({ initial, meta, cat, models, modelsErr, onDone }: { initial: Draft; meta: Meta; cat: Catalogo; models: string[]; modelsErr: string | null; onDone: () => void }) {
  const [d, setD] = useState<Draft>({ ...initial, skills: initial.skills ?? [],
    capacidades: initial.capacidades?.length ? initial.capacidades : (initial.capacidades_efetivas ?? []) });
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [note, setNote] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState(false), [moreRules, setMoreRules] = useState(false);
  useEffect(() => { if (!d.model && models[0]) setD((x) => ({ ...x, model: models[0] })); }, [d.model, models]);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const setCat = (k: "shape" | "pattern" | "accessory", v: string) => setD((x) => ({ ...x, cat: { ...x.cat, [k]: v } }));
  const name = d.novo ? (d.name || slug(d.nick)) : d.name;

  const { on, extra } = useMemo(() => splitSystem(d.system, cat.regras), [d.system, cat.regras]);
  const setRules = (ids: string[], text = extra) => set("system", joinSystem(ids, text, cat.regras));
  const toggle = (id: string) => setRules(on.includes(id) ? on.filter((x) => x !== id) : [...on, id]);
  const jeito = cat.jeitos.find((j) => j.texto === d.personality);
  const mine = d.papel === "lider" ? ["lider"] : RULE_GROUPS[d.especialidade] ?? [];
  const groups = [...mine, "geral"];
  const others = [...new Set(cat.regras.map((r) => r.grupo))].filter((g) => !groups.includes(g));
  const shuffle = () => setD((x) => ({ ...x, cat: { shape: pick(meta.cat.shapes), pattern: pick(meta.cat.patterns), accessory: pick(meta.cat.accessories) } as Draft["cat"] }));

  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      const r = await api<{ aviso: string }>("/api/agentes", { ...d, name });
      if (r.aviso) { setNote(r.aviso); setBusy(false); setD((x) => ({ ...x, novo: false, name })); } else onDone();
    } catch (e2) { setErr((e2 as Error).message); setBusy(false); }
  };
  const remove = async () => { setBusy(true); try { await api(`/api/agentes/${d.name}/apagar`, {}); onDone(); } catch (e2) { setErr((e2 as Error).message); setBusy(false); } };

  const RuleChips = ({ g }: { g: string }) => (
    <div className="stack" style={{ gap: 6 }}>
      <span className="faint" style={{ fontSize: ".76rem", textTransform: "uppercase", letterSpacing: ".04em" }}>{GROUP_LABEL[g] ?? g}</span>
      <div className="chips">{cat.regras.filter((r) => r.grupo === g).map((r) => (
        <button type="button" key={r.id} title={r.texto} className={`chip ${on.includes(r.id) ? "on" : ""}`} onClick={() => toggle(r.id)}>{on.includes(r.id) ? "✓ " : ""}{r.label}</button>
      ))}</div>
    </div>
  );

  return (
    <div className="page">
      <header className="page-head">
        <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onDone}>← Gatos</button>
        <h1>{d.novo ? `Novo ${d.papel === "lider" ? "líder" : "gato"}${d.nick ? `: ${d.nick}` : ""}` : d.nick}</h1>
      </header>
      <form className="editor" onSubmit={save} onInvalidCapture={(e) => { const box = (e.target as HTMLElement).closest("details"); if (box) box.open = true; }}>
        <div className="preview card">
          <Cat {...d.cat} mood="happy" size={140} label={d.nick || "gato"} className="alive" />
          <b style={{ fontSize: "1.1rem" }}>{d.nick || "sem nome"}</b>
          <span className="tag">{PAPEL[d.papel]} · {ESPECIALIDADE[d.especialidade] ?? d.especialidade}</span>
          {d.role && <span className="muted" style={{ fontSize: ".84rem", textAlign: "center" }}>{d.role}</span>}
          {jeito && <span className="faint" style={{ fontSize: ".8rem" }}>jeito {jeito.label.toLowerCase()} · {on.length} regras{d.skills.length ? ` · ${d.skills.length} skills` : ""}</span>}
          <button type="button" className="btn ghost sm" onClick={shuffle}>🎲 Outra carinha</button>
          <details className="appearance">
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
            <div className="row" style={{ alignItems: "flex-end" }}>
              <label className="field">Nome<input required value={d.nick} onChange={(e) => set("nick", e.target.value)} placeholder="ex: Pipoca" /></label>
              {d.novo && <button type="button" className="btn ghost sm" style={{ marginBottom: 4 }} onClick={() => set("nick", pick(cat.nomes))}>🎲 Sortear</button>}
              <label className="field">Cérebro (modelo)
                <select value={d.model} onChange={(e) => set("model", e.target.value)}>
                  {!models.includes(d.model) && d.model && <option value={d.model}>{d.model}</option>}
                  {models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </label>
            </div>
            {modelsErr && <span className="warn-line">{modelsErr}</span>}
            <label className="field">O que faz, em uma frase<input value={d.role} onChange={(e) => set("role", e.target.value)} placeholder="ex: APIs em Python com FastAPI" /></label>
          </div>

          <div className="card stack">
            <div className="group"><b>Jeito</b> <span className="faint" style={{ fontSize: ".8rem" }}>como {d.nick || "ele"} conversa e trabalha</span></div>
            <div className="chips">{cat.jeitos.map((j) => (
              <button type="button" key={j.id} className={`chip ${jeito?.id === j.id ? "on" : ""}`} onClick={() => set("personality", j.texto)}>{j.label}</button>
            ))}</div>
            <span className="muted" style={{ fontSize: ".84rem" }}>{jeito ? jeito.resumo : d.personality ? "jeito personalizado (veja em Avançado)" : "escolha um jeito"}</span>
          </div>

          <div className="card stack">
            <div className="group"><b>Regras</b> <span className="faint" style={{ fontSize: ".8rem" }}>clique para ligar ou desligar; viram as instruções dele</span></div>
            {groups.map((g) => <RuleChips key={g} g={g} />)}
            {others.length > 0 && (moreRules ? others.map((g) => <RuleChips key={g} g={g} />)
              : <div><button type="button" className="btn ghost sm" onClick={() => setMoreRules(true)}>Ver regras de outras áreas</button></div>)}
          </div>

          {d.papel === "time" && <CapsPicker nick={d.nick || "este gato"} caps={meta.capacidades ?? []} value={d.capacidades ?? []} onChange={(v) => set("capacidades", v)} />}

          <SkillsPicker nick={d.nick || "este gato"} value={d.skills} onChange={(v) => set("skills", v)} />

          <details className="card">
            <summary className="summary">Avançado: papel, especialidade, texto livre, memória e orçamento</summary>
            <div className="stack" style={{ marginTop: 14 }}>
              <div className="group"><b>Papel</b>
                <div className="seg">{meta.papeis.map((p) => (
                  <button type="button" key={p} className={d.papel === p ? "on" : ""} onClick={() => set("papel", p)}>
                    <b>{PAPEL[p]}</b><span className="muted">{p === "lider" ? "planeja com você" : "executa os cards"}</span>
                  </button>))}</div>
              </div>
              <div className="row">
                <label className="field">Especialidade
                  <select value={d.especialidade} onChange={(e) => set("especialidade", e.target.value)}>{meta.especialidades.map((s) => <option key={s} value={s}>{ESPECIALIDADE[s] ?? s}</option>)}</select>
                </label>
                <label className="field">Nome técnico<input value={name} disabled={!d.novo} onChange={(e) => set("name", slug(e.target.value))} placeholder="gerado do nome" /></label>
              </div>
              <label className="field">Personalidade (texto)<textarea className="prose" rows={2} value={d.personality} onChange={(e) => set("personality", e.target.value)} /></label>
              <label className="field">Instruções além das regras<textarea className="prose" rows={3} value={extra} onChange={(e) => setRules(on, e.target.value)}
                placeholder="ex: Use Tailwind. O banco é Postgres." /></label>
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
            <button className="btn" disabled={busy || !d.nick.trim() || !d.model}>{busy ? "Salvando…" : d.novo ? `Adotar ${d.nick || "gato"}` : "Salvar gato"}</button>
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

/** Skills que este gato recebe: cartões para ligar/desligar, ou criar uma nova já dada para ele (vale ao salvar o gato). */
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
  const on = (all.data ?? []).filter((s) => value.includes(s.id)).length;
  return (
    <div className="card stack">
      <div className="sk-head">
        <div><b>Skills</b> <span className="faint" style={{ fontSize: ".8rem" }}>o que {nick} segue no chat e no OpenHands</span></div>
        <span className="faint" style={{ fontSize: ".8rem" }}>{on ? `${on} ligada${on > 1 ? "s" : ""}` : "nenhuma ligada"}</span>
      </div>
      {all.data?.length === 0 && !novo && <span className="muted" style={{ fontSize: ".86rem" }}>Nenhuma skill criada ainda.</span>}
      <div className="sk-tiles">
        {all.data?.map((s) => {
          const sel = value.includes(s.id);
          return (
            <button type="button" key={s.id} className={`sk-tile ${sel ? "on" : ""}`} onClick={() => toggle(s.id)} aria-pressed={sel}>
              <span className="sk-tick" aria-hidden>{sel ? "✓" : ""}</span>
              <span className="sk-tile-body">
                <b>{s.titulo}</b>
                {s.descricao && <span>{s.descricao}</span>}
              </span>
            </button>
          );
        })}
      </div>
      {err && <span className="warn-line">{err}</span>}
      {novo ? (
        <div className="sk-new stack">
          <div className="row">
            <label className="field" htmlFor="nova-sk-t">Título<input id="nova-sk-t" value={novo.titulo} onChange={(e) => setNovo({ ...novo, titulo: e.target.value })} placeholder="ex: Diagnosticar o site fora do ar" /></label>
            <label className="field" htmlFor="nova-sk-d">Quando usar<input id="nova-sk-d" value={novo.descricao} onChange={(e) => setNovo({ ...novo, descricao: e.target.value })} placeholder="ex: quando o site cair" /></label>
          </div>
          <label className="field" htmlFor="nova-sk-c">Passo a passo<textarea id="nova-sk-c" className="sk-text" rows={6} value={novo.corpo} onChange={(e) => setNovo({ ...novo, corpo: e.target.value })} placeholder={"1. `systemctl status nginx`\n2. `journalctl -u nginx -n 50 --no-pager`\n- Nunca reiniciar o postgres sem perguntar."} /></label>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn sm" disabled={busy || !novo.titulo.trim() || !novo.corpo.trim()} onClick={create}>{busy ? "Criando…" : `Criar e dar para ${nick}`}</button>
            <button type="button" className="btn ghost sm" onClick={() => setNovo(null)}>Cancelar</button>
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn ghost sm" onClick={() => setNovo({ titulo: "", descricao: "", corpo: "" })}>+ Criar skill nova</button>
          <a className="btn ghost sm" href="/skills/">Ver todas as skills</a>
        </div>
      )}
    </div>
  );
}

/** O que o gato pode fazer: cada capacidade liga um conjunto de ferramentas. As perigosas mexem em infraestrutura. */
function CapsPicker({ nick, caps, value, onChange }: { nick: string; caps: Capacidade[]; value: string[]; onChange: (v: string[]) => void }) {
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id]);
  return (
    <div className="card stack">
      <div className="sk-head">
        <div><b>O que {nick} pode fazer</b> <span className="faint" style={{ fontSize: ".8rem" }}>cada item liga as ferramentas dele no chat</span></div>
        <span className="faint" style={{ fontSize: ".8rem" }}>{value.length} de {caps.length}</span>
      </div>
      <div className="sk-tiles">
        {caps.map((c) => {
          const sel = value.includes(c.id);
          return (
            <button type="button" key={c.id} className={`sk-tile ${sel ? "on" : ""}`} onClick={() => toggle(c.id)} aria-pressed={sel}>
              <span className="sk-tick" aria-hidden>{sel ? "✓" : ""}</span>
              <span className="sk-tile-body">
                <b>{c.label}{c.perigosa && <span className="cap-risk"> · mexe em infraestrutura</span>}</b>
                <span>{c.resumo}</span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
