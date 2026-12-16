"use client";
import Link from "next/link";
import { useApi } from "@/lib/api";
import type { Connection, Grant, Policy, ToolInfo } from "@/lib/types";

const POLICY_LABEL: Record<Policy, string> = { deny: "Negado", ask: "Perguntar", allow: "Permitido" };
const GROUPS: { kind: string; title: string; hint: string }[] = [
  { kind: "workspace", title: "No projeto (worktree isolado)", hint: "Mexem só nos arquivos do job, nunca fora dele." },
  { kind: "github", title: "GitHub", hint: "Precisam de uma conexão e de uma lista de repositórios liberados." },
  { kind: "http", title: "Web", hint: "Só domínios liberados, só https, nunca a rede local." },
];

export function GrantsEditor({ grants, onChange }: { grants: Grant[]; onChange: (g: Grant[]) => void }) {
  const tools = useApi<ToolInfo[]>("/api/tools"), conns = useApi<Connection[]>("/api/connections");
  const by = Object.fromEntries(grants.map((g) => [g.tool, g]));
  const policyOf = (t: ToolInfo): Policy => by[t.name]?.policy ?? "deny";

  const set = (t: ToolInfo, patch: Partial<Grant>) => {
    const cur = by[t.name] ?? { tool: t.name, policy: "deny" as Policy };
    const next = { ...cur, ...patch };
    onChange([...grants.filter((g) => g.tool !== t.name), ...(next.policy === "deny" ? [] : [next])]);
  };
  const setPolicy = (t: ToolInfo, p: Policy) => {
    const connList = (conns.data ?? []).filter((c) => c.type === t.connection);
    set(t, { policy: p, connection: t.connection ? (by[t.name]?.connection ?? connList[0]?.name ?? null) : null });
  };
  const scopeKey = (t: ToolInfo) => (t.scope === "repos" ? "repos" : "domains");

  if (!tools.data) return <p className="muted">carregando ferramentas…</p>;
  return (
    <div className="group"><b>Ferramentas e permissões</b>
      <span className="muted" style={{ fontSize: ".84rem" }}>
        Negado é o padrão. <b>Perguntar</b> faz o gatinho apenas propor a ação: ela só acontece se você aprovar na caixa de aprovações. As credenciais ficam em{" "}
        <Link href="/ferramentas/">Ferramentas › Conexões</Link> e o gatinho nunca as vê.
      </span>
      {GROUPS.map((gr) => {
        const list = tools.data!.filter((t) => t.kind === gr.kind);
        if (!list.length) return null;
        return (
          <div key={gr.kind} className="perm-group">
            <div className="perm-title"><b>{gr.title}</b><span className="muted"> · {gr.hint}</span></div>
            {list.map((t) => {
              const p = policyOf(t), g = by[t.name];
              const options: Policy[] = t.kind === "workspace" ? ["deny", "allow"] : ["deny", "ask", "allow"];
              const myConns = (conns.data ?? []).filter((c) => c.type === t.connection);
              return (
                <div key={t.name} className={`perm ${p !== "deny" ? "on" : ""}`}>
                  <div className="perm-head">
                    <div><b>{t.label}</b> <span className={`tag ${t.risk === "external" ? "solid" : t.risk === "write" ? "" : "line"}`}>{t.risk_label}</span>
                      <div className="muted" style={{ fontSize: ".84rem" }}>{t.description}</div></div>
                    <div className="seg" role="radiogroup" aria-label={`permissão de ${t.label}`}>
                      {options.map((o) => <button key={o} type="button" role="radio" aria-checked={p === o} className={p === o ? "on" : ""} onClick={() => setPolicy(t, o)}>{POLICY_LABEL[o]}</button>)}
                    </div>
                  </div>
                  {p !== "deny" && (t.connection || t.scope) && (
                    <div className="row" style={{ marginTop: 8 }}>
                      {t.connection && (
                        <label className="field">Conexão
                          <select value={g?.connection ?? ""} onChange={(e) => set(t, { connection: e.target.value })}>
                            <option value="" disabled>{myConns.length ? "escolha…" : `nenhuma conexão ${t.connection}`}</option>
                            {myConns.map((c) => <option key={c.name} value={c.name}>{c.name} ({c.hint})</option>)}
                          </select>
                        </label>)}
                      {t.scope && (
                        <label className="field" style={{ flex: 2 }}>{t.scope === "repos" ? "Repositórios liberados (dono/nome, separados por vírgula)" : "Domínios liberados (separados por vírgula)"}
                          <input value={(g?.scope?.[scopeKey(t)] ?? []).join(", ")} placeholder={t.scope === "repos" ? "albuquerquealdry/leona-agent" : "docs.python.org"}
                            onChange={(e) => set(t, { scope: { [scopeKey(t)]: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) } })} />
                        </label>)}
                    </div>)}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
