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
    url, note = github.publish(job, s)
    q.update(job_id, status="pr_open", pr_url=url)
    return {"ok": True, "url": url, "msg": f"{note} {url}"}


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


def reply(q: Queue, job_id: int, text: str) -> dict:
    """Responde ao que o gatinho mostrou: ajusta o plano, pede mudança no resultado ou manda o próximo pedido do projeto."""
    text = (text or "").strip()
    if not text:
        raise ValueError("escreva o que você quer ajustar ou pedir")
    job = q.get(job_id)
    s = json.loads(job["summary"]) if job["summary"] else {}
    if job["status"] == "awaiting_gate" or job["status"] == "awaiting_approval":
        s["resume_mode"] = "replan" if (job["status"] == "awaiting_gate" and job["gate"] == "plan") else "revise"
        s["feedback"] = text
        q.update(job_id, status="queued", gate="", summary=s)
        return {"ok": True, "msg": "ajuste enviado; o worker retoma em instantes" if s["resume_mode"] == "revise" else "ajuste enviado; o planner vai refazer o plano"}
    if job["status"] in ("delivered", "pr_open", "failed"):
        before = job["task"].splitlines()[0][:200]
        files = ", ".join((s.get("files_changed") or [])[:8])
        task = f"{text}\n\n(Continuação do pedido anterior \"{before}\". O código atual do projeto já inclui o que foi entregue{': ' + files if files else ''}.)"
        new_id = q.add(task, job["workdir"], source=f"continuação #{job_id}", flow=job["flow"], project=job["project"])
        return {"ok": True, "id": new_id, "msg": f"novo pedido #{new_id} na fila"}
    raise ValueError(f"job está '{job['status']}': espere ele chegar a uma pausa ou a um resultado")


def retry(q: Queue, job_id: int) -> dict:
    """Tenta de novo um job que falhou (ex: modelo sobrecarregado). Retoma da última pausa, ou recomeça do zero."""
    job = q.get(job_id)
    if job["status"] != "failed":
        raise ValueError(f"job está '{job['status']}', só dá para tentar de novo um job que falhou")
    s = json.loads(job["summary"]) if job["summary"] else None
    if s and s.get("paused_at"):   # tinha uma pausa aprovada: retoma dali
        q.update(job_id, status="queued", error=None)
        return {"ok": True, "msg": "tentando de novo a partir da última aprovação"}
    run_id = job["run_id"]
    if run_id:   # recomeço limpo: remove o worktree e a branch da tentativa que quebrou
        repo = Path(projects.load_project(job["project"]).path) if job["project"] else ROOT
        subprocess.run(["git", "worktree", "remove", "--force", str(ROOT / "runs" / run_id / "worktree")], cwd=repo, capture_output=True)
        subprocess.run(["git", "branch", "-D", f"leona/{run_id}"], cwd=repo, capture_output=True)
    q.update(job_id, status="queued", error=None, summary="", run_id=None, branch=None)
    return {"ok": True, "msg": "tentando de novo do começo"}
