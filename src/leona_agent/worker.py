"""Worker: busca issues, executa jobs em segundo plano e para na aprovação humana."""
import json
import re
import time
import traceback

from . import harness
from . import actions, github, keys, projects, suggest
from .notify import notify
from .queue import Queue
from .runner import new_run_id, run_dev


def explain(e: Exception) -> str:
    """Mensagem humana para os erros que mais aparecem; o texto técnico vai junto, curto."""
    raw = f"{type(e).__name__}: {e}"
    low = raw.lower()
    if "exceeded your current quota" in low or "resource_exhausted" in low or "free_tier" in low:
        m = re.search(r"retry in (\d+)h(\d+)m", raw)
        when = f" Ela volta em cerca de {m[1]}h{m[2]}min." if m else ""
        why = ("Acabou a cota do provedor do modelo (no plano gratuito do Gemini são poucas chamadas por dia, e o OpenHands usa muitas)."
               f"{when} Para não depender disso: ative o faturamento da chave ou adicione outro provedor.")
    elif "serviceunavailable" in low or "503" in low or "high demand" in low:
        why = "O modelo do Gemini está sobrecarregado (503). Já tentei algumas vezes sozinho. Clique em 'Tentar de novo' em instantes."
    elif "not authorized to call" in low:
        why = "A chave do gatinho não tem permissão para o modelo de reserva. Rode: leona keys sync."
    elif "budget" in low:
        why = "A ração diária de um gatinho acabou (o gateway cortou). Aumente o limite do gatinho ou espere o dia virar."
    elif "connection" in low or "connect" in low:
        why = "Não consegui falar com o gateway ou com o modelo. Confira se o Docker está aberto."
    else:
        why = "Deu erro inesperado."
    return f"{why}\n[{raw[:240]}]"


def intake_issues(q: Queue, label: str = "leona") -> int:
    if not github.can_intake():
        return 0
    token = github._token()
    issues = github.fetch_issues_api(token, label) if token else github.fetch_issues(label)
    n = 0
    for issue in issues:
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
    resume = prev if prev and (prev.get("paused_at") or prev.get("resume_mode")) else None
    run_id = None
    if not resume:   # grava o run_id antes de rodar: se quebrar no meio, dá para achar e limpar o worktree
        run_id = new_run_id()
        q.update(job["id"], run_id=run_id)
    try:
        project = projects.load_project(job["project"]) if job["project"] else None
        res = runner(job["task"], job["workdir"], max_iter, max_cost, echo=log, flow_name=None if project else job["flow"], project=project, resume=resume, run_id=run_id)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira status 'failed', o worker segue vivo
        traceback.print_exc()
        q.update(job["id"], status="failed", error=explain(e))
        notify("leona: job falhou", f"#{job['id']} {type(e).__name__}")
        return True
    rest = "awaiting_gate" if res.get("paused_at") else ("awaiting_approval" if res["ok"] else "failed")
    res["suggestions"] = suggest.suggest(job["task"], rest, {**res, "gate": res.get("gate")}, run_id=res["run_id"])   # o concierge sugere o próximo passo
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
        why = "testes falhando" if not res["tests_ok"] else ("O gatinho travou: o código não mudou entre duas tentativas e o reviewer reprovou de novo. Responda com mais detalhe do que falta (ou peça outra abordagem)." if res.get("stagnated") else ("sandbox não subiu" if project and not res.get("sandbox_url") else "Reviewer não aprovou"))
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
    gone = harness.cleanup_orphans()   # containers de harness de um worker que caiu: o job deles recomeça do zero
    if gone:
        print(f"{gone} container(s) órfão(s) de harness derrubado(s)", flush=True)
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
