"use client";
import { useState } from "react";
import { api } from "@/lib/api";

/** O AGENTS.md do projeto: o que vale só para ele (stack, convenções, o que nunca fazer). Fica commitado no repositório do projeto. */
export function ProjectGuidelines({ name }: { name: string }) {
  const [text, setText] = useState<string | null>(null), [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const load = async () => { try { setText((await api<{ text: string }>(`/api/projects/${name}/guidelines`)).text); } catch (e) { setMsg({ ok: false, t: (e as Error).message }); } };
  const save = async () => { try { await api(`/api/projects/${name}/guidelines`, { text }); setMsg({ ok: true, t: "Salvo e commitado como AGENTS.md no repositório do projeto." }); } catch (e) { setMsg({ ok: false, t: (e as Error).message }); } };
  return (
    <details className="gen" onToggle={(e) => (e.target as HTMLDetailsElement).open && text === null && load()}>
      <summary>Diretrizes deste projeto (AGENTS.md)</summary>
      {text !== null && (<>
        <textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Ex:\n- Stack: FastAPI + Jinja2, sem frameworks de front.\n- Preços sempre em R$ com vírgula.\n- Nunca mude o layout do cabeçalho sem pedir."} />
        <div className="row" style={{ marginTop: 8 }}><button className="btn sm fit" onClick={save}>Salvar diretrizes</button>
          <span className="muted" style={{ fontSize: ".82rem" }}>Completa as diretrizes da casa. Todo gatinho que trabalhar neste projeto recebe.</span></div>
      </>)}
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.t}</div>}
    </details>
  );
}
