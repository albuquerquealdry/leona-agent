"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Agent, Meta } from "@/lib/types";
import { ACCESSORY_LABEL, Cat, PATTERN_LABEL, SHAPE_LABEL } from "./Cat";

function Picker<T extends string>({ title, options, value, onPick, render }: { title: string; options: T[]; value: T; onPick: (v: T) => void; render: (v: T) => React.ReactNode }) {
  return (
    <div className="group"><b>{title}</b>
      <div className="seg">{options.map((o) => <button key={o} className={o === value ? "on" : ""} onClick={() => onPick(o)} type="button" aria-pressed={o === value}>{render(o)}</button>)}</div>
    </div>
  );
}

export function CatEditor({ initial, isNew, meta, models, offline, onBack }: { initial: Agent; isNew: boolean; meta: Meta; models: string[]; offline?: boolean; onBack: () => void }) {
  const [d, setD] = useState<Agent>(initial);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const set = <K extends keyof Agent>(k: K, v: Agent[K]) => setD((p) => ({ ...p, [k]: v }));
  const setCat = (patch: Partial<Agent["cat"]>) => setD((p) => ({ ...p, cat: { ...p.cat, ...patch } }));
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
  const num = (k: "temperature" | "max_tokens" | "budget_usd" | "daily_budget_usd") => (e: React.ChangeEvent<HTMLInputElement>) => set(k, Number(e.target.value));
  return (
    <div className="page">
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <button className="btn ghost sm" onClick={onBack}>← Voltar</button>
        <h1 style={{ fontSize: "1.8rem" }}>{isNew ? "Adotar um gatinho" : d.name}</h1>
      </div>
      {offline && <div className="callout"><span className="ic">!</span><span>O gateway não respondeu, então só aparecem os modelos já em uso. Salvar também pode falhar até ele voltar.</span></div>}
      <div className="editor">
        <aside className="card preview">
          <Cat {...d.cat} mood="happy" size={170} label={d.name} className="alive" />
          <h3>{d.name || "sem nome"}</h3><span className="tag mono">{d.model}</span>
          <Picker title="Formato" options={meta.shapes} value={d.cat.shape} onPick={(shape) => setCat({ shape })} render={(s) => <><Cat shape={s} pattern={d.cat.pattern} size={54} />{SHAPE_LABEL[s]}</>} />
          <Picker title="Pelagem" options={meta.patterns} value={d.cat.pattern} onPick={(pattern) => setCat({ pattern })} render={(p) => <><Cat shape={d.cat.shape} pattern={p} size={54} />{PATTERN_LABEL[p]}</>} />
          <Picker title="Acessório" options={meta.accessories} value={d.cat.accessory} onPick={(accessory) => setCat({ accessory })} render={(a) => <><Cat shape={d.cat.shape} accessory={a} size={46} />{ACCESSORY_LABEL[a]}</>} />
        </aside>
        <section className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="row">
            {isNew && <label className="field">Nome (minúsculas, sem espaço)<input value={d.name} onChange={(e) => set("name", e.target.value.trim())} placeholder="ex: seguranca" /></label>}
            <label className="field" style={{ flex: 2 }}>O que ele faz (uma frase)<input value={d.role} onChange={(e) => set("role", e.target.value)} /></label>
          </div>
          <div className="row">
            <label className="field">Modelo<select value={d.model} onChange={(e) => set("model", e.target.value)}>{models.map((m) => <option key={m}>{m}</option>)}</select></label>
            <label className="field">Temperatura<input type="number" step="0.05" value={d.temperature} onChange={num("temperature")} /></label>
            <label className="field">Máx. tokens<input type="number" value={d.max_tokens} onChange={num("max_tokens")} /></label>
          </div>
          <div className="row">
            <label className="field">Ração por rodada (US$)<input type="number" step="0.01" value={d.budget_usd} onChange={num("budget_usd")} /></label>
            <label className="field">Ração por dia (US$, o gateway corta)<input type="number" step="0.01" value={d.daily_budget_usd} onChange={num("daily_budget_usd")} /></label>
          </div>
          <div className="group"><b>Ferramentas que ele pode usar</b>
            <div className="row" style={{ gap: "6px 18px" }}>{meta.tools.map((t) => (
              <label className="check" key={t} style={{ flex: "none", minWidth: 0 }}>
                <input type="checkbox" checked={d.tools.includes(t)} onChange={(e) => set("tools", e.target.checked ? [...d.tools, t] : d.tools.filter((x) => x !== t))} />{t}
              </label>))}</div>
            <span className="muted" style={{ fontSize: ".84rem" }}>Sem ferramentas ele só conversa. Com elas, mexe nos arquivos do worktree.</span>
          </div>
          <label className="field">Instruções (prompt de sistema)<textarea rows={14} value={d.system} onChange={(e) => set("system", e.target.value)} /></label>
          <div className="row"><button className="btn fit" onClick={save}>{isNew ? "Adotar" : "Salvar"}</button>{!isNew && <button className="btn ghost fit" onClick={del}>Apagar gatinho</button>}</div>
          {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
        </section>
      </div>
    </div>
  );
}
