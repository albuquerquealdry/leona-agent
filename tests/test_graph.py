"""Testa o roteamento do grafo sem chamar modelo nenhum (a função `ask` é trocada por uma falsa)."""
from leona_agent import graph
from leona_agent.llm import Reply


def _run(monkeypatch, reviewer_verdicts, max_iter=3, max_cost=1.0, cost=0.01):
    verdicts = iter(reviewer_verdicts)
    calls = []

    def fake_ask(agent, message, *, run_id, step, spent_by_agent=0.0):
        calls.append((agent.name, step))
        if agent.name == "coder":
            return Reply(f"```python\nversao = {step}\n```", cost, 10, 10)
        return Reply(next(verdicts), cost, 10, 10)

    monkeypatch.setattr(graph, "ask", fake_ask)
    final = graph.build_graph().invoke({
        "run_id": "t", "task": "x", "code": "", "review": "", "approved": False, "iteration": 0,
        "max_iterations": max_iter, "max_cost_usd": max_cost, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": [],
    })
    return final, calls


def test_aprova_de_primeira(monkeypatch):
    final, calls = _run(monkeypatch, ["VEREDITO: APROVADO\n- ok"])
    assert final["approved"] and final["iteration"] == 1
    assert calls == [("coder", 1), ("reviewer", 1)]


def test_reprova_e_corrige(monkeypatch):
    final, calls = _run(monkeypatch, ["VEREDITO: REPROVADO\n- falta borda", "VEREDITO: APROVADO"])
    assert final["approved"] and final["iteration"] == 2
    assert final["code"] == "versao = 2"
    assert calls == [("coder", 1), ("reviewer", 1), ("coder", 2), ("reviewer", 2)]
    assert abs(final["cost_by_agent"]["coder"] - 0.02) < 1e-9


def test_para_no_limite_de_iteracoes(monkeypatch):
    final, _ = _run(monkeypatch, ["VEREDITO: REPROVADO"] * 5, max_iter=2)
    assert not final["approved"] and final["iteration"] == 2


def test_para_no_teto_de_custo(monkeypatch):
    final, _ = _run(monkeypatch, ["VEREDITO: REPROVADO"] * 5, max_iter=10, max_cost=0.03, cost=0.01)
    assert not final["approved"] and final["cost_usd"] >= 0.03 and final["iteration"] < 10
