"""O Gerente: cria tarefas no quadro, o time executa respeitando dependências, ele revisa, manda refazer e encerra."""
import pytest

from leona_agent import board, dev
from leona_agent.flow import parse_flow
from leona_agent.llm import Reply

FLOW = parse_flow("""start: g
steps:
  g: {type: manager, agent: gerente, team: [dev-coder, dev-reviewer], max_rounds: 4, max_tasks: 5, next: end}
""")


class Ws:
    workdir, root = ".", "/tmp/x"
    def list_files(self, p="."): return ""
    def diff(self): return ""
    def run_tests(self): return True, "ok"
    def call(self, n, a): return "ok"


def state(**o):
    base = {"run_id": "run-g", "task": "Crie a página de contato", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False,
            "iteration": 0, "steps": 0, "notes": {}, "paused_at": "", "gates_passed": [], "sandbox_ok": True, "sandbox_log": "", "sandbox_url": "",
            "max_iterations": 5, "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []}
    return {**base, **o}


def roteiro(monkeypatch, rodadas):
    """rodadas: lista, uma por rodada do gerente, com as chamadas de ferramenta que ele faz. Devolve o que cada membro recebeu."""
    recebido, rod, respostas = {}, iter(rodadas), {}

    def fake_tools(agent, msg, *, tools, call_tool, **k):
        if agent.name == "gerente":
            respostas.setdefault("gerente", []).append([call_tool(n, a) for n, a in next(rod, [])])
            return Reply("ok", 0.01, 1, 1)
        recebido.setdefault(agent.name, []).append(msg)
        return Reply(f"resultado de {agent.name}", 0.01, 1, 1)

    def fake_ask(agent, msg, **k):
        recebido.setdefault(agent.name, []).append(msg)
        return Reply(f"resultado de {agent.name}", 0.01, 1, 1)

    monkeypatch.setattr(dev, "ask_tools", fake_tools)
    monkeypatch.setattr(dev, "ask", fake_ask)
    return recebido, respostas


def test_gerente_distribui_respeita_dependencia_revisa_refaz_e_encerra(monkeypatch):
    recebido, resp = roteiro(monkeypatch, [
        [("create_task", {"title": "Fazer a página", "description": "HTML do contato", "assignee": "dev-coder"}),
         ("create_task", {"title": "Revisar a página", "description": "conferir acessibilidade", "assignee": "dev-reviewer", "depends_on": [1]})],
        [("review_task", {"num": 1, "decision": "redo", "feedback": "falta o campo de e-mail"})],
        [("review_task", {"num": 1, "decision": "accept"})],
        [("review_task", {"num": 2, "decision": "accept"}), ("finish", {"summary": "Página de contato pronta e revisada."})],
    ])
    r = dev.build_dev_graph(Ws(), FLOW).invoke(state())
    tasks = {t["num"]: t for t in board.tasks("run-g")}
    assert {n: t["status"] for n, t in tasks.items()} == {1: "done", 2: "done"}
    assert r["notes"]["g"] == "Página de contato pronta e revisada." and r["notes"]["gerente_finalizou"] == "1"
    assert len(recebido["dev-coder"]) == 2 and "falta o campo de e-mail" in recebido["dev-coder"][1], "o pedido de refazer chega ao membro"
    assert len(recebido["dev-reviewer"]) == 1 and "resultado de dev-coder" in recebido["dev-reviewer"][0], "a dependência entrega o resultado da #1"
    assert [t["agent"] for t in r["transcript"]][:2] == ["gerente", "dev-coder"] and r["iteration"] == 1


def test_tarefa_com_dependencia_so_comeca_depois(monkeypatch):
    recebido, _ = roteiro(monkeypatch, [[("create_task", {"title": "A", "description": "a", "assignee": "dev-coder"}),
                                          ("create_task", {"title": "B", "description": "b", "assignee": "dev-reviewer", "depends_on": [1]})]])
    dev.build_dev_graph(Ws(), FLOW).invoke(state())
    assert "dev-reviewer" not in recebido, "B depende de A, e A ainda não foi aceita"
    assert board.get("run-g", 2)["status"] == "todo"


def test_membro_fora_do_time_e_limite_de_tarefas(monkeypatch):
    _, resp = roteiro(monkeypatch, [[("create_task", {"title": "x", "description": "x", "assignee": "intruso"})] +
                                    [("create_task", {"title": f"t{i}", "description": "d", "assignee": "dev-coder"}) for i in range(6)]])
    dev.build_dev_graph(Ws(), FLOW).invoke(state())
    r1 = resp["gerente"][0]
    assert "não está no time" in r1[0] and sum("criada" in x for x in r1) == 5 and "limite" in r1[-1]


def test_refazer_demais_bloqueia_a_tarefa(monkeypatch):
    redo = [("review_task", {"num": 1, "decision": "redo", "feedback": "ainda não"})]
    roteiro(monkeypatch, [[("create_task", {"title": "A", "description": "a", "assignee": "dev-coder"})], redo, redo, redo])
    dev.build_dev_graph(Ws(), FLOW).invoke(state())
    t = board.get("run-g", 1)
    assert t["status"] == "blocked" and t["attempts"] == 3


def test_gerente_que_nao_finaliza_fica_marcado(monkeypatch):
    roteiro(monkeypatch, [[], [], [], []])
    r = dev.build_dev_graph(Ws(), FLOW).invoke(state())
    assert r["notes"]["gerente_finalizou"] == "" and "não finalizou" in r["notes"]["g"]


def test_revisar_tarefa_que_nao_esta_em_revisao_e_recusado(monkeypatch):
    _, resp = roteiro(monkeypatch, [[("create_task", {"title": "A", "description": "a", "assignee": "dev-coder"}),
                                     ("review_task", {"num": 1, "decision": "accept"}), ("review_task", {"num": 9, "decision": "accept"})]])
    dev.build_dev_graph(Ws(), FLOW).invoke(state())
    assert "não está em revisão" in resp["gerente"][0][1] and "não existe" in resp["gerente"][0][2]


@pytest.mark.parametrize("yaml_ruim,trecho", [
    ("start: g\nsteps:\n  g: {type: manager, agent: gerente, next: end}\n", "precisa de um time"),
    ("start: g\nsteps:\n  g: {type: manager, agent: gerente, team: [fantasma], next: end}\n", "fantasma"),
    ("start: g\nsteps:\n  g: {type: manager, agent: gerente, team: [gerente], next: end}\n", "próprio time"),
])
def test_validacao_do_passo_gerente(yaml_ruim, trecho):
    with pytest.raises(ValueError) as e:
        parse_flow(yaml_ruim)
    assert trecho in str(e.value)
