"""Executa uma rodada de desenvolvimento e devolve um resumo serializável.

Com `project`, o trabalho acontece num worktree do repositório do PROJETO e os requisitos entram na tarefa.
As etapas com aprovação (plano, sandbox) pausam o fluxo: o estado vai para runs/<id>/state.json e a rodada
é retomada depois com `resume=<resumo da pausa>`.
"""
import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import guidelines
from .config import LANGFUSE_URL, ROOT, RUNS_DIR
from .dev import build_dev_graph, gate_steps
from .flow import load_flow
from .workspace import Workspace


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def apply_resume_mode(state: dict, resume: dict, flow, max_cost: float | None) -> tuple[dict, str]:
    """Prepara o estado salvo para retomar. Devolve (estado, passo inicial).
    gate   : você aprovou uma pausa; segue do passo parado
    replan : você respondeu ao plano; o planner refaz com o seu ajuste e o fluxo pausa de novo no portão
    revise : você viu o resultado e pediu mudança; o coder retoma no mesmo código com o seu pedido como parecer"""
    mode = resume.get("resume_mode") or "gate"
    fb = (resume.get("feedback") or "").strip()
    if mode == "replan":
        state["task"] += f"\n\n## Ajuste pedido pelo dono ao plano anterior\nPlano anterior:\n{state.get('plan', '')}\n\nPedido: {fb}"
        state.update(plan="", paused_at="")
        return state, flow.start
    if mode == "revise":
        after_plan = next((st["next"] for st in flow.steps.values() if st["type"] == "plan" and st.get("next") not in (None, "end")), flow.start)
        state["notes"] = {**(state.get("notes") or {}), "pedido_do_dono": fb, "estagnado": "", "diff_hash": ""}
        state.update(review=f"Pedido do dono depois de ver o resultado: {fb}", approved=False, tests_ok=False, test_output="", sandbox_ok=True,
                     sandbox_log="", iteration=0, steps=0, paused_at="", max_cost_usd=state["cost_usd"] + (max_cost or flow.max_cost_usd))
        return state, after_plan
    step = resume["paused_at"]
    state.update({"paused_at": "", "gates_passed": [*state.get("gates_passed", []), step]})
    return state, step


def run_dev(task: str, workdir: str = ".", max_iter: int | None = None, max_cost: float | None = None, *, run_id: str | None = None,
            flow_name: str | None = None, echo: Callable[[str], None] = print, project=None, resume: dict | None = None) -> dict:
    flow = load_flow(flow_name or (project.flow if project else "dev"))
    gates = project.gates if project else {}
    pause_map = gate_steps(flow, gates)
    run_id = (resume or {}).get("run_id") or run_id or new_run_id()
    out = RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    ws = Workspace(Path(project.path) if project else ROOT, run_id, "." if project else workdir, base=out)

    if resume:   # retomada depois de uma aprovação: o worktree e o estado já existem
        state = json.loads((out / "state.json").read_text())
        state, start = apply_resume_mode(state, resume, flow, max_cost)
        echo(f"retomando {run_id} em '{start}' ({resume.get('resume_mode') or 'aprovado'})\n")
    else:
        ws.create()
        guide = guidelines.context(Path(project.path) if project else ROOT)   # diretrizes da casa + do projeto: todo gatinho recebe
        state = {"run_id": run_id, "task": task + (project.task_suffix() if project else "") + guide, "guard_ok": True, "guard_report": "", "plan": "", "tests_ok": False, "test_output": "",
                 "review": "", "approved": False, "iteration": 0, "steps": 0, "notes": {}, "paused_at": "", "gates_passed": [],
                 "sandbox_ok": True, "sandbox_log": "", "sandbox_url": "", "max_iterations": max_iter or flow.max_iterations,
                 "max_cost_usd": max_cost or flow.max_cost_usd, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []}
        start = None
        echo(f"run {run_id} | worktree {ws.root} | branch {ws.branch}\n")

    sandbox_up = None
    if project and any(st["type"] == "sandbox" for st in flow.steps.values()):
        from . import sandbox
        sandbox_up = lambda wt: sandbox.up(project.name, wt, project.port, run_id)  # noqa: E731

    final: dict = state
    seen = len(state["transcript"])
    for update in build_dev_graph(ws, flow, start=start, pause_before=set(pause_map), sandbox_up=sandbox_up,
                                 team=project.team if project else None).stream(state, stream_mode="values"):
        final = update
        if len(final["transcript"]) > seen:
            for t in final["transcript"][seen:-1]:   # um passo (ex: gerente) pode trazer várias falas de uma vez
                echo(f"[{t['step']}] {t['agent']:<12} {t['tokens_in']}→{t['tokens_out']} tokens  US$ {t['cost_usd']:.6f}")
            t = final["transcript"][-1]
            seen = len(final["transcript"])
            (out / "transcript.json").write_text(json.dumps(final["transcript"], ensure_ascii=False, indent=2))   # progresso ao vivo no painel
            extra = f"  {t['text'][:70]!r}" if t["agent"] in ("tester", "sandbox") else ""
            echo(f"[{t['step']}] {t['agent']:<12} {t['tokens_in']}→{t['tokens_out']} tokens  US$ {t['cost_usd']:.6f}{extra}")

    (out / "transcript.json").write_text(json.dumps(final["transcript"], ensure_ascii=False, indent=2))
    base = {"run_id": run_id, "branch": ws.branch, "worktree": str(ws.root), "flow": flow.name, "project": project.name if project else None,
            "iterations": final["iteration"], "cost_usd": final["cost_usd"], "cost_by_agent": final["cost_by_agent"], "plan": final["plan"],
            "trace": f"{LANGFUSE_URL} (sessão {run_id})", "sandbox_url": final.get("sandbox_url", ""),
            "stagnated": bool((final.get("notes") or {}).get("estagnado"))}
    paused = final.get("paused_at")
    if paused:
        (out / "state.json").write_text(json.dumps(final, ensure_ascii=False, default=str))
        result = {**base, "ok": False, "paused_at": paused, "gate": pause_map[paused], "tests_ok": bool(final["tests_ok"]), "reviewer_approved": False,
                  "commit": "", "review": "", "test_output": "", "diff_path": "", "files_changed": []}
        (out / "resultado.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        return result

    (out / "state.json").write_text(json.dumps(final, ensure_ascii=False, default=str))   # permite pedir ajuste depois
    diff = ws.diff()
    (out / "diff.patch").write_text(diff)
    kinds = [st["type"] for st in flow.steps.values()]
    need_tests = "tests" in kinds
    need_review = "review" in kinds or any(st["type"] == "agent" and st.get("verdict") for st in flow.steps.values())
    need_sandbox = sandbox_up is not None
    guard_ok = "guardian" not in kinds or bool(final.get("guard_ok"))
    manager_ok = "manager" not in kinds or (final.get("notes") or {}).get("gerente_finalizou") == "1"
    ok = bool((final["tests_ok"] or not need_tests) and (final["approved"] or not need_review)
              and (not need_sandbox or final.get("sandbox_ok")) and manager_ok and guard_ok)
    sha = ws.commit(f"leona {run_id}: {task[:60]}") if (final["tests_ok"] or (ok and not need_tests)) else ""
    result = {**base, "commit": sha, "ok": ok, "paused_at": "", "tests_ok": bool(final["tests_ok"]), "reviewer_approved": bool(final["approved"]),
              "has_review": need_review, "has_tests": need_tests,
              "dod": json.loads((final.get("notes") or {}).get("dod") or "null"),
              "review": final["review"], "test_output": final["test_output"][-1500:], "diff_path": str(out / "diff.patch"),
              "files_changed": sorted({l[6:] for l in diff.splitlines() if l.startswith("+++ b/")})}
    (out / "resultado.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
