"""Worker: busca issues, executa jobs em segundo plano e para na aprovação humana."""
import json
import time
import traceback

from . import actions, github, keys, projects
from .notify import notify
from .queue import Queue
from .runner import run_dev


def intake_issues(q: Queue, label: str = "leona") -> int:
    if not github.has_gh():
        return 0
    n = 0
    for issue in github.fetch_issues(label):
        task, workdir = github.parse_issue(issue)
        if q.add(task, workdir, source=f"issue#{issue['number']}", ref=f"issue#{issue['number']}"):
            n += 1
    return n


def process_one(q: Queue, runner=run_dev, max_iter: int | None = None, max_cost: float | None = None) -> bool:
    """Executa o próximo job da fila (ou retoma um que você aprovou). Devolve False se não havia nenhum."""
    job = q.claim_next()
    if job is None:
        return False
    log = lambda s: print(f"[job {job['id']}] {s}", flush=True)  # noqa: E731
    prev = json.loads(job["summary"]) if job["summary"] else None
    resume = prev if prev and prev.get("paused_at") else None
    try:
        project = projects.load_project(job["project"]) if job["project"] else None
        res = runner(job["task"], job["workdir"], max_iter, max_cost, echo=log, flow_name=None if project else job["flow"], project=project, resume=resume)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira status 'failed', o worker segue vivo
        traceback.print_exc()
        q.update(job["id"], status="failed", error=f"{type(e).__name__}: {e}")
        notify("leona: job falhou", f"#{job['id']} {type(e).__name__}")
        return True
    fields = dict(run_id=res["run_id"], branch=res["branch"], cost_usd=res["cost_usd"], summary=res)
    if res.get("paused_at"):
        q.update(job["id"], status="awaiting_gate", gate=res["gate"], **fields)
        notify("leona: aguardando você", f"#{job['id']}: {projects.GATE_LABEL.get(res['gate'], res['gate'])}")
    elif res["ok"]:
        if project and not project.gates["deliver"]:   # autonomia máxima: entrega sozinho
            q.update(job["id"], status="awaiting_approval", **fields)
            actions.approve(q, job["id"])
            notify("leona: entregue", f"#{job['id']} entregue em {project.name}")
        else:
            q.update(job["id"], status="awaiting_approval", **fields)
            notify("leona: aguardando sua aprovação", f"#{job['id']} pronto (US$ {res['cost_usd']:.3f}). leona approve {job['id']}")
    else:
        why = "testes falhando" if not res["tests_ok"] else ("sandbox não subiu" if project and not res.get("sandbox_url") else "Reviewer não aprovou")
        q.update(job["id"], status="failed", error=why, **fields)
        notify("leona: job não concluiu", f"#{job['id']}: {why}")
    return True


def serve(q: Queue, interval: int = 30, once: bool = False) -> None:
    try:
        print(f"chaves dos agentes: {keys.sync_all()}", flush=True)
    except Exception as e:  # noqa: BLE001 - sem gateway o worker ainda sobe e usa a chave mestra
        print(f"sync de chaves falhou ({e}); usando a chave do gateway", flush=True)
    n = q.recover_interrupted()
    if n:
        print(f"{n} job(s) interrompido(s) voltaram para a fila", flush=True)
    while True:
        try:
            new = intake_issues(q)
            if new:
                print(f"{new} issue(s) nova(s) na fila", flush=True)
        except Exception as e:  # noqa: BLE001 - falha de rede não derruba o worker
            print(f"intake falhou: {e}", flush=True)
        while process_one(q):
            pass
        if once:
            return
        time.sleep(interval)
