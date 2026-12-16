"""Avaliações sem modelo: runner falso + testes escondidos de verdade."""
from pathlib import Path

from leona_agent import agents, evals


def _case(cid="x"):
    return {"id": cid, "workdir": "proj", "task": "t"}


def _res(tmp, ok=True, tests_ok=True, cost=0.01, it=1):
    wt = tmp / "wt"; (wt / "proj").mkdir(parents=True, exist_ok=True)
    return {"ok": ok, "tests_ok": tests_ok, "worktree": str(wt), "branch": "leona/x", "iterations": it, "cost_usd": cost}


def test_checagem_escondida_passa_e_falha_de_verdade(tmp_path):
    hidden = tmp_path / "hidden" / "x"; hidden.mkdir(parents=True)
    (hidden / "test_x.py").write_text("import sys\nsys.path.insert(0, '.')\nfrom mod import f\ndef test_f():\n    assert f(2) == 4\n")
    wt = tmp_path / "wt"; (wt / "proj").mkdir(parents=True)
    (wt / "proj" / "mod.py").write_text("def f(x):\n    return x * 2\n")
    assert evals.check_hidden(_case(), wt, tmp_path / "hidden")[0] is True
    (wt / "proj" / "mod.py").write_text("def f(x):\n    return x + 1\n")
    assert evals.check_hidden(_case(), wt, tmp_path / "hidden")[0] is False


def test_run_eval_conta_acertos_custo_e_isola_falhas(tmp_path, monkeypatch):
    monkeypatch.setattr(evals, "_cleanup", lambda r: None)
    respostas = {"a": _res(tmp_path, cost=0.02), "b": _res(tmp_path, ok=False, tests_ok=False, cost=0.05, it=4)}

    def runner(task, workdir, **k):
        if task == "boom":
            raise RuntimeError("gateway fora")
        return respostas[task]

    cases = [{"id": "a", "workdir": "proj", "task": "a"}, {"id": "b", "workdir": "proj", "task": "b"}, {"id": "c", "workdir": "proj", "task": "boom"}]
    r = evals.run_eval(cases, label="t", model=None, runner=runner, checker=lambda c, w: (True, "ok"), echo=lambda s: None)
    assert [x["passed"] for x in r["cases"]] == [True, False, False]
    assert "gateway fora" in r["cases"][2]["detail"]
    assert r["summary"]["passed"] == 1 and r["summary"]["total"] == 3 and abs(r["summary"]["cost_usd"] - 0.07) < 1e-9


def test_modelo_forcado_vale_so_durante_a_avaliacao(tmp_path, monkeypatch):
    monkeypatch.setattr(evals, "_cleanup", lambda r: None)
    vistos = []

    def runner(task, workdir, **k):
        vistos.append(agents.load_agent("planner").model)
        return _res(tmp_path)

    evals.run_eval([_case()], label="t", model="gemini-next", runner=runner, checker=lambda c, w: (True, ""), echo=lambda s: None)
    assert vistos == ["gemini-next"] and agents.load_agent("planner").model == "gemini-flash"


def _ev(label, passou, cost=0.01):
    cases = [{"id": i, "passed": p, "cost_usd": cost, "iterations": 1} for i, p in passou.items()]
    return {"label": label, "model": label, "cases": cases, "summary": {"pass_rate": sum(passou.values()) / len(passou), "passed": sum(passou.values()), "total": len(passou), "cost_usd": cost * len(passou), "avg_iterations": 1}}


def test_comparar_detecta_regressao_e_melhora():
    antes, depois = _ev("A", {"x": True, "y": True}), _ev("B", {"x": True, "y": False})
    linhas, regrediu = evals.compare(antes, depois)
    assert regrediu and any("REGREDIU" in l and "y" in l for l in linhas) and "PIOROU" in linhas[-1]
    _, regrediu = evals.compare(_ev("A", {"x": False}), _ev("B", {"x": True}))
    assert not regrediu


def test_casos_do_repo_tem_testes_escondidos():
    for c in evals.load_cases():
        assert any((evals.HIDDEN_DIR / c["id"]).glob("test_*.py")), c["id"]
        assert (Path(evals.ROOT) / c["workdir"]).exists()


def test_testes_escondidos_sao_satisfazeis_por_uma_solucao_correta(tmp_path):
    """Garante que os testes escondidos não têm erro: uma solução de referência tem que passar em todos."""
    ref = Path(__file__).parent / "eval_reference"
    for c in evals.load_cases():
        wt = tmp_path / c["id"]
        (wt / c["workdir"]).mkdir(parents=True)
        for f in ref.glob("*.py"):
            (wt / c["workdir"] / f.name).write_text(f.read_text())
        ok, detail = evals.check_hidden(c, wt)
        assert ok, f"{c['id']}: {detail}"


def test_solucao_errada_reprova_nos_escondidos(tmp_path):
    c = evals.load_cases("slugify")[0]
    wt = tmp_path / "wt"; (wt / c["workdir"]).mkdir(parents=True)
    (wt / c["workdir"] / "slug.py").write_text("def slugify(t):\n    return t.lower()\n")
    assert evals.check_hidden(c, wt)[0] is False
