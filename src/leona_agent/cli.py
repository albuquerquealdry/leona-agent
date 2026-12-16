"""Uso:
  uv run leona run "tarefa"                       # Coder <-> Reviewer só com texto
  uv run leona dev  "tarefa" --workdir examples/x  # Planner, Coder, Tester e Reviewer num worktree git
"""
import argparse
import json
import secrets
import sys
from datetime import datetime

from .config import LANGFUSE_URL, ROOT, RUNS_DIR
from .dev import build_dev_graph
from .graph import build_graph
from .workspace import Workspace


def run(task: str, max_iter: int, max_cost: float) -> int:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
    print(f"run {run_id} | máx {max_iter} iterações | teto US$ {max_cost}\n")
    final = {}
    for update in build_graph().stream(
        {"run_id": run_id, "task": task, "code": "", "review": "", "approved": False, "iteration": 0,
         "max_iterations": max_iter, "max_cost_usd": max_cost, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []},
        stream_mode="values",
    ):
        final = update
        if final["transcript"]:
            t = final["transcript"][-1]
            print(f"[{t['step']}] {t['agent']:<9} {t['tokens_in']}→{t['tokens_out']} tokens  US$ {t['cost_usd']:.6f}")

    out = RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "resultado.py").write_text(final["code"] + "\n")
    (out / "transcript.json").write_text(json.dumps(final["transcript"], ensure_ascii=False, indent=2))
    status = "APROVADO" if final["approved"] else "NÃO APROVADO (limite atingido)"
    print(f"\n{status} em {final['iteration']} iteração(ões) | custo total US$ {final['cost_usd']:.6f}")
    for name, cost in final["cost_by_agent"].items():
        print(f"  {name:<9} US$ {cost:.6f}")
    print(f"\ncódigo:     {out / 'resultado.py'}")
    print(f"conversa:   {out / 'transcript.json'}")
    print(f"trace:      {LANGFUSE_URL}  (sessão {run_id})")
    return 0 if final["approved"] else 1


def dev(task: str, workdir: str, max_iter: int, max_cost: float) -> int:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
    ws = Workspace(ROOT, run_id, workdir)
    ws.create()
    print(f"run {run_id} | worktree {ws.root} | branch {ws.branch}\n")
    final = {}
    for update in build_dev_graph(ws).stream(
        {"run_id": run_id, "task": task, "plan": "", "tests_ok": False, "test_output": "", "review": "",
         "approved": False, "iteration": 0, "max_iterations": max_iter, "max_cost_usd": max_cost,
         "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []},
        stream_mode="values",
    ):
        final = update
        if final["transcript"]:
            t = final["transcript"][-1]
            extra = f"  {t['text'][:70]!r}" if t["agent"] == "tester" else ""
            print(f"[{t['step']}] {t['agent']:<12} {t['tokens_in']}→{t['tokens_out']} tokens  US$ {t['cost_usd']:.6f}{extra}")

    out = RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "transcript.json").write_text(json.dumps(final["transcript"], ensure_ascii=False, indent=2))
    (out / "diff.patch").write_text(ws.diff())
    sha = ws.commit(f"leona {run_id}: {task[:60]}") if final["tests_ok"] else ""
    ok = final["tests_ok"] and final["approved"]
    status = "APROVADO" if ok else ("TESTES PASSAM, REVIEWER NÃO APROVOU" if final["tests_ok"] else "TESTES FALHANDO (limite atingido)")
    print(f"\n{status} em {final['iteration']} iteração(ões) | custo total US$ {final['cost_usd']:.6f}")
    for name, cost in final["cost_by_agent"].items():
        print(f"  {name:<12} US$ {cost:.6f}")
    print(f"\nbranch:   {ws.branch}" + (f" (commit {sha})" if sha else " (sem commit)"))
    print(f"diff:     {out / 'diff.patch'}")
    print(f"conversa: {out / 'transcript.json'}")
    print(f"trace:    {LANGFUSE_URL}  (sessão {run_id})")
    print(f"descartar: git worktree remove --force {ws.root} && git branch -D {ws.branch}")
    return 0 if ok else 1


def main() -> None:
    p = argparse.ArgumentParser(prog="leona")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="roda o grafo Coder <-> Reviewer")
    r.add_argument("task")
    r.add_argument("--max-iter", type=int, default=3)
    r.add_argument("--max-cost", type=float, default=0.20)
    d = sub.add_parser("dev", help="Planner, Coder, Tester e Reviewer num worktree git")
    d.add_argument("task")
    d.add_argument("--workdir", default=".", help="pasta do projeto dentro do repo (onde rodam os testes)")
    d.add_argument("--max-iter", type=int, default=4)
    d.add_argument("--max-cost", type=float, default=0.30)
    args = p.parse_args()
    if args.cmd == "dev":
        sys.exit(dev(args.task, args.workdir, args.max_iter, args.max_cost))
    sys.exit(run(args.task, args.max_iter, args.max_cost))
