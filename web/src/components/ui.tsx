"use client";
import { Cat, type CatSpec, type Mood } from "./Cat";
import type { Agent, Status } from "@/lib/types";
import { GUARDIAN_CAT, SANDBOX_CAT, TESTER_CAT } from "./Cat";

export function PageHead({ title, lead, cat }: { title: string; lead?: string; cat?: React.ReactNode }) {
  return (
    <header className="page-head">
      {cat}
      <h1>{title}</h1>
      {lead && <p className="lead">{lead}</p>}
    </header>
  );
}

export function agentCat(agents: Record<string, Agent> | undefined, name: string): CatSpec {
  if (name === "tester") return TESTER_CAT;
  if (name === "sandbox") return SANDBOX_CAT;
  if (name === "guardiao") return GUARDIAN_CAT;
  return agents?.[name]?.cat ?? { shape: "sitting", pattern: "none", accessory: "none" };
}

export function AgentCat({ agents, name, mood = "idle", size = 64, alive = false }: { agents?: Record<string, Agent>; name: string; mood?: Mood; size?: number; alive?: boolean }) {
  return <Cat {...agentCat(agents, name)} mood={mood} size={size} label={name} className={alive ? "alive" : ""} />;
}

const STATUS: Record<Status, { label: string; cls: string; dot: "line" | "fill" | "spin" | "none" }> = {
  queued: { label: "na fila", cls: "line", dot: "line" },
  running: { label: "trabalhando", cls: "", dot: "spin" },
  awaiting_gate: { label: "esperando você", cls: "solid", dot: "fill" },
  awaiting_approval: { label: "esperando você", cls: "solid", dot: "fill" },
  delivered: { label: "entregue", cls: "", dot: "fill" },
  failed: { label: "não deu certo", cls: "", dot: "line" },
  rejected: { label: "descartado", cls: "strike", dot: "none" },
  pr_open: { label: "virou PR", cls: "", dot: "fill" },
};
export function StatusTag({ status }: { status: Status }) {
  const s = STATUS[status] ?? { label: status, cls: "", dot: "none" };
  return <span className={`tag ${s.cls}`}>{s.dot !== "none" && <span className={`dot ${s.dot === "fill" ? "fill" : s.dot === "spin" ? "spin" : ""}`} />}{s.label}</span>;
}

export function Bars({ rows, agents, max }: { rows: { name: string; usd: number }[]; agents?: Record<string, Agent>; max?: number }) {
  const list = rows.some((r) => r.usd > 0) ? rows.filter((r) => r.usd > 0) : rows;
  const top = max ?? Math.max(1e-9, ...list.map((r) => r.usd));
  if (!list.length) return <p className="muted">sem dados</p>;
  return (
    <div className="bars">
      {list.map((r) => (
        <div className="bar" key={r.name}>
          <span className="name">{agents && agents[r.name] && <AgentCat agents={agents} name={r.name} size={26} />}{r.name}</span>
          <span className="track"><span className="fill" style={{ display: "block", width: `${Math.max(3, (r.usd / top) * 100)}%` }} /></span>
          <span className="val">{`US$ ${r.usd.toFixed(5)}`}</span>
        </div>
      ))}
    </div>
  );
}
