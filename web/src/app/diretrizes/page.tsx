"use client";
import { useEffect, useState } from "react";
import { api, useApi } from "@/lib/api";
import { Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";

type G = { text: string; rules: Record<string, boolean | number>; labels: Record<string, string> };
const HELP: Record<string, string> = {
  testes_passando: "A suíte de testes precisa ter passado nesta rodada.",
  readme: "O projeto precisa ter um README.md explicando o que é, como rodar e como testar.",
  sem_segredos: "Procura chaves, tokens e senhas nas linhas novas. Se achar, o trabalho volta.",
  teste_para_codigo_novo: "Se mudou código fora de tests/, precisa ter mudado algum teste também.",
  changelog: "Se mudou código, o CHANGELOG.md precisa ser atualizado.",
  max_linhas_alteradas: "Mudanças maiores que isso precisam ser quebradas em tarefas menores.",
};

export default function Diretrizes() {
  const g = useApi<G>("/api/guidelines");
  const [text, setText] = useState(""), [rules, setRules] = useState<Record<string, boolean | number>>({}), [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  useEffect(() => { if (g.data) { setText(g.data.text); setRules(g.data.rules); } }, [g.data]);
  const save = async () => { try { await api("/api/guidelines", { text, rules }); setMsg({ ok: true, t: "Salvo. Os próximos jobs já seguem estas diretrizes." }); } catch (e) { setMsg({ ok: false, t: (e as Error).message }); } };
  return (
    <div className="page">
      <PageHead title="Diretrizes" lead="As regras da casa. O texto vai para todo gatinho em toda tarefa. A definição de pronto é trava: o Guardião confere sozinho e devolve o trabalho se faltar algo. Cada projeto pode completar com o próprio AGENTS.md (em Projetos)." cat={<Cat shape="box" pattern="patch" accessory="star" mood="idle" size={64} className="alive" />} />
      <section className="card">
        <h2>Definição de pronto</h2>
        <p className="muted" style={{ marginTop: -6 }}>Confirmado pela plataforma, não pela opinião de um modelo. Entra nos fluxos pelo passo <b>Guardião</b>.</p>
        <div className="tgrid">{Object.entries(g.data?.labels ?? {}).map(([k, label]) => {
          const isNum = k === "max_linhas_alteradas", on = isNum ? !!rules[k] : !!rules[k];
          return (
            <div key={k} className={`tcard ${on ? "on" : ""}`}>
              {isNum ? (
                <div className="tcard-main" style={{ cursor: "default" }}><svg viewBox="0 0 24 24" className="tglyph" aria-hidden="true"><path d="M5 12l4 4 10-10" /></svg><span className="tcard-text"><b>{label}</b><span className="muted">{HELP[k]}</span>
                  <input type="number" min={50} step={50} value={Number(rules[k] ?? 1200)} onChange={(e) => setRules({ ...rules, [k]: Number(e.target.value) })} style={{ marginTop: 6, maxWidth: 140 }} aria-label={label} /></span><span /></div>
              ) : (
                <button type="button" className="tcard-main" onClick={() => setRules({ ...rules, [k]: !on })} aria-pressed={on}>
                  <svg viewBox="0 0 24 24" className="tglyph" aria-hidden="true"><path d="M5 12l4 4 10-10" /></svg><span className="tcard-text"><b>{label}</b><span className="muted">{HELP[k]}</span></span><span className={`switch ${on ? "on" : ""}`} aria-hidden="true"><span /></span>
                </button>)}
            </div>);
        })}</div>
      </section>
      <section className="card">
        <h2>Diretrizes da casa</h2>
        <p className="muted" style={{ marginTop: -6 }}>Como os gatinhos devem trabalhar em qualquer projeto: código, testes, documentação, git e comunicação. Em markdown.</p>
        <textarea rows={22} value={text} onChange={(e) => setText(e.target.value)} aria-label="diretrizes da casa" />
      </section>
      <div className="row"><button className="btn fit" onClick={save}>Salvar diretrizes</button>{msg && <div className={`msg ${msg.ok ? "" : "err"}`} style={{ marginTop: 0, flex: 1 }}>{msg.t}</div>}</div>
    </div>
  );
}
