"""Executa uma rodada de desenvolvimento (Planner, Coder, Tester, Reviewer) e devolve um resumo serializável."""
import json
import secrets
from datetime import datetime
from typing import Callable

from .config import LANGFUSE_URL, ROOT, RUNS_DIR
from .dev import build_dev_graph
from .flow import load_flow
from .workspace import Workspace


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def run_dev(task: str, workdir: str, max_iter: int | None = None, max_cost: float | None = None, *, run_id: str | None = None,
            flow_name: str = "dev", echo: Callable[[str], None] = print) -> dict:
    run_id = run_id or new_run_id()
    flow = load_flow(flow_name)
    max_iter = max_iter or flow.max_iterations
    max_cost = max_cost or flow.max_cost_usd
    ws = Workspace(ROOT, run_id, workdir)
    ws.create()
    echo(f"run {run_id} | worktree {ws.root} | branch {ws.branch}\n")
    final: dict = {}
    for update in build_dev_graph(ws, flow).stream(
        {"run_id": run_id, "task": task, "plan": "", "tests_ok": False, "test_output": "", "review": "",
         "approved": False, "iteration": 0, "steps": 0, "notes": {}, "max_iterations": max_iter, "max_cost_usd": max_cost,
         "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []},
        stream_mode="values",
    ):
        final = update
        if final["transcript"]:
            t = final["transcript"][-1]
            extra = f"  {t['text'][:70]!r}" if t["agent"] == "tester" else ""
            echo(f"[{t['step']}] {t['agent']:<12} {t['tokens_in']}→{t['tokens_out']} tokens  US$ {t['cost_usd']:.6f}{extra}")

    out = RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    diff = ws.diff()
    (out / "transcript.json").write_text(json.dumps(final["transcript"], ensure_ascii=False, indent=2))
    (out / "diff.patch").write_text(diff)
    sha = ws.commit(f"leona {run_id}: {task[:60]}") if final["tests_ok"] else ""
    ok = bool(final["tests_ok"] and final["approved"])
    result = {
        "run_id": run_id, "branch": ws.branch, "worktree": str(ws.root), "commit": sha,
        "ok": ok, "flow": flow.name, "tests_ok": bool(final["tests_ok"]), "reviewer_approved": bool(final["approved"]),
        "iterations": final["iteration"], "cost_usd": final["cost_usd"], "cost_by_agent": final["cost_by_agent"],
        "plan": final["plan"], "review": final["review"], "test_output": final["test_output"][-1500:],
        "diff_path": str(out / "diff.patch"), "trace": f"{LANGFUSE_URL} (sessão {run_id})",
        "files_changed": sorted({l[6:] for l in diff.splitlines() if l.startswith("+++ b/")}),
    }
    (out / "resultado.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
