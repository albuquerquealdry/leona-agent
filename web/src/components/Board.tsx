"use client";
import { useApi } from "@/lib/api";
import type { Agent, BoardTask } from "@/lib/types";
import { AgentCat } from "./ui";

const COLS: { key: BoardTask["status"]; label: string }[] = [
  { key: "todo", label: "A fazer" }, { key: "doing", label: "Fazendo" }, { key: "review", label: "Para o gerente revisar" }, { key: "done", label: "Feito" }, { key: "blocked", label: "Bloqueado" },
];

/** O quadro do Gerente: tarefas criadas, com quem estão e em que pé estão. Atualiza sozinho enquanto o job roda. */
export function Board({ jobId, live, agents }: { jobId: number; live: boolean; agents: Record<string, Agent> }) {
  const b = useApi<BoardTask[]>(`/api/jobs/${jobId}/board`, live ? 5000 : 0);
  const tasks = b.data ?? [];
  if (!tasks.length) return null;
  const cols = COLS.filter((c) => c.key !== "blocked" || tasks.some((t) => t.status === "blocked"));
  return (
    <div className="board-wrap"><b>Quadro do gerente</b>
      <div className="board" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(170px, 1fr))` }}>
        {cols.map((c) => (
          <div key={c.key} className="bcol"><div className="bcol-head">{c.label} <span className="faint">{tasks.filter((t) => t.status === c.key).length}</span></div>
            {tasks.filter((t) => t.status === c.key).map((t) => (
              <div key={t.num} className="bcard">
                <div className="bcard-top"><span className="mono faint">#{t.num}</span>{t.attempts > 0 && <span className="tag line">refeita {t.attempts}x</span>}</div>
                <b>{t.title}</b>
                <div className="bcard-who"><AgentCat agents={agents} name={t.assignee} size={26} mood={t.status === "doing" ? "talk" : t.status === "done" ? "happy" : "idle"} />{t.assignee}</div>
                {t.depends_on.length > 0 && <span className="faint" style={{ fontSize: ".75rem" }}>depende de {t.depends_on.map((d) => "#" + d).join(", ")}</span>}
                {t.feedback && t.status !== "done" && <span className="muted" style={{ fontSize: ".78rem" }}>refazer: {t.feedback}</span>}
                {t.result && <details><summary>resultado</summary><pre>{t.result}</pre></details>}
              </div>))}
          </div>))}
      </div>
    </div>
  );
}
