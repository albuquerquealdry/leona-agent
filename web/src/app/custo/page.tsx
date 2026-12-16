"use client";
import { useMemo } from "react";
import { useApi, usd } from "@/lib/api";
import type { Agent, Cost } from "@/lib/types";
import { Bowl, Cat } from "@/components/Cat";
import { Bars, PageHead } from "@/components/ui";

export default function Custo() {
  const cost = useApi<Cost>("/api/cost", 15000), ag = useApi<Agent[]>("/api/agents");
  const agents = useMemo(() => Object.fromEntries((ag.data ?? []).map((a) => [a.name, a])), [ag.data]);
  const c = cost.data;
  return (
    <div className="page">
      <PageHead title="Custo" lead="Tudo que passou pelo gateway, por gatinho, modelo, provider e dia. A tigela é a ração (budget) que ainda resta no dia." cat={<Cat shape="pointy" pattern="patch" accessory="monocle" mood="idle" size={64} />} />
      {cost.error && <div className="callout"><span className="ic">!</span><span>{cost.error}</span></div>}
      {c && <>
        <div className="stats">
          <div><div className="muted">Gasto total</div><div className="n">{usd(c.total)}</div></div>
          <div><div className="muted">Chamadas ao gateway</div><div className="n">{c.calls}</div></div>
          <div><div className="muted">Custo médio por chamada</div><div className="n">{usd(c.calls ? c.total / c.calls : 0)}</div></div>
        </div>
        <section className="card">
          <h2>Ração do dia</h2>
          <p className="muted" style={{ marginTop: -6 }}>Cada tigela é o budget diário do gatinho. Quando esvazia, o gateway para de atender.</p>
          <div className="bowls">
            {c.budgets.map((b) => (
              <div className="bowlcard" key={b.agent}>
                <Bowl remaining={b.max ? 1 - b.spend / b.max : 1} />
                <b>{b.agent}</b><span className="mono muted">{usd(b.spend)} / {b.max}</span>
              </div>
            ))}
            {!c.budgets.length && <p className="muted">Rode leona keys sync para criar as chaves dos agentes.</p>}
          </div>
        </section>
        <div className="grid2">
          <section className="card"><h2>Por gatinho</h2><Bars rows={c.by_agent} agents={agents} /></section>
          <section className="card"><h2>Por modelo</h2><Bars rows={c.by_model} /></section>
          <section className="card"><h2>Por provider</h2><Bars rows={c.by_provider} /></section>
          <section className="card"><h2>Por dia</h2><Bars rows={c.by_day} /></section>
        </div>
        <section className="card"><h2>Rodadas mais caras</h2><Bars rows={c.by_run} /></section>
      </>}
    </div>
  );
}
