"use client";
import { useEffect, useMemo, useState } from "react";
import { api, useApi, usd } from "@/lib/api";
import type { Agent, ChatMsg, FlowInfo, Job } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { AgentCat, PageHead, StatusTag } from "@/components/ui";
import { Chat } from "@/components/Chat";

function NewTask({ flows, onAdded }: { flows: FlowInfo[]; onAdded: () => void }) {
  const [task, setTask] = useState(""), [workdir, setWorkdir] = useState("examples/textutils"), [flow, setFlow] = useState("dev");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const add = async () => {
    setBusy(true);
    try { const r = await api<{ id: number }>("/api/jobs", { task, workdir, flow }); setMsg({ ok: true, text: `Tarefa #${r.id} na fila. O worker (leona serve) pega em até 30 segundos.` }); setTask(""); onAdded(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(false);
  };
  return (
    <section className="card">
      <h2>Nova tarefa</h2>
      <label className="field">O que os gatinhos devem fazer?
        <textarea rows={3} value={task} onChange={(e) => setTask(e.target.value)} placeholder="Ex: implemente slugify(texto) em textutils.py e crie os testes" style={{ fontFamily: "var(--sans)", fontSize: ".95rem" }} />
      </label>
      <div className="row" style={{ marginTop: 12 }}>
        <label className="field">Pasta do projeto<input value={workdir} onChange={(e) => setWorkdir(e.target.value)} /></label>
        <label className="field">Fluxo<select value={flow} onChange={(e) => setFlow(e.target.value)}>{flows.map((f) => <option key={f.name} disabled={!f.ok}>{f.name}</option>)}</select></label>
        <button className="btn fit" onClick={add} disabled={busy || !task.trim()}>Pôr na fila</button>
      </div>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </section>
  );
}

function JobRow({ job, agents, onChange }: { job: Job; agents: Record<string, Agent>; onChange: () => void }) {
  const [open, setOpen] = useState(false), [chat, setChat] = useState<ChatMsg[] | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const load = async () => { if (chat === null && job.run_id) setChat(await api<ChatMsg[]>(`/api/jobs/${job.id}/chat`).catch(() => [])); };
  const toggle = async () => { const next = !open; setOpen(next); if (next) await load(); };
  useEffect(() => { // link direto: /#open=1
    if (new URLSearchParams(location.hash.slice(1)).get("open") === String(job.id)) { setOpen(true); load(); }
  }, [job.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (what: "approve" | "reject") => {
    if (what === "approve" && !confirm("Enviar a branch ao GitHub e abrir o PR?")) return;
    setBusy(true); setErr("");
    try { await api(`/api/jobs/${job.id}/${what}`, {}); onChange(); } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  const crew = job.agents.length ? [...job.agents, "tester"] : [];
  return (
    <>
      <div className="jobrow" onClick={toggle} role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && toggle()} aria-expanded={open}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}><StatusTag status={job.status} /><span className="mono faint">#{job.id} · {job.flow}</span></div>
        <div>
          <div className="jobtitle">{job.task.split("\n")[0]}</div>
          <div className="jobmeta"><span>{job.source}</span><span>{usd(job.cost_usd)}</span>{job.files.length > 0 && <span>{job.files.length} arquivo(s)</span>}</div>
        </div>
        <div className="crew">{job.status === "running"
          ? <AgentCat agents={agents} name="dev-coder" mood="talk" size={48} alive />
          : crew.map((n) => <AgentCat key={n} agents={agents} name={n} size={40} />)}</div>
      </div>
      {open && (
        <div className="detail" onClick={(e) => e.stopPropagation()}>
          <div className="chips">
            {job.files.map((f) => <span className="tag mono line" key={f}>{f}</span>)}
            {job.tests_ok !== null && <span className="tag">{job.tests_ok ? "✓ testes passando" : "✗ testes falhando"}</span>}
            {job.review_ok !== null && <span className="tag">{job.review_ok ? "✓ reviewer aprovou" : "✗ reviewer não aprovou"}</span>}
          </div>
          {job.error && <p className="muted" style={{ margin: 0 }}>{job.error}</p>}
          <div className="actions">
            {job.status === "awaiting_approval" && <button className="btn sm" disabled={busy} onClick={() => act("approve")}>Aprovar e abrir PR</button>}
            {(job.status === "awaiting_approval" || job.status === "failed") && <button className="btn ghost sm" disabled={busy} onClick={() => act("reject")}>Descartar</button>}
            {job.pr_url && <a href={job.pr_url} target="_blank" rel="noopener noreferrer">abrir no GitHub ↗</a>}
          </div>
          {err && <div className="msg err">{err}</div>}
          {job.run_id && (chat ? <Chat items={chat} agents={agents} /> : <p className="muted">carregando a conversa…</p>)}
        </div>
      )}
    </>
  );
}

export default function Tarefas() {
  const jobs = useApi<Job[]>("/api/jobs", 15000), ag = useApi<Agent[]>("/api/agents"), flows = useApi<FlowInfo[]>("/api/flows");
  const agents = useMemo(() => Object.fromEntries((ag.data ?? []).map((a) => [a.name, a])), [ag.data]);
  const err = jobs.error || ag.error;
  return (
    <div className="page">
      <PageHead title="Tarefas" lead="Descreva o que precisa ser feito. Os gatinhos planejam, programam, testam e revisam; você aprova antes de virar PR." cat={<Cat shape="sitting" pattern="stripes" accessory="glasses" mood="think" size={64} className="alive" />} />
      {err && <div className="callout"><span className="ic">!</span><span>Não consegui falar com o painel: {err}. Confira se o Docker está aberto e se o leona panel está rodando.</span></div>}
      <NewTask flows={flows.data ?? [{ name: "dev", steps: 4, ok: true }]} onAdded={() => setTimeout(jobs.reload, 1200)} />
      <section>
        <h2>Histórico</h2>
        {jobs.data && jobs.data.length === 0
          ? <div className="card empty"><Cat shape="round" mood="sleep" size={84} /><p style={{ margin: 0 }}>Nenhuma tarefa ainda. Os gatinhos estão tirando uma soneca.</p></div>
          : <div className="jobs">{(jobs.data ?? []).map((j) => <JobRow key={j.id} job={j} agents={agents} onChange={jobs.reload} />)}</div>}
      </section>
    </div>
  );
}
