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

from . import github, keys
from .agents import load_agent
from .config import AGENTS_DIR, GATEWAY_KEY, GATEWAY_URL, ROOT
from .flow import FLOWS_DIR, parse_flow
from .queue import Queue

HTML = (Path(__file__).parent / "panel.html").read_text()
_GW = GATEWAY_URL.rsplit("/v1", 1)[0]
AGENT_FIELDS = ["name", "model", "max_tokens", "temperature", "budget_usd", "daily_budget_usd"]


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
        out.append({**{f: getattr(a, f) for f in AGENT_FIELDS}, "system": a.system})
    return out


def save_agent(name: str, data: dict) -> dict:
    if not re.fullmatch(r"[\w-]+", name) or not (AGENTS_DIR / f"{name}.md").exists():
        raise ValueError("agente inexistente")
    if data["model"] not in models():
        raise ValueError(f"modelo {data['model']!r} não existe no gateway")
    meta = {"name": name, "model": data["model"], "max_tokens": int(data["max_tokens"]),
            "temperature": float(data["temperature"]), "budget_usd": float(data["budget_usd"]),
            "daily_budget_usd": float(data["daily_budget_usd"])}
    if not str(data.get("system", "")).strip():
        raise ValueError("o prompt não pode ficar vazio")
    (AGENTS_DIR / f"{name}.md").write_text(f"---\n{yaml.safe_dump(meta, sort_keys=False)}---\n{data['system'].strip()}\n")
    try:
        k = keys.load_keys()
        keys.sync_agent(load_agent(name), k)
        keys._save(k)
    except Exception as e:  # noqa: BLE001
        return {"ok": True, "aviso": f"salvo, mas o budget no gateway não foi atualizado: {e}"}
    return {"ok": True}


def git_pending() -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain", "agents", "flows"], cwd=ROOT, capture_output=True, text=True).stdout
    return [l[3:] for l in out.splitlines()]


def job_rows() -> list[dict]:
    rows = []
    for r in Queue().list():
        d = dict(r)
        s = json.loads(d.pop("summary") or "null")
        d["files"] = s["files_changed"] if s else []
        d["tests_ok"] = s["tests_ok"] if s else None
        d["review_ok"] = s["reviewer_approved"] if s else None
        rows.append(d)
    return rows[::-1]


def approve(job_id: int) -> dict:
    q = Queue()
    job = q.get(job_id)
    if job["status"] != "awaiting_approval":
        raise ValueError(f"job está '{job['status']}'")
    url = github.publish(job, json.loads(job["summary"]))
    q.update(job_id, status="pr_open", pr_url=url)
    return {"ok": True, "url": url}


def reject(job_id: int) -> dict:
    q = Queue()
    job = q.get(job_id)
    if job["status"] not in ("awaiting_approval", "failed"):
        raise ValueError(f"job está '{job['status']}'")
    if job["summary"]:
        s = json.loads(job["summary"])
        subprocess.run(["git", "worktree", "remove", "--force", s["worktree"]], cwd=ROOT, capture_output=True)
        subprocess.run(["git", "branch", "-D", s["branch"]], cwd=ROOT, capture_output=True)
    q.update(job_id, status="rejected")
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

        def _guard(self) -> bool:
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"erro": "host não permitido"})
                return False
            return True

        def do_GET(self):  # noqa: N802
            if not self._guard():
                return
            try:
                route = self.path.split("?")[0]
                if route == "/":
                    return self._send(200, HTML, "text/html")
                routes = {"/api/jobs": job_rows, "/api/cost": cost_report, "/api/agents": list_agents, "/api/models": models,
                          "/api/git": git_pending,
                          "/api/flow": lambda: {"raw": (FLOWS_DIR / "dev.yaml").read_text(), "steps": yaml.safe_load((FLOWS_DIR / "dev.yaml").read_text())}}
                if route in routes:
                    return self._send(200, routes[route]())
                self._send(404, {"erro": "não encontrado"})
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
                if route == "/api/jobs":
                    task = str(body.get("task", "")).strip()
                    if not task:
                        raise ValueError("descreva a tarefa")
                    return self._send(200, {"id": Queue().add(task, body.get("workdir") or ".")})
                if m := re.fullmatch(r"/api/jobs/(\d+)/(approve|reject)", route):
                    return self._send(200, (approve if m[2] == "approve" else reject)(int(m[1])))
                if m := re.fullmatch(r"/api/agents/([\w-]+)", route):
                    return self._send(200, save_agent(m[1], body))
                if route == "/api/flow":
                    parse_flow(body["raw"])  # valida antes de gravar
                    (FLOWS_DIR / "dev.yaml").write_text(body["raw"])
                    return self._send(200, {"ok": True})
                self._send(404, {"erro": "não encontrado"})
            except (ValueError, KeyError) as e:
                self._send(400, {"erro": str(e)})
            except Exception as e:  # noqa: BLE001
                self._send(500, {"erro": f"{type(e).__name__}: {e}"})

    return H


def serve_panel(port: int = 8088) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(port))
    print(f"painel em http://localhost:{port}  (Ctrl+C para sair)", flush=True)
    srv.serve_forever()
