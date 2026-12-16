"""Painel local (stdlib, sem dependências extras): jobs, custo, agentes e fluxo.

Segurança: só escuta em 127.0.0.1; confere o cabeçalho Host (contra DNS rebinding) e exige JSON nos
POSTs (um site qualquer não consegue disparar POST JSON para o painel sem preflight de CORS).
Os arquivos editados aqui (agents/, flows/) ficam no git; o painel só avisa o que ainda não foi commitado.
"""
import json
import re
import subprocess
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
import yaml

from . import actions, board, connections, guidelines, keys, office, projects, sandbox, team, toolkit, toolruntime
from .agents import TOOL_NAMES, effective_grants, load_agent
from .config import AGENTS_DIR, GATEWAY_KEY, GATEWAY_URL, ROOT, RUNS_DIR
from .flow import FLOW_NAME, flow_path, list_flows, load_flow, parse_flow
from .queue import Queue

WEB = ROOT / "web" / "out"   # gerado por `npm run build` em web/ (Next.js, export estático)
CAT_SHAPES = ["sitting", "round", "box", "pointy"]
CAT_PATTERNS = ["none", "spots", "stripes", "patch"]
CAT_ACCESSORIES = ["none", "glasses", "headphones", "magnifier", "monocle", "hat", "bow", "scarf", "bell", "star"]
AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
_GW = GATEWAY_URL.rsplit("/v1", 1)[0]
GATEWAY_DOWN = "O gateway (LiteLLM, porta 4000) não respondeu. Confira se o Docker está aberto e rode docker compose up -d na pasta infra/."
AGENT_FIELDS = ["name", "model", "max_tokens", "temperature", "budget_usd", "daily_budget_usd", "role", "cat", "profile", "nick", "personality", "memory"]


def _gw(path: str, **params):
    r = requests.get(f"{_GW}{path}", headers={"Authorization": f"Bearer {GATEWAY_KEY}"}, params=params, timeout=15)
    r.raise_for_status()
    return r.json()


def models() -> list[str]:
    return [m["id"] for m in _gw("/v1/models")["data"] if m["id"] != "mock"]


def cost_report() -> dict:
    logs = _gw("/spend/logs")
    by_agent, by_model, by_provider, by_day, by_run = (defaultdict(lambda: [0.0, 0]) for _ in range(5))
    total = 0.0
    for r in logs:
        spend = float(r.get("spend") or 0)
        total += spend
        tags = re.findall(r"agent:([\w-]+)", str(r.get("request_tags")))
        for bucket, k in ((by_model, r.get("model_group")), (by_provider, r.get("custom_llm_provider")),
                          (by_day, str(r.get("startTime", ""))[:10]), (by_run, r.get("session_id") or "-"),
                          (by_agent, tags[0] if tags else "(sem agente)")):
            bucket[k or "-"][0] += spend
            bucket[k or "-"][1] += 1
    fmt = lambda d: sorted(({"name": k, "usd": v[0], "calls": v[1]} for k, v in d.items()), key=lambda x: -x["usd"])  # noqa: E731
    budgets = []
    for name, key in keys.load_keys().items():
        try:
            info = _gw("/key/info", key=key)["info"]
            budgets.append({"agent": name, "spend": info.get("spend", 0), "max": info.get("max_budget")})
        except Exception:  # noqa: BLE001
            pass
    return {"total": total, "calls": len(logs), "by_agent": fmt(by_agent), "by_model": fmt(by_model),
            "by_provider": fmt(by_provider), "by_day": sorted(fmt(by_day), key=lambda x: x["name"]),
            "by_run": fmt(by_run)[:8], "budgets": sorted(budgets, key=lambda b: b["agent"])}


def list_agents() -> list[dict]:
    out = []
    for path in sorted(AGENTS_DIR.glob("*.md")):
        a = load_agent(path.stem)
        out.append({**{f: getattr(a, f) for f in AGENT_FIELDS}, "grants": effective_grants(a), "system": a.system})
    return out


PROFILE_KEYS = {"template": str, "objective": str, "tone": str, "format": str, "rules": list, "extra": str, "manual": bool}


def _profile(p) -> dict:
    """Perfil de trabalho vindo do construtor de agentes: só campos conhecidos, com tamanho limitado."""
    out = {}
    for k, typ in PROFILE_KEYS.items():
        v = (p or {}).get(k)
        if v is None:
            continue
        if typ is list:
            out[k] = [str(x)[:200] for x in v][:20]
        elif typ is bool:
            out[k] = bool(v)
        else:
            out[k] = str(v)[:2000]
    return out


def write_agent(name: str, data: dict, creating: bool) -> dict:
    path = AGENTS_DIR / f"{name}.md"
    if not AGENT_NAME.fullmatch(name):
        raise ValueError("nome inválido (use letras minúsculas, números e hífen)")
    if creating and path.exists():
        raise ValueError(f"já existe um gatinho chamado {name}")
    if not creating and not path.exists():
        raise ValueError("agente inexistente")
    if data["model"] not in models():
        raise ValueError(f"modelo {data['model']!r} não existe no gateway")
    raw = data.get("grants")
    if raw is None:   # cliente antigo: lista simples de ferramentas vira "permitir"
        raw = [{"tool": t, "policy": "allow"} for t in (data.get("tools") or [])]
    grants = toolruntime.validate_grants(raw)
    cat = data.get("cat") or {}
    if (cat.get("shape", "sitting") not in CAT_SHAPES or cat.get("pattern", "none") not in CAT_PATTERNS
            or cat.get("accessory", "none") not in CAT_ACCESSORIES):
        raise ValueError("aparência inválida")
    if not str(data.get("system", "")).strip():
        raise ValueError("o prompt não pode ficar vazio")
    meta = {"name": name, "model": data["model"], "max_tokens": int(data["max_tokens"]),
            "temperature": float(data["temperature"]), "budget_usd": float(data["budget_usd"]),
            "daily_budget_usd": float(data["daily_budget_usd"]), "role": str(data.get("role", ""))[:120],
            "tools": [], "profile": _profile(data.get("profile")), "grants": grants, "cat": {"shape": cat.get("shape", "sitting"), "pattern": cat.get("pattern", "none"),
                                    "accessory": cat.get("accessory", "none")}}
    old = load_agent(name) if path.exists() else None   # apelido, personalidade e memória: mantém o que já tinha se o cliente não mandar
    for k, limit in (("nick", 40), ("personality", 400)):
        v = data.get(k, getattr(old, k, "") if old else "")
        if v:
            meta[k] = str(v).strip()[:limit]
    mem = data.get("memory", list(old.memory) if old else [])
    if mem:
        meta["memory"] = [str(m).strip()[:300] for m in mem if str(m).strip()][:30]
    path.write_text(f"---\n{yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)}---\n{data['system'].strip()}\n")
    try:
        k = keys.load_keys()
        keys.sync_agent(load_agent(name), k)
        keys._save(k)
    except Exception as e:  # noqa: BLE001
        return {"ok": True, "aviso": f"salvo, mas o budget no gateway não foi atualizado: {e}"}
    return {"ok": True}


def delete_agent(name: str) -> dict:
    path = AGENTS_DIR / f"{name}.md"
    if not AGENT_NAME.fullmatch(name) or not path.exists():
        raise ValueError("agente inexistente")
    users = [f for f in list_flows() if any(st.get("agent") == name for st in (yaml.safe_load(flow_path(f).read_text()).get("steps") or {}).values())]
    if users:
        raise ValueError(f"o gatinho {name} é usado nos fluxos: {', '.join(users)}. Tire-o de lá antes.")
    path.unlink()
    k = keys.load_keys()
    if k.pop(name, None):
        keys._save(k)
    try:  # a chave virtual no gateway também some
        requests.post(f"{_GW}/key/delete", headers={"Authorization": f"Bearer {GATEWAY_KEY}"}, json={"key_aliases": [f"agent-{name}"]}, timeout=15)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}


def git_pending() -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain", "agents", "flows"], cwd=ROOT, capture_output=True, text=True).stdout
    return [l[3:] for l in out.splitlines()]


def _progress(run_id: str | None) -> str:
    """Em que passo o job está agora, lendo o histórico que o runner grava a cada passo."""
    path = RUNS_DIR / (run_id or "-") / "transcript.json"
    try:
        last = json.loads(path.read_text())[-1]
        return f"passo {last['step']} · {last['agent']}"
    except Exception:  # noqa: BLE001 - ainda não começou
        return "começando"


def job_rows() -> list[dict]:
    rows = []
    for r in Queue().list():
        d = dict(r)
        s = json.loads(d.pop("summary") or "null")
        d["files"] = s["files_changed"] if s else []
        d["agents"] = list(s["cost_by_agent"]) if s else []
        d["sandbox_url"] = (s or {}).get("sandbox_url", "")
        d["suggestions"] = (s or {}).get("suggestions")
        d["dod"] = (s or {}).get("dod")
        d["progress"] = _progress(d["run_id"]) if d.get("status") == "running" else ""
        d["plan"] = (s or {}).get("plan", "") if d.get("status") == "awaiting_gate" else ""
        d["tests_ok"] = s["tests_ok"] if s and s.get("has_tests", True) else None
        d["review_ok"] = s["reviewer_approved"] if s and s.get("has_review", True) else None   # fluxo sem revisor: não mostra selo de revisor
        rows.append(d)
    return rows[::-1]


def job_chat(job_id: int) -> list[dict]:
    job = Queue().get(job_id)
    if not job["run_id"]:
        return []
    path = RUNS_DIR / job["run_id"] / "transcript.json"
    return json.loads(path.read_text()) if path.exists() else []


def flows_overview() -> list[dict]:
    out = []
    for name in list_flows():
        try:
            f = load_flow(name)
            out.append({"name": name, "steps": len(f.steps), "ok": True})
        except Exception as e:  # noqa: BLE001
            out.append({"name": name, "steps": 0, "ok": False, "erro": str(e)})
    return out


def flow_detail(name: str) -> dict:
    raw = flow_path(name).read_text()
    return {"name": name, "raw": raw, "steps": yaml.safe_load(raw)}


def approve(job_id: int) -> dict:
    return actions.approve(Queue(), job_id)


def reject(job_id: int) -> dict:
    return actions.reject(Queue(), job_id)


def project_rows() -> list[dict]:
    out = []
    for p in projects.list_projects():
        out.append({**p.as_dict(), "gates": p.gates, "level_label": projects.LEVEL_LABEL[p.level], "app": sandbox.status(p.name, p.port),
                    "jobs": [j.get("id") for j in job_rows() if j.get("project") == p.name]})
    return out


def projects_meta() -> dict:
    return {"levels": {str(k): {"label": projects.LEVEL_LABEL[k], "gates": v} for k, v in projects.LEVELS.items()},
            "gate_labels": projects.GATE_LABEL, "motors": team.MOTORS}


def guidelines_get() -> dict:
    return {"text": guidelines.house_text(), "rules": guidelines.house_rules(), "labels": guidelines.CHECKS}


def guidelines_save(body: dict) -> dict:
    rules = {}
    for k, default in guidelines.DEFAULTS.items():
        v = (body.get("rules") or {}).get(k, default)
        rules[k] = max(50, min(int(v), 20000)) if isinstance(default, int) and not isinstance(default, bool) else bool(v)
    text = str(body.get("text", "")).strip()
    if len(text) < 20:
        raise ValueError("as diretrizes estão curtas demais")
    guidelines.HOUSE_DIR.mkdir(exist_ok=True)
    (guidelines.HOUSE_DIR / "casa.md").write_text(text + "\n")
    (guidelines.HOUSE_DIR / "casa.yaml").write_text("# Definição de pronto: o que o Guardião confere sozinho. Editado pelo painel.\n"
                                                    + yaml.safe_dump({"definicao_de_pronto": rules}, sort_keys=False, allow_unicode=True))
    return {"ok": True}


def project_guidelines_get(name: str) -> dict:
    p = projects.load_project(name)
    return {"text": guidelines.project_text(Path(p.path))}


def project_guidelines_save(name: str, text: str) -> dict:
    """Grava o AGENTS.md na main do repositório do projeto e commita (a main precisa continuar limpa para as entregas)."""
    p = projects.load_project(name)
    repo = Path(p.path)
    if projects._git(repo, "status", "--porcelain"):
        raise ValueError(f"a main de {name} tem alterações não commitadas; resolva antes de mudar as diretrizes")
    (repo / "AGENTS.md").write_text(str(text).strip() + "\n")
    projects._git(repo, "add", "AGENTS.md")
    if projects._git(repo, "status", "--porcelain"):
        projects._git(repo, "commit", "-q", "-m", "atualiza as diretrizes do projeto (AGENTS.md)")
    return {"ok": True}


def approvals_rows() -> list[dict]:
    q = Queue()
    rows = toolruntime.pending_list()
    for r in rows:
        j = q.db.execute("SELECT id, project FROM jobs WHERE run_id=?", (r["run_id"],)).fetchone()
        r["job"], r["project"] = (j["id"], j["project"]) if j else (None, None)
    return rows


def delete_connection(name: str) -> dict:
    users = [a["name"] for a in list_agents() if any(g.get("connection") == name for g in a["grants"])]
    if users:
        raise ValueError(f"a conexão {name} é usada por: {', '.join(users)}. Tire a permissão deles antes.")
    connections.delete(name)
    return {"ok": True}


def make_handler(port: int):
    allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # silencioso
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, default=str)).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _static(self, route: str):
            """Serve web/out: /custo/ -> custo/index.html. Nunca sai da pasta (resolve + relative_to)."""
            import mimetypes
            if not WEB.exists():
                return self._send(503, "Front não gerado. Rode: cd web && npm install && npm run build", "text/plain")
            rel = route.lstrip("/")
            target = (WEB / rel).resolve()
            try:
                target.relative_to(WEB.resolve())
            except ValueError:
                return self._send(404, {"erro": "não encontrado"})
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file() and (WEB / (rel + ".html")).is_file():
                target = WEB / (rel + ".html")
            if not target.is_file():
                return self._send(404, (WEB / "404.html").read_bytes() if (WEB / "404.html").exists() else "não encontrado", "text/html")
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            return self._send(200, target.read_bytes(), ctype)

        def _guard(self) -> bool:
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"erro": "host não permitido"})
                return False
            return True

        def do_GET(self):  # noqa: N802
            if not self._guard():
                return
            try:
                from urllib.parse import parse_qs, urlparse
                u = urlparse(self.path)
                route, qs = u.path, parse_qs(u.query)
                if not route.startswith("/api/"):
                    return self._static(route)
                if m := re.fullmatch(r"/api/projects/([a-z0-9-]+)/guidelines", route):
                    return self._send(200, project_guidelines_get(m[1]))
                if m := re.fullmatch(r"/api/jobs/(\d+)/board", route):
                    rid = Queue().get(int(m[1]))["run_id"]
                    return self._send(200, board.tasks(rid) if rid else [])
                if m := re.fullmatch(r"/api/jobs/(\d+)/chat", route):
                    return self._send(200, job_chat(int(m[1])))
                if m := re.fullmatch(r"/api/rooms/(\d+)", route):
                    return self._send(200, office.room(int(m[1])))
                if m := re.fullmatch(r"/api/cats/([a-z0-9-]+)", route):
                    return self._send(200, office.cat_profile(m[1]))
                if route == "/api/office":
                    return self._send(200, office.office())
                routes = {"/api/jobs": job_rows, "/api/cost": cost_report, "/api/agents": list_agents, "/api/models": models,
                          "/api/git": git_pending, "/api/flows": flows_overview, "/api/tools": toolkit.public_catalog, "/api/connections": connections.public,
                          "/api/approvals": approvals_rows, "/api/audit": lambda: toolruntime.audit(int((qs.get("limit") or ["100"])[0]), (qs.get("external") or ["0"])[0] == "1"),
                          "/api/connection-types": lambda: connections.TYPES, "/api/guidelines": guidelines_get, "/api/projects": project_rows, "/api/projects/meta": projects_meta,
                          "/api/meta": lambda: {"shapes": CAT_SHAPES, "patterns": CAT_PATTERNS, "accessories": CAT_ACCESSORIES, "tools": TOOL_NAMES},
                          "/api/flow": lambda: flow_detail((qs.get("name") or ["dev"])[0])}
                if route in routes:
                    return self._send(200, routes[route]())
                self._send(404, {"erro": "não encontrado"})
            except (ValueError, FileNotFoundError) as e:
                self._send(400, {"erro": str(e)})
            except requests.RequestException:
                self._send(502, {"erro": GATEWAY_DOWN})
            except Exception as e:  # noqa: BLE001
                self._send(500, {"erro": f"{type(e).__name__}: {e}"})

        def do_POST(self):  # noqa: N802
            if not self._guard():
                return
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._send(415, {"erro": "use application/json"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
                route = self.path
                if route == "/api/delegate":
                    return self._send(200, office.delegate(str(body.get("text", "")), str(body.get("project", "") or "")))
                if m := re.fullmatch(r"/api/rooms/(\d+)/say", route):
                    return self._send(200, office.say(int(m[1]), str(body.get("text", ""))))
                if route == "/api/jobs":
                    task = str(body.get("task", "")).strip()
                    if not task:
                        raise ValueError("descreva a tarefa")
                    if body.get("project"):
                        proj = projects.load_project(str(body["project"]))
                        return self._send(200, {"id": Queue().add(task, ".", flow=proj.flow, project=proj.name)})
                    flow = body.get("flow") or "dev"
                    load_flow(flow)  # valida antes de enfileirar
                    return self._send(200, {"id": Queue().add(task, body.get("workdir") or ".", flow=flow)})
                if m := re.fullmatch(r"/api/jobs/(\d+)/reply", route):
                    return self._send(200, actions.reply(Queue(), int(m[1]), str(body.get("text", ""))))
                if m := re.fullmatch(r"/api/jobs/(\d+)/retry", route):
                    return self._send(200, actions.retry(Queue(), int(m[1])))
                if m := re.fullmatch(r"/api/jobs/(\d+)/(approve|reject)", route):
                    return self._send(200, (approve if m[2] == "approve" else reject)(int(m[1])))
                if route == "/api/projects":
                    p = projects.create_project(str(body.get("name", "")), str(body.get("description", "")), body.get("requirements") or [],
                                                level=int(body.get("level", 1)), overrides=body.get("overrides") or {},
                                                team=body.get("team") or [])
                    return self._send(200, {"ok": True, "name": p.name, "port": p.port, "path": p.path, "flow": p.flow})
                if m := re.fullmatch(r"/api/projects/([a-z0-9-]+)/stop", route):
                    return self._send(200, actions.stop_app(m[1]))
                if m := re.fullmatch(r"/api/projects/([a-z0-9-]+)", route):
                    p = projects.update_project(m[1], description=body.get("description"), requirements=body.get("requirements"),
                                                level=body.get("level"), overrides=body.get("overrides"), team=body.get("team"))
                    return self._send(200, {"ok": True, "gates": p.gates, "flow": p.flow, "team": p.team})
                if route == "/api/guidelines":
                    return self._send(200, guidelines_save(body))
                if m := re.fullmatch(r"/api/projects/([a-z0-9-]+)/guidelines", route):
                    return self._send(200, project_guidelines_save(m[1], str(body.get("text", ""))))
                if route == "/api/connections":
                    connections.upsert(str(body.get("name", "")), str(body.get("type", "")), str(body.get("secret", "")), str(body.get("note", "")))
                    return self._send(200, {"ok": True})
                if m := re.fullmatch(r"/api/connections/([a-z0-9-]+)/delete", route):
                    return self._send(200, delete_connection(m[1]))
                if m := re.fullmatch(r"/api/connections/([a-z0-9-]+)/test", route):
                    return self._send(200, connections.test(m[1]))
                if m := re.fullmatch(r"/api/approvals/(\d+)/(approve|reject)", route):
                    return self._send(200, (toolruntime.approve if m[2] == "approve" else toolruntime.reject)(int(m[1])))
                if route == "/api/agents":
                    return self._send(200, write_agent(str(body.get("name", "")), body, creating=True))
                if m := re.fullmatch(r"/api/agents/([\w-]+)/delete", route):
                    return self._send(200, delete_agent(m[1]))
                if m := re.fullmatch(r"/api/agents/([\w-]+)", route):
                    return self._send(200, write_agent(m[1], body, creating=False))
                if route == "/api/flow/validate":
                    raw = body["raw"] if "raw" in body else yaml.safe_dump(body["doc"], sort_keys=False, allow_unicode=True)
                    f = parse_flow(raw)
                    return self._send(200, {"ok": True, "steps": yaml.safe_load(raw), "name": f.name, "raw": raw})
                if route == "/api/flow":
                    raw = body["raw"] if "raw" in body else yaml.safe_dump(body["doc"], sort_keys=False, allow_unicode=True)
                    parse_flow(raw)  # valida antes de gravar
                    flow_path(str(body.get("name", "dev"))).write_text(raw)
                    return self._send(200, {"ok": True, "raw": raw})
                if route == "/api/flows":
                    name = str(body.get("name", ""))
                    path = flow_path(name)
                    if path.exists():
                        raise ValueError(f"já existe o fluxo {name}")
                    base = flow_path("dev").read_text().replace("name: dev", f"name: {name}", 1)
                    path.write_text(base)
                    return self._send(200, {"ok": True})
                if m := re.fullmatch(r"/api/flows/([\w-]+)/delete", route):
                    if m[1] == "dev":
                        raise ValueError("o fluxo dev é o padrão e não pode ser apagado")
                    flow_path(m[1]).unlink()
                    return self._send(200, {"ok": True})
                self._send(404, {"erro": "não encontrado"})
            except (ValueError, KeyError, FileNotFoundError) as e:
                self._send(400, {"erro": str(e)})
            except requests.RequestException:
                self._send(502, {"erro": GATEWAY_DOWN})
            except Exception as e:  # noqa: BLE001
                self._send(500, {"erro": f"{type(e).__name__}: {e}"})

    return H


def serve_panel(port: int = 8088) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(port))
    print(f"painel em http://localhost:{port}  (Ctrl+C para sair)", flush=True)
    srv.serve_forever()
