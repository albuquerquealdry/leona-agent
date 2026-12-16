"use client";
import { useMemo, useState } from "react";
import { api, useApi } from "@/lib/api";
import type { Agent, AuditRow, Connection, ToolInfo } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";

function Connections() {
  const list = useApi<Connection[]>("/api/connections"), types = useApi<Record<string, string>>("/api/connection-types");
  const [f, setF] = useState({ name: "", type: "github", secret: "", note: "" }), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async () => {
    try { await api("/api/connections", f); setF({ ...f, secret: "", name: "" }); setMsg({ ok: true, text: "Conexão salva no cofre (fora do repositório)." }); list.reload(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const test = async (n: string) => { try { const r = await api<{ ok: boolean; detail: string }>(`/api/connections/${n}/test`, {}); setMsg({ ok: r.ok, text: `${n}: ${r.detail}` }); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const del = async (n: string) => { if (!confirm(`Apagar a conexão ${n}?`)) return; try { await api(`/api/connections/${n}/delete`, {}); list.reload(); setMsg(null); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  return (
    <section className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <h2 style={{ margin: 0 }}>Conexões</h2>
      <p className="muted" style={{ margin: 0 }}>O cofre das credenciais. Ficam em <span className="mono">~/.config/leona-agent</span>, fora do git, com permissão só sua. O painel só mostra os 4 últimos caracteres e os gatinhos nunca veem o segredo: a plataforma o injeta na hora da chamada.</p>
      {(list.data ?? []).length > 0 && (
        <div className="jobs">{(list.data ?? []).map((c) => (
          <div className="jobrow" key={c.name} style={{ gridTemplateColumns: "160px 1fr auto", cursor: "default" }}>
            <b>{c.name}</b><span className="muted">{types.data?.[c.type]?.split(" (")[0] ?? c.type} · <span className="mono">{c.hint}</span>{c.note && ` · ${c.note}`}</span>
            <div className="actions"><button className="btn ghost sm" onClick={() => test(c.name)}>Testar</button><button className="btn ghost sm" onClick={() => del(c.name)}>Apagar</button></div>
          </div>))}</div>)}
      <div className="row">
        <label className="field">Nome<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value.toLowerCase().trim() })} placeholder="github-pessoal" /></label>
        <label className="field">Tipo<select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>{Object.entries(types.data ?? {}).map(([k, v]) => <option key={k} value={k}>{k}: {v.split(" (")[0]}</option>)}</select></label>
        <label className="field" style={{ flex: 2 }}>Token<input type="password" autoComplete="off" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} placeholder="cole o token aqui" /></label>
        <label className="field">Nota<input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="para que serve" /></label>
        <button className="btn fit" disabled={!f.name || !f.secret} onClick={save}>Salvar conexão</button>
      </div>
      <p className="muted" style={{ margin: 0, fontSize: ".84rem" }}>Para o GitHub, crie um <b>token fine-grained</b> (Settings › Developer settings), liberando <b>só os repositórios</b> necessários e a permissão mínima (ex: <i>Issues: Read and write</i>). Quanto menor o escopo, menor o estrago se algo der errado.</p>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </section>
  );
}

function Catalog({ agents }: { agents: Agent[] }) {
  const tools = useApi<ToolInfo[]>("/api/tools");
  const who = useMemo(() => { const m: Record<string, { agent: string; policy: string }[]> = {}; for (const a of agents) for (const g of a.grants) (m[g.tool] ??= []).push({ agent: a.name, policy: g.policy }); return m; }, [agents]);
  return (
    <section className="card"><h2>Catálogo</h2>
      <p className="muted" style={{ marginTop: -6 }}>Tudo que um gatinho pode receber. O nível de risco define o padrão: leitura é liberada com facilidade, escrita externa pergunta antes.</p>
      <div className="tools">{(tools.data ?? []).map((t) => (
        <div key={t.name} className="toolcard">
          <div><b>{t.label}</b> <span className={`tag ${t.risk === "external" ? "solid" : t.risk === "write" ? "" : "line"}`}>{t.risk_label}</span></div>
          <div className="muted" style={{ fontSize: ".86rem" }}>{t.description}</div>
          <div className="mono faint">{t.name}({Object.keys(t.params).join(", ")})</div>
          <div className="chips">{(who[t.name] ?? []).map((w) => <span key={w.agent} className={`tag ${w.policy === "ask" ? "solid" : "line"}`}>{w.agent}: {w.policy === "ask" ? "pergunta" : w.policy === "allow" ? "permitido" : "negado"}</span>)}
            {!(who[t.name] ?? []).length && <span className="muted" style={{ fontSize: ".8rem" }}>nenhum gatinho usa</span>}</div>
        </div>))}</div>
    </section>
  );
}

function Audit() {
  const [ext, setExt] = useState(true);
  const rows = useApi<AuditRow[]>(`/api/audit?limit=100&external=${ext ? 1 : 0}`, 15000);
  return (
    <section className="card"><div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
      <h2 style={{ margin: 0 }}>Auditoria</h2>
      <label className="check"><input type="checkbox" checked={ext} onChange={(e) => setExt(e.target.checked)} />só ações externas (esconde ler e escrever arquivos)</label></div>
      <div style={{ overflowX: "auto", marginTop: 10 }}>
        <table className="audit"><thead><tr><th>quando</th><th>gatinho</th><th>ferramenta</th><th>decisão</th><th>resultado</th></tr></thead>
          <tbody>{(rows.data ?? []).map((r) => (
            <tr key={r.id}><td className="mono">{r.ts.slice(5, 16).replace("T", " ")}</td><td>{r.agent}</td><td className="mono">{r.tool}</td>
              <td><span className={`tag ${r.decision === "deny" || r.decision === "rejected" ? "line" : r.decision === "ask" ? "solid" : ""}`}>{{ allow: "permitido", ask: "perguntou", deny: "negado", approved: "aprovado", rejected: "recusado" }[r.decision] ?? r.decision}</span></td>
              <td className="muted" style={{ maxWidth: 420, overflowWrap: "anywhere" }}>{r.summary}</td></tr>))}</tbody></table>
        {rows.data?.length === 0 && <p className="muted">Nenhuma chamada registrada ainda.</p>}
      </div>
    </section>
  );
}

export default function Ferramentas() {
  const ag = useApi<Agent[]>("/api/agents");
  const [tab, setTab] = useState<"conexoes" | "catalogo" | "auditoria">("catalogo");
  return (
    <div className="page">
      <PageHead title="Ferramentas" lead="O que os gatinhos podem fazer além de conversar. Cada ferramenta tem um risco, uma credencial guardada no cofre e uma permissão por gatinho: negar, perguntar ou permitir." cat={<Cat shape="pointy" pattern="stripes" accessory="magnifier" mood="think" size={64} className="alive" />} />
      <div className="tabs" role="tablist">
        {([["catalogo", "Catálogo"], ["conexoes", "Conexões"], ["auditoria", "Auditoria"]] as const).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>))}
      </div>
      {tab === "conexoes" && <Connections />}
      {tab === "catalogo" && <Catalog agents={ag.data ?? []} />}
      {tab === "auditoria" && <Audit />}
    </div>
  );
}
