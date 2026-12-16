"""O Escritório: a visão do dono. Traduz jobs, transcrições e quadro em SALAS, REUNIÃO e ENTREGA.

Nada aqui decide trabalho: só lê o que o motor já grava (queue.db, runs/<id>/transcript.json, board.db, summary)
e devolve no vocabulário do escritório. Cada job é uma sala; cada passo do fluxo é alguém falando na reunião.
"""
import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone

from . import board, projects
from .agents import load_agent
from .config import AGENTS_DIR, RUNS_DIR
from .flow import load_flow
from .queue import Queue

OWNER_NOTES = "notas-do-dono.jsonl"
# participantes que não são modelos: aparecem na sala como gatos de sistema
SYSTEM = {
    "tester": {"nick": "Lupa", "role": "Roda os testes de verdade", "cat": {"shape": "box", "pattern": "none", "accessory": "magnifier"}},
    "guardiao": {"nick": "Guardião", "role": "Confere a definição de pronto (regras, não modelo)", "cat": {"shape": "box", "pattern": "patch", "accessory": "star"}},
    "sandbox": {"nick": "Caixa", "role": "Sobe o app num ambiente isolado", "cat": {"shape": "round", "pattern": "none", "accessory": "hat"}},
}
STATUS = {
    "queued": ("na fila", "wait"), "running": ("reunião em andamento", "live"), "awaiting_gate": ("esperando você", "ask"),
    "awaiting_approval": ("pronto para você ver", "ready"), "delivered": ("entregue", "done"), "pr_open": ("PR aberto", "done"),
    "failed": ("parou", "stop"), "rejected": ("descartado", "done"),
}
ACTIVE = ("queued", "running", "awaiting_gate", "awaiting_approval")   # sempre aparecem; o resto (inclusive o que parou) só se for recente
BUILDER_TYPES = ("code", "harness", "agent", "manager")


def _summary(job) -> dict:
    try:
        return json.loads(job["summary"] or "null") or {}
    except (TypeError, ValueError):
        return {}


def _transcript(run_id: str | None) -> list[dict]:
    try:
        return json.loads((RUNS_DIR / (run_id or "-") / "transcript.json").read_text())
    except (OSError, ValueError):
        return []


def _notes(run_id: str | None) -> list[dict]:
    try:
        return [json.loads(l) for l in (RUNS_DIR / (run_id or "-") / OWNER_NOTES).read_text().splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def title_of(task: str) -> str:
    first = (task or "").strip().splitlines()[0] if (task or "").strip() else "Pedido"
    first = re.sub(r"\s+", " ", first).strip(" .")
    return (first[:90] + "…") if len(first) > 90 else first


def cat_card(name: str) -> dict:
    """Ficha do gato (agente de verdade ou participante de sistema)."""
    if name in SYSTEM:
        s = SYSTEM[name]
        return {"name": name, "nick": s["nick"], "role": s["role"], "cat": s["cat"], "system": True,
                "personality": "", "memory": [], "model": "nenhum", "computer": "roda no projeto, sem modelo"}
    try:
        a = load_agent(name)
    except Exception:  # noqa: BLE001
        return {"name": name, "nick": name, "role": "", "cat": {"shape": "sitting", "pattern": "none", "accessory": "none"}, "system": True,
                "personality": "", "memory": [], "model": "", "computer": ""}
    prof = a.profile or {}
    personality = a.personality or " ".join(x for x in (prof.get("objective", ""), prof.get("tone", "")) if x)
    return {"name": a.name, "nick": a.nick or a.name, "role": a.role, "cat": a.cat or {}, "system": False,
            "personality": personality, "memory": list(a.memory), "model": a.model, "computer": ""}


def participants(job) -> list[str]:
    """Quem está na sala: os agentes do fluxo (com o time do projeto, se o gerente usa `team: projeto`) e os gatos de sistema."""
    out: list[str] = []
    try:
        flow = load_flow(job["flow"] or "dev")
    except Exception:  # noqa: BLE001
        return out
    proj = None
    if job["project"]:
        try:
            proj = projects.load_project(job["project"])
        except Exception:  # noqa: BLE001
            proj = None
    for name, st in flow.steps.items():
        kind = st["type"]
        if st.get("agent"):
            out.append(st["agent"])
        if kind == "manager":
            team = st.get("team")
            members = [m["agente"] for m in (proj.team if proj else [])] if team == "projeto" else list(team or [])
            out.extend(members)
        if kind == "tests":
            out.append("tester")
        if kind == "guardian":
            out.append("guardiao")
        if kind == "sandbox":
            out.append("sandbox")
    seen, uniq = set(), []
    for n in out:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def _short(text: str, limit: int = 320) -> str:
    """Primeira fala útil de uma resposta longa (sem cabeçalhos markdown nem blocos de código)."""
    t = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    lines = [l.strip(" #*>-\t") for l in t.splitlines()]
    lines = [l for l in lines if l and not l.startswith("[OpenHands saiu")]
    joined = " ".join(lines[:4])
    joined = re.sub(r"\[OpenHands saiu com código \d+\]\s*", "", joined)
    joined = re.sub(r"\*\*|__|`", "", joined)   # markdown cru não aparece na reunião
    joined = re.sub(r"\s+", " ", joined).strip()
    return (joined[:limit - 1] + "…") if len(joined) > limit else joined


def message_of(entry: dict) -> dict:
    who, text = entry.get("agent", ""), entry.get("text", "") or ""
    kind, short = "say", _short(text)
    if who == "tester":
        ok = "passed" in text and "failed" not in text and "error" not in text.lower()
        kind, short = ("action" if ok else "block"), ("Rodei os testes: " + (_tail_line(text) or ("passaram" if ok else "falharam")))
    elif who == "guardiao":
        ok = text.startswith("PRONTO")
        kind = "ok" if ok else "block"
        short = "Definição de pronto conferida: tudo certo." if ok else "Devolvi: " + _short(text.split("\n", 1)[-1], 260)
    elif who == "sandbox":
        ok = text.startswith("NO AR")
        kind, short = ("action" if ok else "block"), ("Subi o app no ambiente isolado." if ok else "O app não subiu: " + _short(text[8:], 240))
    elif text.startswith("ERRO"):
        kind = "block"
    elif "[leona] DESFEITO" in text:
        kind = "block"
        short = _short(text.split("[leona] DESFEITO")[0], 200) + " · A plataforma desfez o que ele mexeu fora da área dele."
    if entry.get("kind") == "start":
        kind = "start"
    return {"who": who, "kind": kind, "text": short, "full": text[:6000], "cost": round(float(entry.get("cost_usd") or 0), 5), "step": entry.get("step", 0)}


def _tail_line(text: str) -> str:
    for l in reversed((text or "").splitlines()):
        l = l.strip(" =")
        if re.search(r"\d+ (passed|failed)", l):
            return l
    return ""


LIVE = "ao-vivo.jsonl"


def _live(run_id: str | None) -> list[dict]:
    try:
        return [json.loads(l) for l in (RUNS_DIR / (run_id or "-") / LIVE).read_text().splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def meeting(job) -> list[dict]:
    """A reunião: transcript + falas ao vivo do passo que ainda roda (gerente e time), intercaladas com o que o dono disse.
    Fala ao vivo que já entrou no transcript (mesmo `seq`) não repete; aviso de "peguei a tarefa" só aparece enquanto ela roda."""
    entries = _transcript(job["run_id"])
    done = {e.get("seq") for e in entries if e.get("seq")}
    pending = [e for e in _live(job["run_id"]) if e.get("seq") not in done]
    if job["status"] != "running":
        pending = [e for e in pending if not e.get("transient")]
    elif pending and pending[-1].get("transient"):
        pending = [e for e in pending if not e.get("transient")] + [pending[-1]]
    else:
        pending = [e for e in pending if not e.get("transient")]
    msgs = [message_of(e) for e in entries + pending]
    for n in sorted(_notes(job["run_id"]), key=lambda n: n.get("after", 0), reverse=True):
        msgs.insert(min(int(n.get("after", len(msgs))), len(msgs)), {"who": "voce", "kind": "owner", "text": n.get("text", ""), "full": n.get("text", ""), "cost": 0, "step": 0})
    return msgs


def computers() -> dict[str, str]:
    """Quais gatos estão com o computador (container do OpenHands) ligado agora."""
    if shutil.which("docker") is None:
        return {}
    r = subprocess.run(["docker", "ps", "--filter", "label=leona.harness=1", "--format", '{{.Label "leona.agent"}}\t{{.RunningFor}}'],
                       capture_output=True, text=True, timeout=10)
    out = {}
    for line in r.stdout.splitlines():
        agent, _, since = line.partition("\t")
        if agent:
            out[agent] = since
    return out


def checks(job, s: dict, msgs: list[dict]) -> list[dict]:
    """Travas de segurança, no estado atual: espera, ok, barrou (e depois passou) ou barrando."""
    def state_of(who):
        hits = [m for m in msgs if m["who"] == who]
        if not hits:
            return "wait"
        blocked_before = any(m["kind"] == "block" for m in hits[:-1])
        last = hits[-1]["kind"]
        if last == "block":
            return "stop"
        return "fixed" if blocked_before else "ok"
    try:
        kinds = {st["type"] for st in load_flow(job["flow"] or "dev").steps.values()}
    except Exception:  # noqa: BLE001
        kinds = set()
    out = []
    if "tests" in kinds:
        out.append({"key": "testes", "label": "Testes passando", "state": state_of("tester")})
    if "guardian" in kinds:
        dod = s.get("dod") or []
        out.append({"key": "pronto", "label": "Definição de pronto (README, segredos, teste para código novo)", "state": state_of("guardiao"),
                    "detail": [{"label": d.get("label") or d.get("rule"), "ok": d.get("ok")} for d in dod] if dod else []})
    area_blocks = [m for m in msgs if "DESFEITO" in m["full"]]
    if job["project"]:
        out.append({"key": "area", "label": "Cada gato só mexeu na própria área", "state": "fixed" if area_blocks else ("ok" if msgs else "wait"),
                    "note": "a plataforma desfez mudanças fora da área" if area_blocks else ""})
    if "sandbox" in kinds:
        out.append({"key": "sandbox", "label": "App no ar no ambiente isolado", "state": state_of("sandbox")})
    if "review" in kinds:
        st = "wait"
        if job["status"] in ("awaiting_approval", "delivered", "pr_open"):
            st = "ok" if s.get("reviewer_approved") else "stop"
        out.append({"key": "revisor", "label": "Revisor aprovou", "state": st})
    return out


def question(job, s: dict) -> dict | None:
    """Quando a sala precisa de uma decisão do dono: uma pergunta com opções prontas."""
    if job["status"] == "awaiting_gate":
        gate = job["gate"] or s.get("gate") or ""
        if gate == "plan":
            return {"kind": "plan", "text": "Montei o plano. Posso seguir?", "detail": s.get("plan", "")[:4000],
                    "options": [{"label": "Pode seguir", "action": "approve"}, {"label": "Quero ajustar o plano", "action": "reply"}]}
        return {"kind": gate, "text": f"Preciso da sua aprovação para: {projects.GATE_LABEL.get(gate, gate)}.", "detail": "",
                "options": [{"label": "Pode seguir", "action": "approve"}, {"label": "Ajustar", "action": "reply"}]}
    if job["status"] == "failed":
        return {"kind": "failed", "text": "A reunião parou.", "detail": (job["error"] or "")[:1500],
                "options": [{"label": "Tentar de novo", "action": "retry"}, {"label": "Descartar", "action": "reject"}]}
    return None


def _minutes(job) -> int:
    try:
        a = datetime.fromisoformat(job["created_at"])
        b = datetime.fromisoformat(job["updated_at"]) if job["status"] not in ("running", "queued") else datetime.now(a.tzinfo)
        return max(0, round((b - a).total_seconds() / 60))
    except (TypeError, ValueError):
        return 0


def delivery(job, s: dict, msgs: list[dict]) -> dict | None:
    if job["status"] not in ("awaiting_approval", "delivered", "pr_open"):
        return None
    last_by: dict[str, str] = {}
    for m in msgs:
        if m["who"] not in SYSTEM and m["who"] != "voce" and m["kind"] in ("say", "block") and m["text"]:
            last_by[m["who"]] = m["text"]
    return {"sandbox_url": s.get("sandbox_url") or "", "files": s.get("files_changed") or [], "cost": round(float(job["cost_usd"] or 0), 4),
            "minutes": _minutes(job), "tests_ok": s.get("tests_ok"), "reviewer_approved": s.get("reviewer_approved"),
            "by": [{"who": w, "text": t} for w, t in last_by.items()], "pr_url": job["pr_url"] or "", "delivered": job["status"] != "awaiting_approval"}


def progress(job, msgs: list[dict]) -> int:
    if job["status"] in ("awaiting_approval", "delivered", "pr_open"):
        return 100
    try:
        n = len(load_flow(job["flow"] or "dev").steps)
    except Exception:  # noqa: BLE001
        n = 5
    return min(95, round(100 * len({m["who"] for m in msgs if m["who"] != "voce"}) / max(1, n + 1)))


def room(job_id: int) -> dict:
    q = Queue()
    job = q.get(job_id)
    if job is None:
        raise ValueError(f"sala {job_id} não existe")
    s = _summary(job)
    msgs = meeting(job)
    who = participants(job)
    pcs = computers() if job["status"] == "running" else {}
    label, tone = STATUS.get(job["status"], (job["status"], "wait"))
    speaking = next((m["who"] for m in reversed(msgs) if m["who"] != "voce"), None) if job["status"] == "running" else None
    return {
        "id": job["id"], "title": title_of(job["task"]), "task": job["task"].split("\n\n## Projeto")[0][:3000], "project": job["project"] or "",
        "status": job["status"], "status_label": label, "tone": tone, "minutes": _minutes(job), "cost": round(float(job["cost_usd"] or 0), 4),
        "people": [cat_card(n) for n in who], "speaking": speaking, "messages": msgs,
        "board": board.tasks(job["run_id"]) if job["run_id"] else [],
        "computers": [{"who": n, "since": pcs.get(n, ""), "on": n in pcs} for n in who if n not in SYSTEM and n not in ("planner", "gerente")]
        if job["status"] == "running" else [],
        "checks": checks(job, s, msgs), "question": question(job, s), "delivery": delivery(job, s, msgs), "progress": progress(job, msgs),
    }


def office() -> dict:
    q = Queue()
    jobs = [dict(r) for r in q.list()][::-1]
    now = datetime.now(timezone.utc)
    rooms, busy = [], set()
    for j in jobs:
        recent = False
        try:
            upd = datetime.fromisoformat(j["updated_at"])
            upd = upd if upd.tzinfo else upd.astimezone()   # a fila grava hora local sem fuso
            recent = (now - upd) < timedelta(days=1)
        except (TypeError, ValueError):
            pass
        if j["status"] not in ACTIVE and not recent:
            continue
        msgs = meeting(j) if j["status"] in ("running", "awaiting_gate", "awaiting_approval") else []
        who = participants(j)
        label, tone = STATUS.get(j["status"], (j["status"], "wait"))
        speaking = next((m["who"] for m in reversed(msgs) if m["who"] != "voce"), None) if j["status"] == "running" else None
        if j["status"] == "running":
            busy.update(who)
        rooms.append({"id": j["id"], "title": title_of(j["task"]), "project": j["project"] or "", "status": j["status"], "status_label": label,
                      "tone": tone, "people": who, "speaking": speaking, "progress": progress(j, msgs) if msgs else (100 if tone in ("ready", "done") else 0),
                      "cost": round(float(j["cost_usd"] or 0), 4)})
        if len(rooms) >= 12:
            break
    team = []
    for p in sorted(AGENTS_DIR.glob("*.md")):
        c = cat_card(p.stem)
        c["busy"] = p.stem in busy
        team.append(c)
    today = now.date().isoformat()
    spend = sum(float(j["cost_usd"] or 0) for j in jobs if str(j["created_at"]).startswith(today))
    return {"rooms": rooms, "team": team, "spend_today": round(spend, 4), "projects": [p.name for p in projects.list_projects()]}


def history_of(name: str, limit: int = 6) -> list[dict]:
    out = []
    for j in [dict(r) for r in Queue().list()][::-1]:
        s = _summary(j)
        if name in (s.get("cost_by_agent") or {}):
            out.append({"id": j["id"], "title": title_of(j["task"]), "project": j["project"] or "", "status": STATUS.get(j["status"], (j["status"],))[0]})
        if len(out) >= limit:
            break
    return out


def say(job_id: int, text: str) -> dict:
    """O dono fala na sala. Reunião rolando: vira nota que os gatos leem na próxima rodada. Parada: vira ajuste/continuação."""
    from . import actions
    text = (text or "").strip()
    if not text:
        raise ValueError("escreva o que você quer dizer para a sala")
    q = Queue()
    job = q.get(job_id)
    if job is None:
        raise ValueError(f"sala {job_id} não existe")
    if job["status"] in ("running", "queued"):
        run_dir = RUNS_DIR / (job["run_id"] or f"pendente-{job_id}")
        if not job["run_id"]:
            raise ValueError("a reunião ainda não começou; espere o primeiro gato falar")
        run_dir.mkdir(parents=True, exist_ok=True)
        with (run_dir / OWNER_NOTES).open("a") as f:
            f.write(json.dumps({"text": text[:1500], "after": len(_transcript(job["run_id"])), "ts": time.time()}, ensure_ascii=False) + "\n")
        return {"ok": True, "msg": "Anotado. Os gatos leem isso na próxima fala."}
    return actions.reply(q, job_id, text)


def slug(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    words = [w for w in re.findall(r"[a-z0-9]+", t) if w not in {"um", "uma", "de", "do", "da", "para", "com", "o", "a", "e", "app", "criar", "crie", "cria"}]
    return "-".join(words[:4])[:40].strip("-") or "projeto"


DEFAULT_TEAM = [{"papel": "front", "agente": "gato-front", "area": ["web/**", "static/**", "templates/**"], "motor": "openhands"},
                {"papel": "back", "agente": "gato-back", "area": ["app/**", "tests/**", "Dockerfile", "requirements.txt"], "motor": "openhands"}]


def delegate(text: str, project: str = "") -> dict:
    """Uma caixa só: o pedido vira uma sala. `project` vazio = o projeto citado no texto, senão o último usado; `novo` = cria um projeto."""
    text = (text or "").strip()
    if len(text) < 4:
        raise ValueError("descreva o que você quer que o time faça")
    names = [p.name for p in projects.list_projects()]
    created = None
    if project == "novo":
        name, i = slug(text), 2
        base = name
        while name in names:
            name, i = f"{base}-{i}", i + 1
        team = [m for m in DEFAULT_TEAM if _exists(m["agente"])]
        p = projects.create_project(name, text[:200], [], level=2, team=team)
        project, created = p.name, p.name
    elif not project:
        low = text.lower()
        project = next((n for n in names if n in low or n.replace("-", " ") in low), "")
        if not project:
            last = next((dict(r)["project"] for r in Queue().list()[::-1] if dict(r)["project"]), "")
            project = last if last in names else (names[0] if names else "")
    if not project:
        raise ValueError("ainda não existe nenhum projeto: escolha 'criar projeto novo'")
    proj = projects.load_project(project)
    job_id = Queue().add(text, ".", flow=proj.flow, project=proj.name)
    return {"ok": True, "id": job_id, "project": proj.name, "created": created}


def _exists(agent: str) -> bool:
    return (AGENTS_DIR / f"{agent}.md").exists()


def cat_profile(name: str) -> dict:
    c = cat_card(name)
    c["history"] = history_of(name)
    if not c["system"]:
        a = load_agent(name)
        uses_oh = any(m["agente"] == name and m["motor"] == "openhands" for p in projects.list_projects() for m in p.team)
        c["computer"] = "container próprio (OpenHands): Python 3.12, Node 22, terminal; internet só npm, PyPI e GitHub" if uses_oh else \
            ("ferramentas da plataforma (ler, escrever, testar)" if a.tools or a.grants else "só conversa (organiza, não mexe em código)")
    return c

