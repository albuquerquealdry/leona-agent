"""Ações do dono sobre um job (aprovar, descartar, parar o app). Usadas pelo CLI e pelo painel, para os dois agirem igual."""
import json
import subprocess
from pathlib import Path

from . import github, projects, sandbox
from .config import ROOT
from .queue import Queue


def approve(q: Queue, job_id: int) -> dict:
    job = q.get(job_id)
    s = json.loads(job["summary"]) if job["summary"] else None
    if job["status"] == "awaiting_gate":   # aprovou uma pausa (plano, sandbox): volta para a fila e o worker retoma
        q.update(job_id, status="queued", gate="")
        return {"ok": True, "msg": f"aprovado ({projects.GATE_LABEL.get(job['gate'], job['gate'])}); o worker retoma em instantes"}
    if job["status"] != "awaiting_approval":
        raise ValueError(f"job está '{job['status']}', só dá para aprovar 'awaiting_gate' ou 'awaiting_approval'")
    if job["project"]:
        msg = projects.deliver(projects.load_project(job["project"]), s)
        q.update(job_id, status="delivered")
        return {"ok": True, "msg": msg}
    url = github.publish(job, s)
    q.update(job_id, status="pr_open", pr_url=url)
    return {"ok": True, "url": url, "msg": url}


def reject(q: Queue, job_id: int) -> dict:
    job = q.get(job_id)
    if job["status"] not in ("awaiting_gate", "awaiting_approval", "failed"):
        raise ValueError(f"job está '{job['status']}'")
    if job["summary"]:
        s = json.loads(job["summary"])
        repo = Path(projects.load_project(job["project"]).path) if job["project"] else ROOT
        subprocess.run(["git", "worktree", "remove", "--force", s["worktree"]], cwd=repo, capture_output=True)
        subprocess.run(["git", "branch", "-D", s["branch"]], cwd=repo, capture_output=True)
    q.update(job_id, status="rejected", gate="")
    return {"ok": True, "msg": "descartado (worktree e branch removidos)"}


def stop_app(project_name: str) -> dict:
    projects.load_project(project_name)
    sandbox.stop(project_name)
    return {"ok": True}
