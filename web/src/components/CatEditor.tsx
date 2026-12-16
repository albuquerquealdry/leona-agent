"use client";
import { useEffect, useMemo, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, Meta, Profile, ToolInfo } from "@/lib/types";
import { FORMATS, RULES, TEMPLATES, TONES, composePrompt, type Template } from "@/lib/agentTemplates";
import { ACCESSORY_LABEL, Cat, PATTERN_LABEL, SHAPE_LABEL } from "./Cat";
import { ToolPicker } from "./ToolPicker";

function Picker<T extends string>({ title, options, value, onPick, render }: { title: string; options: T[]; value: T; onPick: (v: T) => void; render: (v: T) => React.ReactNode }) {
  return <div className="group"><b>{title}</b><div className="seg">{options.map((o) => <button key={o} className={o === value ? "on" : ""} onClick={() => onPick(o)} type="button" aria-pressed={o === value}>{render(o)}</button>)}</div></div>;
}

export function CatEditor({ initial, isNew, meta, models, offline, onBack }: { initial: Agent; isNew: boolean; meta: Meta; models: string[]; offline?: boolean; onBack: () => void }) {
  const tools = useApi<ToolInfo[]>("/api/tools");
  const hasProfile = !!initial.profile && Object.keys(initial.profile).length > 0;
  const [d, setD] = useState<Agent>({ ...initial, profile: hasProfile ? initial.profile : { manual: !isNew, tone: "direto", format: "resumo", rules: ["portugues"] } });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const set = <K extends keyof Agent>(k: K, v: Agent[K]) => setD((p) => ({ ...p, [k]: v }));
  const setP = (patch: Partial<Profile>) => setD((p) => ({ ...p, profile: { ...p.profile, ...patch } }));
  const manual = !!d.profile.manual;

  const toolList = useMemo(() => (tools.data ?? []).filter((t) => d.grants.some((g) => g.tool === t.name && g.policy !== "deny"))
    .map((t) => ({ name: t.name, label: t.label, ask: d.grants.find((g) => g.tool === t.name)?.policy === "ask" })), [tools.data, d.grants]);
  const generated = composePrompt(d.name, d.profile, toolList);
  useEffect(() => { if (!manual) setD((p) => ({ ...p, system: generated })); }, [generated, manual]);

  const applyTemplate = (t: Template) => setD((p) => ({ ...p, role: t.role, cat: t.cat, grants: t.grants, temperature: t.temperature, max_tokens: t.max_tokens, profile: { ...t.profile, manual: false } }));
  const save = async () => {
    try {
      const r = await api<{ aviso?: string }>(isNew ? "/api/agents" : `/api/agents/${d.name}`, d);
      setMsg({ ok: true, text: `${isNew ? "Gatinho adotado" : "Salvo"} em agents/${d.name}.md${r.aviso ? "\n" + r.aviso : ""}` });
      if (isNew) setTimeout(onBack, 900);
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const del = async () => {
    if (!confirm(`Apagar o gatinho ${d.name}? O arquivo agents/${d.name}.md será removido.`)) return;
    try { await api(`/api/agents/${d.name}/delete`, {}); onBack(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const toggleRule = (id: string) => setP({ rules: d.profile.rules?.includes(id) ? d.profile.rules.filter((r) => r !== id) : [...(d.profile.rules ?? []), id] });

  return (
    <div className="page" style={{ maxWidth: 1080 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <button className="btn ghost sm" onClick={onBack}>← Voltar</button>
        <h1 style={{ fontSize: "1.8rem" }}>{isNew ? "Adotar um gatinho" : d.name}</h1>
      </div>
      {offline && <div className="callout"><span className="ic">!</span><span>O gateway não respondeu, então só aparecem os modelos já em uso.</span></div>}

      {isNew && (
        <section className="card"><h2>Comece por um modelo</h2>
          <div className="tmpl-grid">{TEMPLATES.map((t) => (
            <button key={t.id} type="button" className={`tmpl ${d.profile.template === t.id ? "on" : ""}`} onClick={() => applyTemplate(t)}>
              <Cat {...t.cat} size={56} /><span><b>{t.label}</b><span className="muted">{t.desc}</span></span>
            </button>))}</div>
        </section>)}

      <div className="editor">
        <aside className="card preview">
          <Cat {...d.cat} mood="happy" size={160} label={d.name} className="alive" />
          <h3>{d.name || "sem nome"}</h3>
          <p className="muted" style={{ margin: 0, textAlign: "center", fontSize: ".86rem" }}>{d.role || "o que ele faz?"}</p>
          <div className="chips" style={{ justifyContent: "center" }}>{toolList.map((t) => <span key={t.name} className={`tag ${t.ask ? "solid" : "line"}`}>{t.label.replace(/^GitHub: /, "")}</span>)}</div>
          <details className="appearance"><summary>Aparência</summary>
            <Picker title="Formato" options={meta.shapes} value={d.cat.shape} onPick={(shape) => set("cat", { ...d.cat, shape })} render={(s) => <><Cat shape={s} pattern={d.cat.pattern} size={46} />{SHAPE_LABEL[s]}</>} />
            <Picker title="Pelagem" options={meta.patterns} value={d.cat.pattern} onPick={(pattern) => set("cat", { ...d.cat, pattern })} render={(p) => <><Cat shape={d.cat.shape} pattern={p} size={46} />{PATTERN_LABEL[p]}</>} />
            <Picker title="Acessório" options={meta.accessories} value={d.cat.accessory} onPick={(accessory) => set("cat", { ...d.cat, accessory })} render={(a) => <><Cat shape={d.cat.shape} accessory={a} size={40} />{ACCESSORY_LABEL[a]}</>} />
          </details>
        </aside>

        <div style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <section className="card"><h2>Quem é</h2>
            <div className="row">
              {isNew && <label className="field">Nome (minúsculas, sem espaço)<input value={d.name} onChange={(e) => set("name", e.target.value.toLowerCase().trim())} placeholder="ex: seguranca" /></label>}
              <label className="field" style={{ flex: 2 }}>O que ele faz (uma frase, aparece para o Gerente)<input value={d.role} onChange={(e) => set("role", e.target.value)} /></label>
            </div>
          </section>

          <section className="card"><h2>Ferramentas</h2>
            <p className="muted" style={{ marginTop: -6 }}>Clique para ligar. Tudo desligado é o padrão. Ações para fora pedem a sua aprovação, a menos que você escolha automático.</p>
            <ToolPicker grants={d.grants} onChange={(g) => set("grants", g)} />
          </section>

          <section className="card"><h2>Como ele trabalha</h2>
            {manual ? (
              <div className="callout"><span className="ic">i</span><span>Este gatinho tem instruções escritas à mão. <button className="btn ghost sm" onClick={() => setP({ manual: false })}>Montar por cliques</button> recomeça a partir das escolhas abaixo.</span></div>
            ) : (<>
              <label className="field">Objetivo<textarea rows={2} value={d.profile.objective ?? ""} onChange={(e) => setP({ objective: e.target.value })} placeholder="ex: garantir que o código não tem segredos nem falhas de segurança" style={{ fontFamily: "var(--sans)" }} /></label>
              <div className="group" style={{ marginTop: 12 }}><b>Tom</b><div className="pills">{Object.keys(TONES).map((k) => <button key={k} type="button" className={`pill ${d.profile.tone === k ? "on" : ""}`} onClick={() => setP({ tone: k })}>{k === "didatico" ? "didático" : k}</button>)}</div></div>
              <div className="group" style={{ marginTop: 12 }}><b>Formato da resposta</b><div className="pills">{Object.entries(FORMATS).map(([k, v]) => <button key={k} type="button" className={`pill ${d.profile.format === k ? "on" : ""}`} onClick={() => setP({ format: k })}>{v.label}</button>)}</div></div>
              <div className="group" style={{ marginTop: 12 }}><b>Regras</b>
                <div className="rules">{RULES.map((r) => <label key={r.id} className={`rule ${d.profile.rules?.includes(r.id) ? "on" : ""}`}><input type="checkbox" checked={!!d.profile.rules?.includes(r.id)} onChange={() => toggleRule(r.id)} />{r.text}</label>)}</div></div>
              <label className="field" style={{ marginTop: 12 }}>Algo mais que ele precisa saber (opcional)<textarea rows={2} value={d.profile.extra ?? ""} onChange={(e) => setP({ extra: e.target.value })} style={{ fontFamily: "var(--sans)" }} /></label>
            </>)}
            <details className="gen" open={manual}><summary>{manual ? "Instruções (edição manual)" : "Ver as instruções que ele vai receber"}</summary>
              <textarea rows={12} value={d.system} readOnly={!manual} onChange={(e) => set("system", e.target.value)} aria-label="instruções do agente" />
              {!manual && <button className="btn ghost sm" style={{ marginTop: 8 }} onClick={() => setP({ manual: true })}>Editar à mão</button>}
            </details>
          </section>

          <details className="card"><summary style={{ cursor: "pointer", fontWeight: 700 }}>Modelo e custo</summary>
            <div className="row" style={{ marginTop: 12 }}>
              <label className="field">Modelo<select value={d.model} onChange={(e) => set("model", e.target.value)}>{models.map((m) => <option key={m}>{m}</option>)}</select></label>
              <label className="field">Criatividade ({d.temperature})<input type="range" min="0" max="1" step="0.05" value={d.temperature} onChange={(e) => set("temperature", Number(e.target.value))} /></label>
              <label className="field">Máx. tokens<input type="number" value={d.max_tokens} onChange={(e) => set("max_tokens", Number(e.target.value))} /></label>
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <label className="field">Ração por rodada (US$)<input type="number" step="0.01" value={d.budget_usd} onChange={(e) => set("budget_usd", Number(e.target.value))} /></label>
              <label className="field">Ração por dia (US$, o gateway corta)<input type="number" step="0.01" value={d.daily_budget_usd} onChange={(e) => set("daily_budget_usd", Number(e.target.value))} /></label>
            </div>
          </details>

          <div className="row"><button className="btn fit" onClick={save} disabled={isNew && !d.name}>{isNew ? "Adotar" : "Salvar"}</button>{!isNew && <button className="btn ghost fit" onClick={del}>Apagar gatinho</button>}</div>
          {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
        </div>
      </div>
    </div>
  );
}
