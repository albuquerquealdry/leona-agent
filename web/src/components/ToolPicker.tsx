"use client";
import Link from "next/link";
import { useApi } from "@/lib/api";
import type { Connection, Grant, ToolInfo } from "@/lib/types";

const GLYPH: Record<string, string> = {
  list_files: "M3 6h7l2 2h9v11H3zM3 10h18", read_file: "M6 3h9l4 4v14H6zM9 12h7M9 16h7M14 3v5h5", write_file: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  run_tests: "M7 4l12 8-12 8z", github_issue_list: "M4 6h16M4 12h16M4 18h10", github_issue_read: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8v5M12 16v.5",
  github_issue_create: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8v8M8 12h8", github_issue_comment: "M4 5h16v11H9l-5 4zM8 10h8",
  http_get: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",
};
const KIND_TITLE: Record<string, string> = { workspace: "No projeto", github: "GitHub", http: "Web" };

export function ToolPicker({ grants, onChange }: { grants: Grant[]; onChange: (g: Grant[]) => void }) {
  const tools = useApi<ToolInfo[]>("/api/tools"), conns = useApi<Connection[]>("/api/connections");
  const by = Object.fromEntries(grants.filter((g) => g.policy !== "deny").map((g) => [g.tool, g]));
  const put = (t: ToolInfo, g: Grant | null) => onChange([...grants.filter((x) => x.tool !== t.name), ...(g ? [g] : [])]);
  const toggle = (t: ToolInfo) => {
    if (by[t.name]) return put(t, null);
    const conn = (conns.data ?? []).find((c) => c.type === t.connection)?.name ?? null;
    put(t, { tool: t.name, policy: t.kind === "workspace" ? "allow" : t.default_policy, connection: t.connection ? conn : null, scope: t.scope ? { [t.scope]: [] } : undefined });
  };
  if (!tools.data) return <p className="muted">carregando…</p>;
  const kinds = Array.from(new Set(tools.data.map((t) => t.kind)));
  return (
    <div className="tpick">
      {kinds.map((k) => (
        <div key={k}>
          <div className="tpick-kind">{KIND_TITLE[k] ?? k}</div>
          <div className="tgrid">
            {tools.data!.filter((t) => t.kind === k).map((t) => {
              const g = by[t.name], on = !!g, scopeKey = t.scope === "repos" ? "repos" : "domains";
              const myConns = (conns.data ?? []).filter((c) => c.type === t.connection);
              return (
                <div key={t.name} className={`tcard ${on ? "on" : ""}`}>
                  <button type="button" className="tcard-main" onClick={() => toggle(t)} aria-pressed={on}>
                    <svg viewBox="0 0 24 24" className="tglyph" aria-hidden="true"><path d={GLYPH[t.name] ?? "M4 4h16v16H4z"} /></svg>
                    <span className="tcard-text"><b>{t.label.replace(/^GitHub: /, "")}</b><span className="muted">{t.description}</span></span>
                    <span className={`switch ${on ? "on" : ""}`} aria-hidden="true"><span /></span>
                  </button>
                  <div className="tcard-foot">
                    <span className={`risk ${t.risk}`}>{t.risk_label}</span>
                    {on && t.kind !== "workspace" && (
                      <span className="mini-seg">
                        <button type="button" className={g.policy === "ask" ? "on" : ""} onClick={() => put(t, { ...g, policy: "ask" })}>pede aprovação</button>
                        <button type="button" className={g.policy === "allow" ? "on" : ""} onClick={() => put(t, { ...g, policy: "allow" })}>automático</button>
                      </span>)}
                  </div>
                  {on && (t.connection || t.scope) && (
                    <div className="tcard-cfg">
                      {t.connection && (myConns.length
                        ? <select value={g.connection ?? ""} onChange={(e) => put(t, { ...g, connection: e.target.value })} aria-label="conexão">{myConns.map((c) => <option key={c.name} value={c.name}>{c.name} {c.hint}</option>)}</select>
                        : <span className="warn-line">Sem conexão {t.connection}. <Link href="/ferramentas/">Cadastrar</Link></span>)}
                      {t.scope && <input value={(g.scope?.[scopeKey] ?? []).join(", ")} aria-label="escopo" placeholder={t.scope === "repos" ? "repositórios: dono/nome, …" : "domínios: docs.python.org, …"}
                        onChange={(e) => put(t, { ...g, scope: { [scopeKey]: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) } })} />}
                    </div>)}
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
