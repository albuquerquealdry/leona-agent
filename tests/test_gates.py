"""Pontos de aprovação (pausar e retomar) e passo sandbox, com modelos e Docker falsos."""
from leona_agent import dev
from leona_agent.flow import parse_flow
from leona_agent.llm import Reply

FLOW = parse_flow("""start: p
steps:
  p: {type: plan, agent: planner, next: c}
  c: {type: code, agent: dev-coder, next: t}
  t: {type: tests, on_pass: s, on_fail: c}
  s: {type: sandbox, on_pass: r, on_fail: c}
  r: {type: review, agent: dev-reviewer, on_approve: end, on_reject: c}
""")


class Ws:
    workdir, root = ".", "/tmp/x"
    def list_files(self, p="."): return ""
    def diff(self): return "diff"
    def __init__(self, tests=((True, "ok"),) * 9): self.t = iter(tests)
    def run_tests(self): return next(self.t)


def state(**o):
    base = {"run_id": "t", "task": "x", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False, "iteration": 0, "steps": 0,
            "notes": {}, "paused_at": "", "gates_passed": [], "sandbox_ok": True, "sandbox_log": "", "sandbox_url": "", "max_iterations": 5,
            "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []}
    return {**base, **o}


def fakes(monkeypatch, msgs):
    def ask(a, m, **k):
        return Reply("plano" if a.name == "planner" else "VEREDITO: APROVADO", 0.01, 1, 1)
    monkeypatch.setattr(dev, "ask", ask)
    monkeypatch.setattr(dev, "ask_tools", lambda a, m, **k: (msgs.append(m), Reply("feito", 0.01, 1, 1))[1])


def test_gate_do_plano_pausa_antes_do_coder_e_so_uma_vez(monkeypatch):
    msgs = []; fakes(monkeypatch, msgs)
    up = lambda root: (True, "app no ar", "http://localhost:8100")
    pause = set(dev.gate_steps(FLOW, {"plan": True}))
    assert pause == {"c"}
    # 1ª rodada: planeja e PARA antes do coder
    r1 = dev.build_dev_graph(Ws(), FLOW, pause_before=pause, sandbox_up=up).invoke(state())
    assert r1["paused_at"] == "c" and r1["plan"] == "plano" and msgs == []
    # retomada: você aprovou. Começa no coder; se o laço voltar ao coder, NÃO pausa de novo
    st = {**r1, "paused_at": "", "gates_passed": ["c"]}
    r2 = dev.build_dev_graph(Ws(tests=[(False, "falhou"), (True, "ok")]), FLOW, start="c", pause_before=pause, sandbox_up=up).invoke(st)
    assert r2["paused_at"] == "" and r2["approved"] and r2["sandbox_url"] == "http://localhost:8100" and len(msgs) == 2


def test_gate_do_sandbox_pausa_antes_de_subir_o_container(monkeypatch):
    fakes(monkeypatch, [])
    chamadas = []
    pause = set(dev.gate_steps(FLOW, {"sandbox": True}))
    assert pause == {"s"}
    r = dev.build_dev_graph(Ws(), FLOW, pause_before=pause, sandbox_up=lambda root: (chamadas.append(1), (True, "x", "u"))[1]).invoke(state(plan="p"))
    assert r["paused_at"] == "s" and r["tests_ok"] and chamadas == [], "os testes rodaram, mas o container NÃO subiu sem aprovação"


def test_sandbox_que_falha_devolve_o_log_ao_coder(monkeypatch):
    msgs = []; fakes(monkeypatch, msgs)
    resultados = iter([(False, "docker build falhou: pacote x não existe", None), (True, "app no ar", "http://localhost:8101")])
    r = dev.build_dev_graph(Ws(), FLOW, sandbox_up=lambda root: next(resultados)).invoke(state(plan="p"))
    assert r["sandbox_ok"] and r["approved"] and len(msgs) == 2
    assert "SANDBOX (Docker) falhou" in msgs[1] and "pacote x não existe" in msgs[1] and "SANDBOX" not in msgs[0]


def test_sandbox_sem_ambiente_falha_com_mensagem_clara(monkeypatch):
    fakes(monkeypatch, [])
    r = dev.build_dev_graph(Ws(), FLOW, sandbox_up=None).invoke(state(plan="p", max_iterations=1))
    assert not r["sandbox_ok"] and "não pertence a um projeto" in r["sandbox_log"]


def test_sem_gates_nada_e_pausado():
    assert dev.gate_steps(FLOW, {}) == {} and dev.gate_steps(FLOW, {"deliver": True}) == {}
