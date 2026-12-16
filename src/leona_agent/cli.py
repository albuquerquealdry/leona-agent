"""Uso:
  uv run leona run "tarefa"                       # Coder <-> Reviewer só com texto
  uv run leona dev  "tarefa" --workdir examples/x  # Planner, Coder, Tester e Reviewer num worktree git
"""
import argparse
import json
import secrets
import subprocess
import sys
from datetime import datetime

from .config import LANGFUSE_URL, ROOT, RUNS_DIR
from . import actions, github
from .graph import build_graph
from .queue import Queue
from .runner import run_dev
from .worker import intake_issues, process_one, serve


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


def dev(task: str, workdir: str, max_iter: int, max_cost: float, flow: str = "dev") -> int:
    res = run_dev(task, workdir, max_iter, max_cost, flow_name=flow)
    ok = res["ok"]
    status = "APROVADO" if ok else ("TESTES PASSAM, REVIEWER NÃO APROVOU" if res["tests_ok"] else "TESTES FALHANDO (limite atingido)")
    print(f"\n{status} em {res['iterations']} iteração(ões) | custo total US$ {res['cost_usd']:.6f}")
    for name, cost in res["cost_by_agent"].items():
        print(f"  {name:<12} US$ {cost:.6f}")
    print(f"\nbranch:   {res['branch']}" + (f" (commit {res['commit']})" if res["commit"] else " (sem commit)"))
    print(f"diff:     {res['diff_path']}")
    print(f"trace:    {res['trace']}")
    print(f"descartar: git worktree remove --force {res['worktree']} && git branch -D {res['branch']}")
    return 0 if ok else 1


def _show(row) -> None:
    print(f"#{row['id']:<3} {row['status']:<18} {row['source']:<10} US$ {row['cost_usd']:.4f}  {row['task'].splitlines()[0][:60]}")


def jobs_cmd(args) -> int:
    q = Queue()
    if args.job_id:
        row = q.get(args.job_id)
        _show(row)
        s = json.loads(row["summary"]) if row["summary"] else None
        if row["error"]:
            print(f"  erro: {row['error']}")
        if s:
            print(f"  branch: {s['branch']} | arquivos: {', '.join(s['files_changed'])}\n  testes: {'ok' if s['tests_ok'] else 'falhando'} | reviewer: {'aprovou' if s['reviewer_approved'] else 'não aprovou'}\n  diff: {s['diff_path']}")
        if row["pr_url"]:
            print(f"  PR: {row['pr_url']}")
        return 0
    for row in q.list(args.status):
        _show(row)
    return 0


def approve_cmd(job_id: int) -> int:
    try:
        r = actions.approve(Queue(), job_id)
    except (ValueError, RuntimeError) as e:
        print(e); return 1
    print(r["msg"]); return 0


def reject_cmd(job_id: int) -> int:
    try:
        print(actions.reject(Queue(), job_id)["msg"]); return 0
    except ValueError as e:
        print(e); return 1


def project_cmd(args) -> int:
    from . import projects
    if args.action == "list":
        for p in projects.list_projects():
            print(f"{p.name:<20} nível {p.level} ({projects.LEVEL_LABEL[p.level]})  porta {p.port}  {len(p.requirements)} requisito(s)  {p.path}")
        return 0
    if args.action == "show":
        print(json.dumps(projects.load_project(args.name).as_dict(), ensure_ascii=False, indent=2)); return 0
    reqs = [{"text": t.split("::")[0].strip(), "accept": (t.split("::") + [""])[1].strip()} for t in (args.req or [])]
    p = projects.create_project(args.name, args.desc or "", reqs, level=args.level)
    print(f"projeto {p.name} criado em {p.path} (porta {p.port}, nível {p.level})"); return 0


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
    d.add_argument("--flow", default="dev", help="fluxo em flows/")
    d.add_argument("--max-iter", type=int, default=None, help="padrão: limite do fluxo")
    d.add_argument("--max-cost", type=float, default=None, help="padrão: limite do fluxo")
    a = sub.add_parser("add", help="põe uma tarefa na fila")
    a.add_argument("task")
    a.add_argument("--workdir", default=".")
    a.add_argument("--flow", default="dev")
    a.add_argument("--project", help="projeto cadastrado (usa o repositório, os requisitos e a autonomia dele)")
    j = sub.add_parser("jobs", help="lista os jobs (ou detalha um)")
    j.add_argument("job_id", type=int, nargs="?")
    j.add_argument("--status", choices=["queued", "running", "awaiting_approval", "failed", "rejected", "pr_open"])
    w = sub.add_parser("serve", help="worker: busca issues e executa a fila em segundo plano")
    w.add_argument("--interval", type=int, default=30)
    w.add_argument("--once", action="store_true", help="processa a fila uma vez e sai")
    sub.add_parser("approve", help="aprova: envia a branch e abre o PR").add_argument("job_id", type=int)
    rp = sub.add_parser("reply", help="responde ao gatinho: ajusta o plano, pede mudança ou manda o próximo pedido")
    rp.add_argument("job_id", type=int)
    rp.add_argument("text")
    sub.add_parser("retry", help="tenta de novo um job que falhou").add_argument("job_id", type=int)
    sub.add_parser("reject", help="descarta o job, o worktree e a branch").add_argument("job_id", type=int)
    pn = sub.add_parser("panel", help="painel local: jobs, custo, agentes e fluxo")
    pn.add_argument("--port", type=int, default=8088)
    ev = sub.add_parser("eval", help="avalia os agentes com casos fixos e testes escondidos")
    ev.add_argument("action", choices=["run", "compare"])
    ev.add_argument("refs", nargs="*", help="run: nada; compare: duas avaliações (arquivo ou parte do nome)")
    ev.add_argument("--label", default="base")
    ev.add_argument("--model", help="força este modelo em todos os agentes (precisa existir no gateway)")
    ev.add_argument("--case", help="roda só um caso")
    ev.add_argument("--flow", default="dev")
    ev.add_argument("--keep", action="store_true", help="não apaga os worktrees dos casos")
    pr = sub.add_parser("project", help="projetos: repositório próprio, requisitos e autonomia")
    pr.add_argument("action", choices=["create", "list", "show"])
    pr.add_argument("name", nargs="?")
    pr.add_argument("--desc")
    pr.add_argument("--level", type=int, default=1, choices=[0, 1, 2, 3])
    pr.add_argument("--req", action="append", help="requisito; use 'texto :: critério de aceite' (pode repetir)")
    k = sub.add_parser("keys", help="chaves virtuais por agente (budget diário no gateway)")
    k.add_argument("action", choices=["sync"])
    f = sub.add_parser("flow", help="valida um fluxo em flows/")
    f.add_argument("action", choices=["check"])
    f.add_argument("name", nargs="?", default="dev")
    args = p.parse_args()
    if args.cmd == "panel":
        from .panel import serve_panel
        serve_panel(args.port)
        sys.exit(0)
    if args.cmd == "eval":
        from . import evals
        if args.action == "compare":
            if len(args.refs) != 2:
                print("use: leona eval compare <antes> <depois>"); sys.exit(2)
            lines, regressed = evals.compare(evals.load_result(args.refs[0]), evals.load_result(args.refs[1]))
            print("\n".join(lines)); sys.exit(1 if regressed else 0)
        cases = evals.load_cases(args.case)
        print(f"avaliação '{args.label}' | modelo: {args.model or 'o de cada agente'} | fluxo {args.flow} | {len(cases)} caso(s)")
        result = evals.run_eval(cases, label=args.label, model=args.model, flow=args.flow, keep=args.keep)
        sm = result["summary"]
        print(f"\nacerto {sm['passed']}/{sm['total']} | custo total US$ {sm['cost_usd']:.4f} | iterações médias {sm['avg_iterations']:.1f}\nsalvo em {evals.save(result)}")
        sys.exit(0 if sm["passed"] == sm["total"] else 1)
    if args.cmd == "project":
        sys.exit(project_cmd(args))
    if args.cmd == "keys":
        from .keys import sync_all
        for name, what in sync_all().items():
            print(f"  {name:<14} {what}")
        sys.exit(0)
    if args.cmd == "flow":
        from .flow import load_flow
        fl = load_flow(args.name)
        print(f"fluxo '{fl.name}' ok: {' -> '.join(fl.steps)} | limites {fl.max_iterations} iterações, US$ {fl.max_cost_usd}")
        sys.exit(0)
    if args.cmd == "add":
        print(f"job {Queue().add(args.task, args.workdir, flow=args.flow, project=args.project)} na fila")
        sys.exit(0)
    if args.cmd == "jobs":
        sys.exit(jobs_cmd(args))
    if args.cmd == "serve":
        serve(Queue(), args.interval, args.once)
        sys.exit(0)
    if args.cmd in ("reply", "retry"):
        try:
            r = actions.reply(Queue(), args.job_id, args.text) if args.cmd == "reply" else actions.retry(Queue(), args.job_id)
        except ValueError as e:
            print(e); sys.exit(1)
        print(r["msg"]); sys.exit(0)
    if args.cmd == "approve":
        sys.exit(approve_cmd(args.job_id))
    if args.cmd == "reject":
        sys.exit(reject_cmd(args.job_id))
    if args.cmd == "dev":
        sys.exit(dev(args.task, args.workdir, args.max_iter, args.max_cost, args.flow))
    sys.exit(run(args.task, args.max_iter, args.max_cost))
