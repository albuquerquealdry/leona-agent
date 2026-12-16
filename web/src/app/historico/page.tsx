"use client";
import { useEffect, useMemo, useState } from "react";
import { api, useApi, usd } from "@/lib/api";
import type { Agent, ChatMsg, FlowInfo, Job, Project } from "@/lib/types";
import { Cat } from "@/components/Cat";
import { AgentCat, PageHead, StatusTag } from "@/components/ui";
import { Chat } from "@/components/Chat";
import { Approvals } from "@/components/Approvals";
import { Board } from "@/components/Board";

function NewTask({ flows, projects, onAdded }: { flows: FlowInfo[]; projects: Project[]; onAdded: () => void }) {
  const [task, setTask] = useState(""), [workdir, setWorkdir] = useState("examples/textutils"), [flow, setFlow] = useState("dev");
  const [project, setProject] = useState(() => (typeof location === "undefined" ? "" : new URLSearchParams(location.hash.slice(1)).get("project") ?? ""));
  const proj = projects.find((p) => p.name === project);
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const add = async () => {
    setBusy(true);
    try { const r = await api<{ id: number }>("/api/jobs", project ? { task, project } : { task, workdir, flow }); setMsg({ ok: true, text: `Tarefa #${r.id} na fila. O worker (leona serve) pega em até 30 segundos.` }); setTask(""); onAdded(); }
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
        <label className="field">Projeto<select value={project} onChange={(e) => setProject(e.target.value)}><option value="">sem projeto (tarefa avulsa)</option>{projects.map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}</select></label>
        {!project && <label className="field">Pasta<input value={workdir} onChange={(e) => setWorkdir(e.target.value)} /></label>}
        {!project && <label className="field">Fluxo<select value={flow} onChange={(e) => setFlow(e.target.value)}>{flows.map((f) => <option key={f.name} disabled={!f.ok}>{f.name}</option>)}</select></label>}
        <button className="btn fit" onClick={add} disabled={busy || !task.trim()}>Pôr na fila</button>
      </div>
      {proj && <p className="muted" style={{ margin: "10px 0 0", fontSize: ".86rem" }}>Os {proj.requirements.length} requisito(s) do projeto entram na tarefa. Nível {proj.level} ({proj.level_label}): você aprova {Object.entries(proj.gates).filter(([, v]) => v).map(([g]) => ({ plan: "o plano", sandbox: "o sandbox", deliver: "a entrega" } as Record<string, string>)[g]).join(" e ") || "nada"}.</p>}
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </section>
  );
}

const REPLY_MODE = (job: Job) => {
  if (job.status === "awaiting_gate" && job.gate === "plan") return { label: "Responder ao plano", btn: "Pedir ajuste ao plano", hint: "O planner refaz o plano com o seu ajuste e você aprova de novo.", ph: "Ex: adicione um filtro por preço e deixe o carrinho persistir" };
  if (job.status === "awaiting_gate") return { label: "Pedir ajuste antes de subir o sandbox", btn: "Pedir ajuste", hint: "O Coder retoma no mesmo código com o seu pedido.", ph: "O que mudar no código?" };
  if (job.status === "awaiting_approval") return { label: "Pedir ajuste antes de entregar", btn: "Pedir ajuste", hint: "O Coder retoma no mesmo código, passa de novo por testes, sandbox e revisão, e volta para você aprovar.", ph: "Ex: troque o vermelho por laranja e aumente os preços" };
  if (["delivered", "pr_open", "failed"].includes(job.status)) return { label: job.status === "failed" ? "Ou mande um pedido novo" : "O que mais você quer neste projeto?", btn: "Enviar novo pedido", hint: "Vira uma nova tarefa que continua a partir do que já existe.", ph: "Ex: adicione um chatbot de atendimento" };
  return null;
};

function ReplyBox({ job, agents, onDone }: { job: Job; agents: Record<string, Agent>; onDone: () => void }) {
  const mode = REPLY_MODE(job), [text, setText] = useState(""), [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!mode) return null;
  const send = async () => {
    setBusy(true); setMsg(null);
    try { const r = await api<{ msg: string }>(`/api/jobs/${job.id}/reply`, { text }); setMsg({ ok: true, text: r.msg }); setText(""); setTimeout(onDone, 800); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(false);
  };
  const add = (o: string) => setText((t) => (t.trim() ? `${t.trim()}\n${o}` : o));
  return (
    <div className="card" style={{ background: "var(--paper)", display: "flex", flexDirection: "column", gap: 10 }}>
      {job.suggestions && (
        <div className="talk">
          <AgentCat agents={agents} name="concierge" mood="happy" size={54} />
          <div className="col"><span className="who">concierge</span><div className="bubble"><pre>{job.suggestions.message}</pre></div></div>
        </div>
      )}
      {job.suggestions && job.suggestions.options.length > 0 && (
        <div className="chips" aria-label="sugestões do concierge">{job.suggestions.options.map((o) => <button key={o} className="pill" onClick={() => add(o)}>{o}</button>)}</div>
      )}
      <label className="field">{mode.label}<textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={mode.ph} style={{ fontFamily: "var(--sans)", fontSize: ".92rem" }} /></label>
      <div className="actions"><button className="btn sm" disabled={busy || !text.trim()} onClick={send}>{mode.btn}</button><span className="muted" style={{ fontSize: ".82rem" }}>{mode.hint}</span></div>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</div>}
    </div>
  );
}

function JobRow({ job, agents, onChange }: { job: Job; agents: Record<string, Agent>; onChange: () => void }) {
  const [open, setOpen] = useState(false), [chat, setChat] = useState<ChatMsg[] | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const load = async (force = false) => { if ((force || chat === null) && job.run_id) setChat(await api<ChatMsg[]>(`/api/jobs/${job.id}/chat`).catch(() => [])); };
  useEffect(() => {   // enquanto o job trabalha e a conversa está aberta, ela se atualiza a cada passo
    if (!open || job.status !== "running") return;
    const t = setInterval(() => load(true), 6000);
    return () => clearInterval(t);
  }, [open, job.status, job.run_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = async () => { const next = !open; setOpen(next); if (next) await load(); };
  useEffect(() => { // link direto: /#open=1
    if (new URLSearchParams(location.hash.slice(1)).get("open") === String(job.id)) { setOpen(true); load(); }
  }, [job.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const retry = async () => { setBusy(true); setErr(""); try { await api(`/api/jobs/${job.id}/retry`, {}); onChange(); } catch (e) { setErr((e as Error).message); setBusy(false); } };
  const act = async (what: "approve" | "reject") => {
    if (what === "approve" && job.status === "awaiting_approval" && !confirm(job.project ? `Mesclar o trabalho na main de ${job.project}?` : "Enviar a branch ao GitHub e abrir o PR?")) return;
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
          <div className="jobmeta">{job.status === "running" && <span className="tag"><span className="dot spin" />{job.progress || "trabalhando"}</span>}{job.project && <span className="tag mono">{job.project}</span>}<span>{job.source}</span><span>{usd(job.cost_usd)}</span>{job.files.length > 0 && <span>{job.files.length} arquivo(s)</span>}</div>
        </div>
        <div className="crew">{job.status === "running"
          ? <AgentCat agents={agents} name="dev-coder" mood="talk" size={48} alive />
          : crew.map((n) => <AgentCat key={n} agents={agents} name={n} size={40} />)}</div>
      </div>
      {open && (
        <div className="detail" onClick={(e) => e.stopPropagation()}>
          <div className="chips">
            {job.files.map((f) => <span className="tag mono line" key={f}>{f}</span>)}
            {job.tests_ok !== null && job.tests_ok !== undefined && <span className="tag">{job.tests_ok ? "✓ testes passando" : "✗ testes falhando"}</span>}
            {job.review_ok !== null && job.review_ok !== undefined && <span className="tag">{job.review_ok ? "✓ reviewer aprovou" : "✗ reviewer não aprovou"}</span>}
          </div>
          {job.dod && job.dod.length > 0 && (
            <div className="dod"><b>Definição de pronto (Guardião)</b>
              <div className="chips">{job.dod.map((c) => <span key={c.id} className={`tag ${c.ok ? "" : "solid"}`} title={c.detail}>{c.ok ? "✓" : "✗"} {c.label}</span>)}</div>
              {job.dod.filter((c) => !c.ok).map((c) => <span key={c.id} className="muted" style={{ fontSize: ".82rem" }}>{c.label}: {c.detail}</span>)}</div>)}
          {job.error && <p className="muted" style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{job.error}</p>}
          {job.status === "awaiting_gate" && job.gate === "plan" && job.plan && <div className="card" style={{ background: "var(--paper)" }}><b>Plano proposto, para você aprovar</b><pre style={{ whiteSpace: "pre-wrap", font: "inherit", margin: "8px 0 0" }}>{job.plan}</pre></div>}
          <div className="actions">
            {job.status === "awaiting_gate" && <button className="btn sm" disabled={busy} onClick={() => act("approve")}>{job.gate === "plan" ? "Aprovar o plano e continuar" : "Aprovar e subir o sandbox"}</button>}
            {job.status === "awaiting_approval" && <button className="btn sm" disabled={busy} onClick={() => act("approve")}>{job.project ? "Aprovar a entrega" : "Aprovar e abrir PR"}</button>}
            {job.status === "failed" && <button className="btn sm" disabled={busy} onClick={retry}>Tentar de novo</button>}
            {["awaiting_gate", "awaiting_approval", "failed"].includes(job.status) && <button className="btn ghost sm" disabled={busy} onClick={() => act("reject")}>Descartar</button>}
            {job.sandbox_url && <a href={job.sandbox_url} target="_blank" rel="noopener noreferrer">abrir o app ↗ ({job.sandbox_url.replace("http://", "")})</a>}
            {job.pr_url && <a href={job.pr_url} target="_blank" rel="noopener noreferrer">abrir no GitHub ↗</a>}
          </div>
          {err && <div className="msg err">{err}</div>}
          <ReplyBox job={job} agents={agents} onDone={onChange} />
          <Board jobId={job.id} live={job.status === "running"} agents={agents} />
          {job.run_id && (chat ? <Chat items={chat} agents={agents} /> : <p className="muted">carregando a conversa…</p>)}
        </div>
      )}
    </>
  );
}

export default function Tarefas() {
  const jobs = useApi<Job[]>("/api/jobs", 15000), ag = useApi<Agent[]>("/api/agents"), flows = useApi<FlowInfo[]>("/api/flows"), proj = useApi<Project[]>("/api/projects");
  const agents = useMemo(() => Object.fromEntries((ag.data ?? []).map((a) => [a.name, a])), [ag.data]);
  const err = jobs.error || ag.error;
  return (
    <div className="page">
      <PageHead title="Tarefas" lead="Descreva o que precisa ser feito. Os gatinhos planejam, programam, testam e revisam; você aprova antes de virar PR." cat={<Cat shape="sitting" pattern="stripes" accessory="glasses" mood="think" size={64} className="alive" />} />
      {err && <div className="callout"><span className="ic">!</span><span>Não consegui falar com o painel: {err}. Confira se o Docker está aberto e se o leona panel está rodando.</span></div>}
      <Approvals agents={agents} />
      <NewTask key={proj.data?.length ?? 0} flows={flows.data ?? [{ name: "dev", steps: 4, ok: true }]} projects={proj.data ?? []} onAdded={() => setTimeout(jobs.reload, 1200)} />
      <section>
        <h2>Histórico</h2>
        {jobs.data && jobs.data.length === 0
          ? <div className="card empty"><Cat shape="round" mood="sleep" size={84} /><p style={{ margin: 0 }}>Nenhuma tarefa ainda. Os gatinhos estão tirando uma soneca.</p></div>
          : <div className="jobs">{(jobs.data ?? []).map((j) => <JobRow key={j.id} job={j} agents={agents} onChange={jobs.reload} />)}</div>}
      </section>
    </div>
  );
}
