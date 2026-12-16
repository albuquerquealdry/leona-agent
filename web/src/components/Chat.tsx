"use client";
import type { Agent, ChatMsg } from "@/lib/types";
import { usd } from "@/lib/api";
import { AgentCat } from "./ui";
import type { Mood } from "./Cat";

function moodFor(m: ChatMsg): Mood {
  if (m.agent === "tester") return m.text.startsWith("PASSARAM") ? "happy" : "sad";
  if (m.agent === "guardiao") return m.text.startsWith("PRONTO") ? "happy" : "angry";
  if (m.agent === "sandbox") return m.text.startsWith("NO AR") ? "happy" : "sad";
  const first = (m.text || "").trim().split("\n")[0].toUpperCase();
  if (first.includes("VEREDITO: APROVADO")) return "happy";
  if (first.includes("VEREDITO: REPROVADO")) return "angry";
  return "talk";
}

export function Chat({ items, agents }: { items: ChatMsg[]; agents: Record<string, Agent> }) {
  if (!items.length) return <p className="muted">Ainda não há conversa gravada para este job.</p>;
  const order: string[] = [];
  return (
    <div className="chat">
      {items.map((m, i) => {
        if (!order.includes(m.agent)) order.push(m.agent);
        const mood = moodFor(m), right = order.indexOf(m.agent) % 2 === 1, t = m.text || "", short = t.length > 460 ? t.slice(0, 460) + "…" : t;
        return (
          <div className={`talk ${right ? "right" : ""}`} key={i}>
            <AgentCat agents={agents} name={m.agent} mood={mood} size={56} />
            <div className="col">
              <span className="who">{m.agent}{m.step ? ` · passo ${m.step}` : ""}</span>
              <div className={`bubble ${mood === "happy" || mood === "angry" ? "verdict" : ""}`}>
                <pre>{short}</pre>
                {t.length > 460 && <details><summary>ver tudo</summary><pre>{t}</pre></details>}
                {m.cost_usd > 0 && <span className="cost">{usd(m.cost_usd)} · {m.tokens_in}→{m.tokens_out} tokens</span>}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
