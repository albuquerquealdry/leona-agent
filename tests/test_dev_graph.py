"""Roteamento do grafo de dev com modelos e worktree falsos."""
from leona_agent import dev
from leona_agent.llm import Reply


class FakeWs:
    workdir = "."

    def __init__(self, test_results):
        self.results = iter(test_results)

    def list_files(self, path="."):
        return "a.py"

    def call(self, name, args):
        return "ok"

    def run_tests(self):
        return next(self.results)

    def diff(self):
        return "diff"


def _run(monkeypatch, tests, verdicts, max_iter=3):
    verdicts = iter(verdicts)
    seen = []
    monkeypatch.setattr(dev, "ask", lambda a, m, **k: (seen.append(a.name), Reply(
        "plano" if a.name == "planner" else next(verdicts), 0.01, 1, 1))[1])
    monkeypatch.setattr(dev, "ask_tools", lambda a, m, **k: (seen.append(("coder", m)), Reply("feito", 0.01, 1, 1))[1])
    final = dev.build_dev_graph(FakeWs(tests)).invoke({
        "run_id": "t", "task": "x", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False,
        "iteration": 0, "max_iterations": max_iter, "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []})
    return final, seen


def test_testes_passam_e_reviewer_aprova(monkeypatch):
    final, _ = _run(monkeypatch, [(True, "1 passed")], ["VEREDITO: APROVADO"])
    assert final["approved"] and final["iteration"] == 1


def test_teste_falha_volta_ao_coder_com_a_saida(monkeypatch):
    final, seen = _run(monkeypatch, [(False, "FAILED x"), (True, "1 passed")], ["VEREDITO: APROVADO"])
    coder_msgs = [s[1] for s in seen if isinstance(s, tuple)]
    assert final["iteration"] == 2 and "FAILED x" in coder_msgs[1]


def test_reviewer_nao_e_chamado_enquanto_teste_falha(monkeypatch):
    final, seen = _run(monkeypatch, [(False, "f")] * 3, [], max_iter=3)
    assert "dev-reviewer" not in seen and not final["tests_ok"] and final["iteration"] == 3


def test_reviewer_reprova_e_coder_recebe_o_parecer(monkeypatch):
    final, seen = _run(monkeypatch, [(True, "ok"), (True, "ok")], ["VEREDITO: REPROVADO\n- falta borda", "VEREDITO: APROVADO"])
    coder_msgs = [s[1] for s in seen if isinstance(s, tuple)]
    assert final["approved"] and "falta borda" in coder_msgs[1]
