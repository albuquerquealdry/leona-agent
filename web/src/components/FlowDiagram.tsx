import type { Agent, FlowYaml, Step } from "@/lib/types";
import { agentCat } from "./ui";
import { Cat } from "./Cat";

const LABEL: Record<string, string> = { next: "", on_pass: "passou", on_fail: "falhou", on_approve: "aprovou", on_reject: "reprovou" };
const routesOf = (st: Step): string[] =>
  st.type === "agent" ? (st.verdict ? ["on_approve", "on_reject"] : ["next"])
    : ({ plan: ["next"], code: ["next"], harness: ["next"], manager: ["next"], guardian: ["on_pass", "on_fail"], tests: ["on_pass", "on_fail"], sandbox: ["on_pass", "on_fail"], review: ["on_approve", "on_reject"] } as Record<string, string[]>)[st.type] ?? [];

/** Gatinhos ligados por setas. Setas de falha/reprovação voltam por baixo, tracejadas. */
export function FlowDiagram({ doc, agents, selected, onSelect }: { doc: FlowYaml; agents: Record<string, Agent>; selected?: string | null; onSelect?: (name: string) => void }) {
  const steps = doc.steps ?? {}, names = Object.keys(steps);
  const nodes = ["__in", ...names, "__out"], idx = Object.fromEntries(nodes.map((n, i) => [n, i]));
  const PITCH = 176, X0 = 86, CAT = 92, cx = (i: number) => X0 + i * PITCH, W = X0 * 2 + PITCH * (nodes.length - 1);
  const edges: { a: number; b: number; key: string }[] = [{ a: 0, b: idx[doc.start] ?? 1, key: "next" }];
  for (const n of names) for (const k of routesOf(steps[n])) {
    const t = (steps[n] as unknown as Record<string, string>)[k];
    edges.push({ a: idx[n], b: t === "end" ? nodes.length - 1 : (idx[t] ?? nodes.length - 1), key: k });
  }
  let up = 30, down = 40;
  for (const e of edges) { const span = Math.abs(e.b - e.a); if (e.b > e.a + 1) up = Math.max(up, 34 + 16 * span); if (e.b <= e.a) down = Math.max(down, 46 + 18 * (span + 1)); }
  const catTop = up + 10, catH = Math.round((CAT * 124) / 120), midY = catTop + catH * 0.5, botY = catTop + catH + 40, arcY = botY + 12, H = arcY + down + 24;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", minWidth: Math.round(W * 0.6), height: "auto" }} role="img" aria-label="Fluxo de gatinhos">
      <g filter="url(#pencil)">
        <rect x="0" y="0" width={W} height={H} fill="none" stroke="none" />
        {edges.map((e, i) => {
          const bad = e.key === "on_fail" || e.key === "on_reject", x1 = cx(e.a), x2 = cx(e.b);
          let d: string, lx: number, ly: number;
          if (e.b === e.a + 1) { d = `M${x1 + 54} ${midY} L${x2 - 56} ${midY}`; lx = (x1 + x2) / 2; ly = midY - 10; }
          else if (e.b > e.a) { const depth = 34 + 16 * (e.b - e.a); d = `M${x1 + 10} ${catTop + 6} Q${(x1 + x2) / 2} ${catTop + 6 - depth * 2} ${x2 - 10} ${catTop + 6}`; lx = (x1 + x2) / 2; ly = catTop + 6 - depth - 6; }
          else { const depth = 40 + 18 * (e.a - e.b + 1); d = `M${x1} ${arcY} Q${(x1 + x2) / 2} ${arcY + depth * 2} ${x2} ${arcY}`; lx = (x1 + x2) / 2; ly = arcY + depth + 18; }
          return <g key={i}><path className={`edge ${bad ? "bad" : ""}`} d={d} markerEnd="url(#arr)" />{LABEL[e.key] && <text className="lab" x={lx} y={ly} textAnchor="middle" style={{ stroke: "none" }}>{LABEL[e.key]}</text>}</g>;
        })}
      </g>
      {nodes.map((id, i) => {
        const x = cx(i);
        if (id === "__in") return <g key={id}><g filter="url(#pencil)"><rect className="note" x={x - 28} y={midY - 36} width="56" height="72" rx="4" transform={`rotate(-5 ${x} ${midY})`} /><path d={`M${x - 16} ${midY - 14} h32 M${x - 16} ${midY - 2} h32 M${x - 16} ${midY + 10} h20`} className="edge" strokeWidth="2" /></g><text x={x} y={botY - 6} textAnchor="middle" className="lab">tarefa</text></g>;
        if (id === "__out") return <g key={id}><g filter="url(#pencil)"><path className="edge" d={`M${x - 12} ${midY + 42} V${midY - 42}`} /><path className="note" d={`M${x - 12} ${midY - 40} L${x + 34} ${midY - 25} L${x - 12} ${midY - 8} Z`} /></g><text x={x} y={botY - 6} textAnchor="middle" className="lab">pronto</text></g>;
        const st = steps[id], who = st.type === "tests" ? "tester" : st.type === "sandbox" ? "sandbox" : st.type === "guardian" ? "guardiao" : st.agent ?? "";
        return (
          <g key={id} onClick={onSelect ? () => onSelect(id) : undefined} style={{ cursor: onSelect ? "pointer" : "default" }}>
            {selected === id && <rect x={x - 70} y={catTop - 12} width="140" height={catH + 62} rx="12" className="sel" />}
            <rect x={x - 70} y={catTop - 12} width="140" height={catH + 62} fill="transparent" />
            <g transform={`translate(${x - CAT / 2},${catTop})`}><Cat {...agentCat(agents, who)} size={CAT} label={who} /></g>
            <text x={x} y={botY - 16} textAnchor="middle" className="lab" fontSize="14">{id}</text>
            <text className="sub" x={x} y={botY - 2} textAnchor="middle">{st.type === "tests" ? "pytest" : st.type === "sandbox" ? "docker" : st.type === "harness" ? st.harness : st.type === "manager" ? `gerencia ${(st.team ?? []).length}` : st.type === "guardian" ? "definição de pronto" : st.agent}{st.verdict ? " · julga" : ""}</text>
          </g>
        );
      })}
    </svg>
  );
}
