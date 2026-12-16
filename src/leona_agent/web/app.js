/* Painel do caderno dos gatinhos. Tudo que vem do servidor passa por esc() antes de virar HTML. */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = n => "US$ " + Number(n || 0).toFixed(Number(n) < 0.1 ? 5 : 3);
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.erro || r.status);
  return j;
}
const PALETTE = ["var(--coral)", "var(--sky)", "var(--mint)", "var(--sunny)", "var(--lilac)", "var(--pink)"];
const TABS = ["tasks", "cost", "cats", "flows"];
let tab = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "tasks", META = null, AGENTS = {}, FLOWS = [], selFlow = "dev", editing = null, openChats = new Set(new URLSearchParams(location.search).getAll("open"));

const catOf = name => name === "tester" ? TESTER_CAT : (AGENTS[name] && AGENTS[name].cat) || { color: "grey", accessory: "none" };
const avatar = (name, mood = "idle", size = 70) => catSVG({ ...catOf(name), mood, size, label: name });
const blobColor = c => (COLORS[c] || COLORS.peach).f;
const sleepingEmpty = (txt) => `<div class="working">${catSVG({ color: "cream", accessory: "bell", mood: "sleep", size: 84 })}<p class="muted" style="font-size:1.2rem">${esc(txt)}</p></div>`;

$("#brand").innerHTML = catSVG({ color: "ginger", accessory: "bow", stripes: true, mood: "happy", size: 46 }) + `<div>Leona Agent<small>o caderno dos gatinhos</small></div>`;
const markNav = () => document.querySelectorAll("#nav button").forEach(x => x.classList.toggle("on", x.dataset.t === tab));
document.querySelectorAll("#nav button").forEach(b => b.onclick = () => { tab = b.dataset.t; editing = null; location.hash = tab; markNav(); render(); });
markNav();

async function loadBase() {
  const [as, meta, flows] = await Promise.all([api("/api/agents"), api("/api/meta"), api("/api/flows")]);
  AGENTS = Object.fromEntries(as.map(a => [a.name, a])); META = meta; FLOWS = flows;
}
async function pending() {
  try {
    const g = await api("/api/git"), b = $("#pending");
    b.hidden = !g.length;
    b.textContent = g.length ? "Os gatinhos mexeram em arquivos que ainda não foram commitados: " + g.join(", ") + ". Peça o commit ao Claude ou rode git commit e git push." : "";
  } catch (e) { /* sem git, sem aviso */ }
}
async function render() {
  const m = $("#app");
  $("#stamp").textContent = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  try {
    await loadBase(); pending();
    ({ tasks, cost, cats, flows })[tab](m).catch(e => { m.innerHTML = `<div class="msg err">${esc(e.message)}</div>`; });
  } catch (e) { m.innerHTML = `<div class="paper"><div class="working">${catSVG({ color: "grey", mood: "sad", size: 90 })}<div><h2>Não achei o gateway</h2><p>${esc(e.message)}</p><p class="muted">Confira se o Docker está aberto e rode docker compose up -d em infra/.</p></div></div></div>`; }
}

/* ---------- conversa dos gatinhos ---------- */
function moodFor(m) {
  if (m.agent === "tester") return m.text.startsWith("PASSARAM") ? "happy" : "sad";
  const first = (m.text || "").trim().split("\n")[0].toUpperCase();
  if (first.includes("VEREDITO: APROVADO")) return "happy";
  if (first.includes("VEREDITO: REPROVADO")) return "angry";
  return "talk";
}
function chatHTML(items) {
  if (!items.length) return `<p class="muted">Ainda não há conversa gravada para este job.</p>`;
  const order = [];
  return `<div class="chat">${items.map(m => {
    if (!order.includes(m.agent)) order.push(m.agent);
    const mood = moodFor(m), right = order.indexOf(m.agent) % 2 === 1, tone = mood === "happy" ? "good" : (mood === "angry" || mood === "sad") ? "bad" : "";
    const t = m.text || "", short = t.length > 460 ? t.slice(0, 460) + "…" : t;
    return `<div class="talk ${right ? "right" : ""}"><div>${avatar(m.agent, mood, 64)}</div><div><div class="who">${esc(m.agent)}${m.step ? ` · passo ${m.step}` : ""}</div>
      <div class="bubble ${tone}"><pre>${esc(short)}</pre>${t.length > 460 ? `<details><summary>ver tudo</summary><pre>${esc(t)}</pre></details>` : ""}
      ${m.cost_usd ? `<span class="cost">${usd(m.cost_usd)} · ${m.tokens_in}→${m.tokens_out} tokens</span>` : ""}</div></div></div>`;
  }).join("")}</div>`;
}

/* ---------- tarefas ---------- */
const STATUS = { queued: "na fila", running: "trabalhando", awaiting_approval: "esperando você", failed: "não deu certo", rejected: "descartado", pr_open: "virou PR" };
async function tasks(m) {
  const js = await api("/api/jobs");
  m.innerHTML = `<section class="paper tape"><div class="newtask"><div class="alive">${catSVG({ color: "peach", accessory: "bow", mood: "think", size: 110, stripes: true })}</div>
    <div><h2>O que os gatinhos vão fazer hoje?</h2>
    <label>Tarefa<textarea id="task" rows="3" placeholder="Ex: implemente slugify(texto) em textutils.py e crie os testes"></textarea></label>
    <div class="row" style="margin-top:12px"><label>Pasta do projeto<input id="wd" value="examples/textutils"></label>
    <label>Fluxo<select id="flow">${FLOWS.map(f => `<option ${f.name === "dev" ? "selected" : ""} ${f.ok ? "" : "disabled"}>${esc(f.name)}</option>`).join("")}</select></label>
    <button class="btn fit" id="add">Pôr na fila</button></div><div id="addmsg"></div></div></div></section>
    <section><h2>Tarefas</h2>${js.length ? js.map(jobHTML).join("") : `<div class="paper">${sleepingEmpty("Nenhuma tarefa ainda. Os gatinhos estão tirando uma soneca.")}</div>`}</section>`;
  $("#add").onclick = async e => {
    e.target.disabled = true;
    try { const r = await api("/api/jobs", { task: $("#task").value, workdir: $("#wd").value, flow: $("#flow").value });
      $("#addmsg").innerHTML = `<div class="msg">Tarefa #${r.id} na fila. O worker (leona serve) pega em até 30 segundos.</div>`; setTimeout(render, 1200);
    } catch (x) { $("#addmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; }
    e.target.disabled = false;
  };
  m.querySelectorAll("[data-act]").forEach(b => b.onclick = async () => {
    const id = b.dataset.id, act = b.dataset.act;
    if (act === "chat") { const box = $("#chat-" + id); if (openChats.has(id)) { openChats.delete(id); box.innerHTML = ""; } else { openChats.add(id); box.innerHTML = chatHTML(await api(`/api/jobs/${id}/chat`)); } return; }
    if (act === "approve" && !confirm("Enviar a branch ao GitHub e abrir o PR?")) return;
    b.disabled = true;
    try { await api(`/api/jobs/${id}/${act}`, {}); render(); } catch (x) { alert(x.message); b.disabled = false; }
  });
  for (const id of openChats) { const box = $("#chat-" + id); if (box) box.innerHTML = chatHTML(await api(`/api/jobs/${id}/chat`)); }
}
function jobHTML(j) {
  const crew = (j.agents || []).concat(j.agents.length ? ["tester"] : []);
  return `<article class="paper job ${j.status === "awaiting_approval" ? "tape" : ""}" style="margin-bottom:26px">
    <div class="job-head"><span class="stampd ${j.status}">${STATUS[j.status] || j.status}</span><b class="mono">#${j.id}</b><span class="muted">${esc(j.source)} · fluxo ${esc(j.flow)} · ${usd(j.cost_usd)}</span></div>
    <div class="job-title">${esc(j.task.split("\n")[0])}</div>
    ${j.status === "running" ? `<div class="working alive">${catSVG({ ...catOf("dev-coder"), mood: "talk", size: 70 })}<span class="dots"><span></span><span></span><span></span></span><span class="muted">trabalhando…</span></div>` : ""}
    ${crew.length ? `<div class="crew">${crew.map(n => `<figure>${avatar(n, "idle", 54)}${esc(n)}</figure>`).join("")}</div>` : ""}
    <div class="chips">${j.files.map(f => `<span class="chip">${esc(f)}</span>`).join("")}
      ${j.tests_ok !== null ? `<span class="chip ${j.tests_ok ? "ok" : "no"}">testes ${j.tests_ok ? "ok" : "falhando"}</span><span class="chip ${j.review_ok ? "ok" : "no"}">reviewer ${j.review_ok ? "aprovou" : "não aprovou"}</span>` : ""}</div>
    ${j.error ? `<div class="muted">${esc(j.error)}</div>` : ""}
    <div class="actions">${j.run_id ? `<button class="btn ghost sm" data-act="chat" data-id="${j.id}">Ver a conversa</button>` : ""}
      ${j.status === "awaiting_approval" ? `<button class="btn good sm" data-act="approve" data-id="${j.id}">Aprovar e abrir PR</button>` : ""}
      ${["awaiting_approval", "failed"].includes(j.status) ? `<button class="btn bad sm" data-act="reject" data-id="${j.id}">Descartar</button>` : ""}
      ${j.pr_url ? `<a href="${esc(j.pr_url)}" target="_blank" rel="noopener">abrir PR no GitHub</a>` : ""}</div>
    <div id="chat-${j.id}"></div></article>`;
}

/* ---------- custo ---------- */
async function cost(m) {
  const c = await api("/api/cost"), mx = a => Math.max(1e-9, ...a.map(x => x.usd));
  const bars = (all, withCat) => { const rows = all.some(x => x.usd > 0) ? all.filter(x => x.usd > 0) : all; return rows.length ? `<div class="sbars">${rows.map((r, i) => `<div class="sbar"><span class="name">${withCat ? avatar(r.name, "idle", 30) : ""}${esc(r.name)}</span>
    <span class="track"><span class="fill" style="display:block;width:${Math.max(3, r.usd / mx(rows) * 100)}%;--c:${PALETTE[i % PALETTE.length]}"></span></span><span class="val">${usd(r.usd)}</span></div>`).join("")}</div>` : `<p class="muted">sem dados</p>`; };
  m.innerHTML = `<div class="kpis"><div class="sticky"><div>gasto total</div><div class="big">${usd(c.total)}</div></div>
    <div class="sticky sky"><div>chamadas ao gateway</div><div class="big">${c.calls}</div></div>
    <div class="sticky pink"><div>custo médio por chamada</div><div class="big">${usd(c.calls ? c.total / c.calls : 0)}</div></div></div>
    <section class="paper tape pink"><h2>Ração do dia</h2><p class="muted" style="margin-top:-6px">Cada tigela é o budget diário do gatinho. Quando esvazia, o gateway para de atender.</p>
    <div class="bowls">${c.budgets.map(b => { const left = b.max ? 1 - b.spend / b.max : 1;
      return `<div class="bowlcard">${bowlSVG(left)}<b>${esc(b.agent)}</b><span class="mono">${usd(b.spend)} / ${b.max}</span></div>`; }).join("") || `<p class="muted">rode leona keys sync</p>`}</div></section>
    <div class="grid2"><section class="paper"><h2>Por gatinho</h2>${bars(c.by_agent, true)}</section><section class="paper"><h2>Por modelo</h2>${bars(c.by_model)}</section>
    <section class="paper"><h2>Por provider</h2>${bars(c.by_provider)}</section><section class="paper"><h2>Por dia</h2>${bars(c.by_day)}</section></div>
    <section class="paper"><h2>Rodadas mais caras</h2>${bars(c.by_run)}</section>`;
}

/* ---------- gatinhos (agentes) ---------- */
async function cats(m) {
  const q = new URLSearchParams(location.search);
  if (!editing && AGENTS[q.get("edit")]) { editing = { mode: "edit", data: JSON.parse(JSON.stringify(AGENTS[q.get("edit")])) }; history.replaceState(null, "", location.pathname + location.hash); }
  if (editing) return editor(m);
  const bud = Object.fromEntries((await api("/api/cost")).budgets.map(b => [b.agent, b]));
  const list = Object.values(AGENTS);
  m.innerHTML = `<h2>A sala dos gatinhos</h2><div class="gallery">${list.map((a, i) => `<div class="paper catcard ${["tape", "tape pink", "tape sky"][i % 3]} alive" data-edit="${esc(a.name)}" tabindex="0" role="button" aria-label="editar ${esc(a.name)}">
      <div class="photo" style="--blob:${blobColor(a.cat.color)}">${catSVG({ ...a.cat, size: 110, label: a.name, mood: i % 2 ? "happy" : "idle" })}</div>
      <h3>${esc(a.name)}</h3><p>${esc(a.role || "sem descrição")}</p><span class="model">${esc(a.model)}</span>
      ${bud[a.name] ? bowlSVG(bud[a.name].max ? 1 - bud[a.name].spend / bud[a.name].max : 1, 60) : ""}</div>`).join("")}
    <div class="paper catcard adopt" data-new="1" tabindex="0" role="button" aria-label="adotar um novo gatinho"><div class="plus">+</div><h3>Adotar um gatinho</h3><p>crie um agente novo, escolha a cara dele e o que ele sabe fazer</p></div></div>`;
  m.querySelectorAll("[data-edit]").forEach(el => { const go = () => { const a = AGENTS[el.dataset.edit]; editing = { mode: "edit", data: JSON.parse(JSON.stringify(a)) }; render(); }; el.onclick = go; el.onkeydown = e => { if (e.key === "Enter") go(); }; });
  const adopt = $("[data-new]"), mk = () => { editing = { mode: "new", data: { name: "", role: "", model: META && Object.values(AGENTS)[0].model, temperature: 0.2, max_tokens: 4000, budget_usd: 0.05, daily_budget_usd: 0.5, tools: [],
    cat: { color: "peach", accessory: "none", stripes: false }, system: "Você é um gatinho especialista em ...\n\nExplique aqui o que ele deve fazer, o formato da resposta e o que ele nunca deve fazer." } }; render(); };
  adopt.onclick = mk; adopt.onkeydown = e => { if (e.key === "Enter") mk(); };
}
async function editor(m) {
  const d = editing.data, models = await api("/api/models"), isNew = editing.mode === "new";
  const prev = () => `<div class="alive">${catSVG({ ...d.cat, size: 190, mood: "happy", label: d.name })}</div><h3>${esc(d.name || "sem nome")}</h3><span class="model">${esc(d.model)}</span>`;
  m.innerHTML = `<div class="working"><button class="btn ghost sm" id="back">← voltar</button><h2 style="margin:0">${isNew ? "Adotar um gatinho" : esc(d.name)}</h2></div>
  <div class="editor"><aside class="paper tape sky previewbox"><div id="prev" class="previewbox">${prev()}</div>
    <label style="width:100%">Cor do pelo</label><div class="swatches">${META.colors.map(c => `<button class="swatch ${d.cat.color === c ? "on" : ""}" data-color="${c}" style="background:${blobColor(c)}" aria-label="${c}" title="${c}"></button>`).join("")}</div>
    <label style="width:100%">Acessório</label><div class="pills">${META.accessories.map(a => `<button class="pill ${d.cat.accessory === a ? "on" : ""}" data-acc="${a}">${esc(ACCESSORIES[a] || a)}</button>`).join("")}</div>
    <label class="check"><input type="checkbox" id="stripes" ${d.cat.stripes ? "checked" : ""}> listras de tigrinho</label></aside>
  <section class="paper">
    <div class="row">${isNew ? `<label>Nome (minúsculas, sem espaço)<input id="f-name" value="${esc(d.name)}" placeholder="ex: seguranca"></label>` : ""}
      <label style="flex:2">O que ele faz (uma frase)<input id="f-role" value="${esc(d.role)}"></label></div>
    <div class="row" style="margin-top:12px"><label>Modelo<select id="f-model">${models.map(x => `<option ${x === d.model ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
      <label>Temperatura<input id="f-temp" type="number" step="0.05" value="${d.temperature}"></label><label>Máx. tokens<input id="f-tok" type="number" value="${d.max_tokens}"></label></div>
    <div class="row" style="margin-top:12px"><label>Ração por rodada (US$)<input id="f-b" type="number" step="0.01" value="${d.budget_usd}"></label>
      <label>Ração por dia (US$, o gateway corta)<input id="f-d" type="number" step="0.01" value="${d.daily_budget_usd}"></label></div>
    <p style="margin:14px 0 4px;font:700 1.25rem var(--hand)">Ferramentas que ele pode usar</p><div class="row" style="gap:6px 18px">${META.tools.map(t => `<label class="check"><input type="checkbox" data-tool="${t}" ${d.tools.includes(t) ? "checked" : ""}> ${t}</label>`).join("")}</div>
    <p class="muted" style="margin:0 0 8px">Sem ferramentas ele só conversa. Com elas, mexe nos arquivos do worktree.</p>
    <label>Instruções (prompt de sistema)<textarea id="f-sys" rows="14">${esc(d.system)}</textarea></label>
    <div class="row" style="margin-top:14px"><button class="btn fit" id="save">${isNew ? "Adotar" : "Salvar"}</button>${isNew ? "" : `<button class="btn bad fit" id="del">Apagar gatinho</button>`}</div><div id="agmsg"></div></section></div>`;
  const refresh = () => { $("#prev").innerHTML = prev(); m.querySelectorAll("[data-color]").forEach(b => b.classList.toggle("on", b.dataset.color === d.cat.color)); m.querySelectorAll("[data-acc]").forEach(b => b.classList.toggle("on", b.dataset.acc === d.cat.accessory)); };
  m.querySelectorAll("[data-color]").forEach(b => b.onclick = () => { d.cat.color = b.dataset.color; refresh(); });
  m.querySelectorAll("[data-acc]").forEach(b => b.onclick = () => { d.cat.accessory = b.dataset.acc; refresh(); });
  $("#stripes").onchange = e => { d.cat.stripes = e.target.checked; refresh(); };
  $("#f-model").onchange = e => { d.model = e.target.value; refresh(); };
  if (isNew) $("#f-name").oninput = e => { d.name = e.target.value.trim(); $("#prev h3").textContent = d.name || "sem nome"; };
  $("#back").onclick = () => { editing = null; render(); };
  $("#save").onclick = async () => {
    const body = { ...d, name: d.name, role: $("#f-role").value, model: $("#f-model").value, temperature: $("#f-temp").value, max_tokens: $("#f-tok").value,
      budget_usd: $("#f-b").value, daily_budget_usd: $("#f-d").value, system: $("#f-sys").value, tools: [...m.querySelectorAll("[data-tool]")].filter(x => x.checked).map(x => x.dataset.tool) };
    try { const r = await api(isNew ? "/api/agents" : "/api/agents/" + d.name, body);
      $("#agmsg").innerHTML = `<div class="msg">${isNew ? "Gatinho adotado!" : "Salvo"} em agents/${esc(d.name)}.md${r.aviso ? "\n" + esc(r.aviso) : ""}</div>`; pending();
      if (isNew) setTimeout(() => { editing = null; render(); }, 900);
    } catch (x) { $("#agmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; }
  };
  if (!isNew) $("#del").onclick = async () => {
    if (!confirm(`Apagar o gatinho ${d.name}? O arquivo agents/${d.name}.md será removido.`)) return;
    try { await api(`/api/agents/${d.name}/delete`, {}); editing = null; render(); } catch (x) { $("#agmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; }
  };
}

/* ---------- fluxos ---------- */
const ROUTE_LABEL = { next: "", on_pass: "passou", on_fail: "falhou", on_approve: "aprovou", on_reject: "reprovou" };
function drawFlow(doc) {
  const steps = doc.steps || {}, names = Object.keys(steps);
  const nodes = [{ id: "__in" }, ...names.map(n => ({ id: n, st: steps[n] })), { id: "__out" }];
  const idx = Object.fromEntries(nodes.map((n, i) => [n.id, i]));
  const PITCH = 172, X0 = 84, CAT = 100, cx = i => X0 + i * PITCH, W = X0 * 2 + PITCH * (nodes.length - 1);
  const routes = st => st.type === "agent" ? (st.verdict ? ["on_approve", "on_reject"] : ["next"]) : ({ plan: ["next"], code: ["next"], tests: ["on_pass", "on_fail"], review: ["on_approve", "on_reject"] }[st.type] || []);
  const edges = [{ a: 0, b: idx[doc.start] ?? 1, key: "next" }];
  for (const n of names) for (const k of routes(steps[n])) { const t = steps[n][k]; edges.push({ a: idx[n], b: t === "end" ? nodes.length - 1 : idx[t], key: k }); }
  let up = 30, down = 40;
  for (const e of edges) { const span = Math.abs(e.b - e.a); if (e.b > e.a + 1) up = Math.max(up, 34 + 16 * span); if (e.b <= e.a) down = Math.max(down, 46 + 18 * (span + 1)); }
  const catTop = up + 10, catH = Math.round(CAT * 1.217), midY = catTop + catH * 0.5, botY = catTop + catH + 46, H = botY + 14 + down + 24;
  let out = "", lines = "";
  const arcY = botY + 14;
  for (const e of edges) {
    const bad = e.key === "on_fail" || e.key === "on_reject", cls = "edge" + (bad ? " bad" : ""), mk = bad ? "arr-bad" : "arr-ink", x1 = cx(e.a), x2 = cx(e.b);
    let d, lx, ly;
    if (e.b === e.a + 1) { d = `M${x1 + 56} ${midY} L${x2 - 58} ${midY}`; lx = (x1 + x2) / 2; ly = midY - 12; }
    else if (e.b > e.a) { const depth = 34 + 16 * (e.b - e.a); d = `M${x1 + 10} ${catTop + 6} Q${(x1 + x2) / 2} ${catTop + 6 - depth * 2} ${x2 - 10} ${catTop + 6}`; lx = (x1 + x2) / 2; ly = catTop + 6 - depth - 6; }
    else { const depth = 40 + 18 * (e.a - e.b + 1); d = `M${x1} ${arcY} Q${(x1 + x2) / 2} ${arcY + depth * 2} ${x2} ${arcY}`; lx = (x1 + x2) / 2; ly = arcY + depth + 20; }
    lines += `<path class="${cls}" d="${d}" marker-end="url(#${mk})"/>`;
    if (ROUTE_LABEL[e.key]) out += `<text class="lab ${bad ? "bad" : ""}" x="${lx}" y="${ly}" text-anchor="middle">${ROUTE_LABEL[e.key]}</text>`;
  }
  /* o retângulo invisível dá altura ao grupo: sem ele, linhas retas têm caixa de altura 0 e o filtro as apaga */
  out = `<g filter="url(#wobble-soft)"><rect x="0" y="0" width="${W}" height="${H}" fill="none"/>${lines}</g>` + out;
  nodes.forEach((n, i) => {
    const x = cx(i);
    if (n.id === "__in") out += `<g filter="url(#wobble)"><rect class="note" x="${x - 30}" y="${midY - 38}" width="60" height="76" rx="4" transform="rotate(-6 ${x} ${midY})"/><path d="M${x - 18} ${midY - 16} h34 M${x - 18} ${midY - 4} h34 M${x - 18} ${midY + 8} h22" stroke="#2b2b33" stroke-width="2.4" stroke-linecap="round"/></g><text x="${x}" y="${botY - 4}" text-anchor="middle" font-size="22">tarefa</text>`;
    else if (n.id === "__out") out += `<g filter="url(#wobble)"><path d="M${x - 14} ${midY + 44} V${midY - 44}" stroke="#2b2b33" stroke-width="4" stroke-linecap="round"/><path d="M${x - 12} ${midY - 42} L${x + 36} ${midY - 26} L${x - 12} ${midY - 8} Z" fill="#8fe0bd" stroke="#2b2b33" stroke-width="3" stroke-linejoin="round"/></g><text x="${x}" y="${botY - 4}" text-anchor="middle" font-size="22">pronto</text>`;
    else {
      const st = n.st, who = st.type === "tests" ? "tester" : st.agent;
      out += `<g transform="translate(${x - CAT / 2},${catTop})" class="alive">${catSVG({ ...catOf(who), size: CAT, mood: "idle", label: who })}</g>
        <text x="${x}" y="${botY - 18}" text-anchor="middle" font-size="23">${esc(n.id)}</text><text class="sub" x="${x}" y="${botY - 2}" text-anchor="middle">${esc(st.type === "tests" ? "pytest" : st.agent)}${st.verdict ? " · julga" : ""}</text>`;
    }
  });
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Fluxo de gatinhos">${out}</svg>`;
}
async function flows(m) {
  if (!FLOWS.find(f => f.name === selFlow)) selFlow = "dev";
  const f = await api("/api/flow?name=" + encodeURIComponent(selFlow));
  m.innerHTML = `<div class="flowtabs"><h2 style="margin:0">Fluxos</h2>${FLOWS.map(x => `<button class="pill ${x.name === selFlow ? "on" : ""}" data-flow="${esc(x.name)}">${esc(x.name)}</button>`).join("")}
    <input id="newflow" placeholder="novo-fluxo" style="max-width:170px"><button class="btn sm ghost" id="mkflow">+ criar</button></div>
  <section class="paper tape sky"><h2>${esc(f.steps.name || selFlow)} <span class="muted" style="font-size:1.1rem;font-family:var(--body)">· até ${f.steps.limits?.max_iterations ?? 4} voltas, US$ ${f.steps.limits?.max_cost_usd ?? 0.3}, ${f.steps.limits?.max_steps ?? 40} passos</span></h2>
    <div class="diagram" id="dg">${drawFlow(f.steps)}</div></section>
  <section class="paper"><h2>flows/${esc(selFlow)}.yaml</h2><textarea id="raw" rows="24" spellcheck="false">${esc(f.raw)}</textarea>
    <div class="row" style="margin-top:12px"><button class="btn fit" id="saveflow">Validar e salvar</button><button class="btn ghost fit" id="addstep">+ passo com gatinho</button>${selFlow === "dev" ? "" : `<button class="btn bad fit" id="delflow">Apagar fluxo</button>`}</div><div id="fmsg"></div></section>`;
  m.querySelectorAll("[data-flow]").forEach(b => b.onclick = () => { selFlow = b.dataset.flow; render(); });
  $("#mkflow").onclick = async () => { try { const n = $("#newflow").value.trim(); await api("/api/flows", { name: n }); selFlow = n; render(); } catch (x) { $("#fmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; } };
  let t; const live = async () => { try { const r = await api("/api/flow/validate", { raw: $("#raw").value }); $("#dg").innerHTML = drawFlow(r.steps); $("#fmsg").innerHTML = ""; } catch (x) { $("#fmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; } };
  $("#raw").oninput = () => { clearTimeout(t); t = setTimeout(live, 450); };
  $("#addstep").onclick = () => { const first = Object.keys(AGENTS)[0]; $("#raw").value = $("#raw").value.replace(/\s*$/, "\n") + `  novo_passo:\n    type: agent\n    agent: ${first}\n    include: [plan]\n    output: notas\n    next: end\n`; live(); };
  $("#saveflow").onclick = async () => { try { await api("/api/flow", { name: selFlow, raw: $("#raw").value }); $("#fmsg").innerHTML = `<div class="msg">Fluxo válido e salvo. A próxima rodada já usa.</div>`; pending(); } catch (x) { $("#fmsg").innerHTML = `<div class="msg err">${esc(x.message)}</div>`; } };
  if (selFlow !== "dev") $("#delflow").onclick = async () => { if (!confirm(`Apagar o fluxo ${selFlow}?`)) return; await api(`/api/flows/${selFlow}/delete`, {}); selFlow = "dev"; render(); };
}

render();
setInterval(() => { if (["tasks", "cost"].includes(tab) && !document.activeElement.matches("textarea,input,select")) render(); }, 15000);
