"""Avaliações: roda casos fixos no fluxo, confere com testes escondidos e compara execuções (modelo A vs B)."""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import yaml

from . import agents
from .config import ROOT, RUNS_DIR

CASES_FILE = ROOT / "evals" / "cases.yaml"
HIDDEN_DIR = ROOT / "evals" / "hidden"
OUT_DIR = RUNS_DIR / "evals"


def load_cases(only: str | None = None) -> list[dict]:
    cases = yaml.safe_load(CASES_FILE.read_text())
    if only:
        cases = [c for c in cases if c["id"] == only]
        if not cases:
            raise ValueError(f"caso {only!r} não existe em evals/cases.yaml")
    return cases


def check_hidden(case: dict, worktree: Path, hidden_root: Path = HIDDEN_DIR) -> tuple[bool, str]:
    """Copia os testes escondidos para dentro do worktree (só agora, depois de o agente terminar) e roda."""
    src = hidden_root / case["id"]
    dest = worktree / case["workdir"] / "_hidden"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "_hidden"], cwd=worktree / case["workdir"],
                           env=env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    return r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout + r.stderr).strip() else ""


def _cleanup(res: dict) -> None:
    subprocess.run(["git", "worktree", "remove", "--force", res["worktree"]], cwd=ROOT, capture_output=True)
    subprocess.run(["git", "branch", "-D", res["branch"]], cwd=ROOT, capture_output=True)


def run_eval(cases: list[dict], *, label: str, model: str | None, flow: str = "dev", runner: Callable | None = None,
             checker: Callable = check_hidden, echo: Callable[[str], None] = print, keep: bool = False) -> dict:
    from .runner import run_dev
    runner = runner or run_dev
    agents.set_model_override(model)
    rows = []
    try:
        for c in cases:
            t0 = time.time()
            try:
                res = runner(c["task"], c["workdir"], flow_name=flow, echo=lambda s: None)
                flow_ok = bool(res["ok"])
                check_ok, detail = checker(c, Path(res["worktree"])) if res.get("tests_ok") else (False, "testes próprios não passaram")
                row = {"id": c["id"], "flow_ok": flow_ok, "check_ok": check_ok, "passed": flow_ok and check_ok, "iterations": res["iterations"],
                       "cost_usd": res["cost_usd"], "seconds": round(time.time() - t0, 1), "detail": detail}
                if not keep:
                    _cleanup(res)
            except Exception as e:  # noqa: BLE001 - um caso quebrado não derruba a avaliação inteira
                row = {"id": c["id"], "flow_ok": False, "check_ok": False, "passed": False, "iterations": 0, "cost_usd": 0.0,
                       "seconds": round(time.time() - t0, 1), "detail": f"{type(e).__name__}: {e}"}
            rows.append(row)
            echo(f"  {'ok  ' if row['passed'] else 'FALHA'} {row['id']:<10} iter {row['iterations']}  US$ {row['cost_usd']:.4f}  {row['seconds']}s  {row['detail'][:60]}")
    finally:
        agents.set_model_override(None)
    n = len(rows) or 1
    return {"label": label, "model": model or "(o de cada agente)", "flow": flow, "date": datetime.now().isoformat(timespec="seconds"), "cases": rows,
            "summary": {"pass_rate": sum(r["passed"] for r in rows) / n, "passed": sum(r["passed"] for r in rows), "total": len(rows),
                        "cost_usd": sum(r["cost_usd"] for r in rows), "avg_iterations": sum(r["iterations"] for r in rows) / n}}


def save(result: dict) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{result['label']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return path


def load_result(ref: str) -> dict:
    p = Path(ref)
    if not p.exists():
        matches = sorted(OUT_DIR.glob(f"*{ref}*.json"))
        if not matches:
            raise FileNotFoundError(f"nenhuma avaliação encontrada para {ref!r}")
        p = matches[-1]
    return json.loads(p.read_text())


def compare(a: dict, b: dict) -> tuple[list[str], bool]:
    """Linhas de relatório e se B regrediu em relação a A (algum caso passou a falhar ou a taxa de acerto caiu)."""
    by_a = {r["id"]: r for r in a["cases"]}
    lines, regressed = [f"{a['label']} ({a['model']})  ->  {b['label']} ({b['model']})", ""], False
    for r in b["cases"]:
        before = by_a.get(r["id"])
        if before is None:
            lines.append(f"  novo     {r['id']}"); continue
        if before["passed"] and not r["passed"]:
            verdict, regressed = "REGREDIU", True
        elif not before["passed"] and r["passed"]:
            verdict = "melhorou"
        else:
            verdict = "igual"
        lines.append(f"  {verdict:<9}{r['id']:<10} custo {before['cost_usd']:.4f} -> {r['cost_usd']:.4f}   iter {before['iterations']} -> {r['iterations']}")
    sa, sb = a["summary"], b["summary"]
    if sb["pass_rate"] < sa["pass_rate"]:
        regressed = True
    lines += ["", f"  acerto {sa['passed']}/{sa['total']} -> {sb['passed']}/{sb['total']}   custo total US$ {sa['cost_usd']:.4f} -> US$ {sb['cost_usd']:.4f}",
              "  RESULTADO: " + ("PIOROU, não troque de modelo" if regressed else "sem regressão")]
    return lines, regressed
