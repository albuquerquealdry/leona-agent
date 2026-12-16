"""Roteamento do grafo de dev com modelos e worktree falsos."""
from leona_agent import dev
from leona_agent.llm import Reply


class FakeWs:
    workdir = "."
    root = __import__("pathlib").Path(__file__).resolve().parents[1]   # tem README: o guardião do fluxo dev passa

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


def test_fluxo_padrao_e_valido():
    from leona_agent.flow import load_flow
    f = load_flow("dev")
    assert f.start == "planner" and f.steps["tester"]["on_fail"] == "coder"


def test_fluxo_invalido_lista_todos_os_erros():
    import pytest
    from leona_agent.flow import parse_flow
    ruim = "start: x\nsteps:\n  a:\n    type: tests\n    on_pass: nada\n    on_fail: end\n  b:\n    type: plan\n    agent: fantasma\n    next: end\n"
    with pytest.raises(ValueError) as e:
        parse_flow(ruim)
    msg = str(e.value)
    assert "'start'" in msg and "nada" in msg and "fantasma" in msg


def test_fluxo_customizado_sem_reviewer(monkeypatch):
    """Um fluxo só com planner, coder e tester: aprova quando o teste passa, sem chamar o reviewer."""
    from leona_agent.flow import parse_flow
    f = parse_flow("start: p\nsteps:\n  p: {type: plan, agent: planner, next: c}\n  c: {type: code, agent: dev-coder, next: t}\n  t: {type: tests, on_pass: end, on_fail: c}\n")
    seen = []
    monkeypatch.setattr(dev, "ask", lambda a, m, **k: (seen.append(a.name), Reply("plano", 0.01, 1, 1))[1])
    monkeypatch.setattr(dev, "ask_tools", lambda a, m, **k: (seen.append(a.name), Reply("feito", 0.01, 1, 1))[1])
    final = dev.build_dev_graph(FakeWs([(False, "f"), (True, "ok")]), f).invoke({
        "run_id": "t", "task": "x", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False,
        "iteration": 0, "max_iterations": 3, "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []})
    assert final["tests_ok"] and final["iteration"] == 2 and "dev-reviewer" not in seen


# ---- passo genérico `agent` ----
def _state(**over):
    base = {"run_id": "t", "task": "x", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False,
            "iteration": 0, "steps": 0, "notes": {}, "max_iterations": 5, "max_cost_usd": 1.0, "cost_usd": 0.0,
            "cost_by_agent": {}, "transcript": []}
    return {**base, **over}


def test_passo_agent_recebe_contexto_e_guarda_saida(monkeypatch):
    from leona_agent.flow import parse_flow
    f = parse_flow("""start: p
steps:
  p: {type: plan, agent: planner, next: doc}
  doc:
    type: agent
    agent: reviewer
    include: [plan]
    instruction: Escreva a documentação.
    output: docs
    next: fim
  fim:
    type: agent
    agent: planner
    include: [notes.docs]
    next: end
""")
    prompts = {}

    def fake_ask(a, m, **k):
        prompts[a.name + str(len(prompts))] = m
        return Reply("PLANO-X" if a.name == "planner" and not prompts.get("planner0") else "texto", 0.01, 1, 1)

    monkeypatch.setattr(dev, "ask", fake_ask)
    final = dev.build_dev_graph(FakeWs([]), f).invoke(_state())
    assert "docs" in final["notes"]
    assert any("Escreva a documentação." in m and "Plano:" in m for m in prompts.values())
    assert any("docs:" in m for m in prompts.values())
    assert final["steps"] == 3


def test_passo_agent_com_verdict_reprova_e_volta(monkeypatch):
    from leona_agent.flow import parse_flow
    f = parse_flow("""start: sec
steps:
  sec: {type: agent, agent: reviewer, verdict: true, on_approve: end, on_reject: fix}
  fix: {type: agent, agent: planner, include: [review], next: sec}
""")
    answers = iter(["VEREDITO: REPROVADO\n- senha no código", "ajustei", "VEREDITO: APROVADO"])
    monkeypatch.setattr(dev, "ask", lambda a, m, **k: Reply(next(answers), 0.01, 1, 1))
    final = dev.build_dev_graph(FakeWs([]), f).invoke(_state())
    assert final["approved"] and final["steps"] == 3


def test_laco_infinito_e_cortado_pelo_limite_de_passos(monkeypatch):
    """Dois agentes que se reprovam para sempre: sem passar por `code`, só o limite de passos segura."""
    from leona_agent.flow import parse_flow
    f = parse_flow("""limits: {max_steps: 6}
start: a
steps:
  a: {type: agent, agent: reviewer, verdict: true, on_approve: end, on_reject: b}
  b: {type: agent, agent: planner, next: a}
""")
    monkeypatch.setattr(dev, "ask", lambda a, m, **k: Reply("VEREDITO: REPROVADO", 0.0, 1, 1))
    final = dev.build_dev_graph(FakeWs([]), f).invoke(_state())
    assert not final["approved"] and final["steps"] <= 7


def test_include_invalido_e_rejeitado():
    import pytest
    from leona_agent.flow import parse_flow
    with pytest.raises(ValueError) as e:
        parse_flow("start: a\nsteps:\n  a: {type: agent, agent: planner, include: [segredos], next: end}\n")
    assert "segredos" in str(e.value)


def test_ferramenta_nao_permitida_ao_agente_e_negada(monkeypatch):
    from leona_agent.flow import parse_flow
    f = parse_flow("start: a\nsteps:\n  a: {type: code, agent: dev-coder, next: end}\n")
    captured = {}

    def fake_tools(agent, msg, *, tools, call_tool, **k):
        captured["tools"] = sorted(t["function"]["name"] for t in tools)
        return Reply("ok", 0.0, 1, 1)

    monkeypatch.setattr(dev, "ask_tools", fake_tools)
    dev.build_dev_graph(FakeWs([]), f).invoke(_state())
    assert captured["tools"] == ["list_files", "read_file", "run_tests", "write_file"]
