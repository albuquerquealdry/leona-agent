"""Time do projeto: validação, áreas como trava, motor OpenHands e o gerente distribuindo pelo time do projeto."""
import pytest

from leona_agent import board, dev, harness, projects, team
from leona_agent.flow import parse_flow
from leona_agent.llm import Reply


# ---------- validação ----------

def test_normaliza_time_valido_e_area_em_texto():
    t = team.normalize([{"papel": "front", "agente": "gato-front", "area": "web/**, ./static/**", "motor": "openhands"},
                        {"agente": "gato-back", "area": ["app/**"], "motor": "nativo"}])
    assert t[0] == {"papel": "front", "agente": "gato-front", "area": ["web/**", "static/**"], "motor": "openhands"}
    assert t[1]["papel"] == "gato-back", "sem papel, usa o nome do gatinho"


@pytest.mark.parametrize("membros, erro", [
    ([{"agente": "nao-existe"}], "não existe"),
    ([{"agente": "gato-front"}, {"agente": "gato-front"}], "duas vezes"),
    ([{"agente": "gerente"}], "gerente"),
    ([{"agente": "gato-front", "motor": "foguete"}], "motor"),
    ([{"agente": "gato-front", "area": ["../fora/**"]}], "relativo"),
    ([{"agente": "gato-front", "area": ["/etc/**"]}], "relativo"),
])
def test_time_invalido_explica(membros, erro):
    with pytest.raises(ValueError) as e:
        team.normalize(membros)
    assert erro in str(e.value)


# ---------- área ----------

@pytest.mark.parametrize("path, area, ok", [
    ("web/index.html", ["web/**"], True),
    ("web/css/a.css", ["web/**"], True),
    ("app/main.py", ["web/**"], False),
    ("webby/x.js", ["web/**"], False),
    ("Dockerfile", ["app/**", "Dockerfile"], True),
    ("README.md", ["*.md"], True),
    ("docs/a.md", ["*.md"], False),
    ("docs/a.md", ["**/*.md"], True),
    ("web/a.html", ["web"], True),
    ("qualquer/coisa.py", [], True),
])
def test_area(path, area, ok):
    assert team.in_area(path, area) is ok


def test_enforce_desfaz_o_que_saiu_da_area(tmp_path):
    (tmp_path / "web").mkdir(); (tmp_path / "app").mkdir()
    (tmp_path / "web/index.html").write_text("velho")
    (tmp_path / "app/main.py").write_text("print('back')")
    antes = team.snapshot(tmp_path)
    (tmp_path / "web/index.html").write_text("novo")          # dentro: fica
    (tmp_path / "web/novo.js").write_text("x")                # dentro, novo: fica
    (tmp_path / "app/main.py").write_text("estragado")        # fora: volta
    (tmp_path / "app/intruso.py").write_text("x")             # fora, novo: some
    dentro, desfeitos = team.enforce(tmp_path, antes, ["web/**"])
    assert dentro == ["web/index.html", "web/novo.js"] and desfeitos == ["app/intruso.py", "app/main.py"]
    assert (tmp_path / "app/main.py").read_text() == "print('back')" and not (tmp_path / "app/intruso.py").exists()
    assert (tmp_path / "web/index.html").read_text() == "novo"


# ---------- projeto ----------

def test_projeto_com_time_usa_fluxo_do_time(tmp_path, monkeypatch):
    monkeypatch.setenv("LEONA_PROJECTS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path / "cad")
    p = projects.create_project("loja", "loja", team=[{"papel": "front", "agente": "gato-front", "area": ["web/**"]}])
    assert p.flow == "projeto-time" and p.team[0]["motor"] == "openhands", "motor padrão de quem codifica é o OpenHands"
    p = projects.update_project("loja", team=[])
    assert p.flow == "projeto" and p.team == []
    with pytest.raises(ValueError):
        projects.update_project("loja", team=[{"agente": "fantasma"}])


# ---------- gerente com o time do projeto ----------

FLOW = parse_flow("start: g\nsteps:\n  g: {type: manager, agent: gerente, team: projeto, max_rounds: 3, max_tasks: 5, next: end}\n")
TEAM = [{"papel": "front", "agente": "gato-front", "area": ["web/**"], "motor": "openhands"},
        {"papel": "back", "agente": "gato-back", "area": ["app/**"], "motor": "nativo"}]


def state(**o):
    base = {"run_id": "run-team", "task": "Página de contato com API", "plan": "1. API 2. página", "tests_ok": False, "test_output": "", "review": "",
            "approved": False, "iteration": 0, "steps": 0, "notes": {}, "paused_at": "", "gates_passed": [], "sandbox_ok": True, "sandbox_log": "",
            "sandbox_url": "", "max_iterations": 5, "max_cost_usd": 5.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []}
    return {**base, **o}


def make_ws(tmp_path):
    root = tmp_path / "run" / "worktree"
    (root / "web").mkdir(parents=True); (root / "app").mkdir()
    (root / "app/main.py").write_text("ORIGINAL")

    class Ws:
        workdir = "."
        def list_files(self, p="."): return ""
        def diff(self): return ""
        def run_tests(self): return True, "ok"
    Ws.root = root
    return Ws()


def test_gerente_distribui_para_o_time_do_projeto_e_area_vira_trava(tmp_path, monkeypatch):
    ws = make_ws(tmp_path)
    rodadas = iter([
        [("create_task", {"title": "API", "description": "rota /contato", "assignee": "gato-back"}),
         ("create_task", {"title": "Página", "description": "form", "assignee": "gato-front", "depends_on": [1]})],
        [("review_task", {"num": 1, "decision": "accept"})],
        [("review_task", {"num": 2, "decision": "accept"}), ("finish", {"summary": "pronto"})],
    ])
    vistos, ctx = {}, []

    def fake_tools(agent, msg, *, tools, call_tool, **k):
        if agent.name == "gerente":
            ctx.append(msg)
            [call_tool(n, a) for n, a in next(rodadas, [])]
            return Reply("ok", 0.01, 1, 1)
        vistos.setdefault(agent.name, []).append(msg)
        # o back (nativo) tenta escrever fora da área: o runtime nem deixa
        vistos["back_fora"] = call_tool("write_file", {"path": "web/x.html", "content": "x"})
        return Reply("API feita", 0.01, 1, 1)

    def fake_harness(member, msg, log_path):  # não usado: trocamos o harness por um falso abaixo
        raise AssertionError

    monkeypatch.setattr(dev, "ask_tools", fake_tools)
    monkeypatch.setattr(dev, "ask", lambda agent, msg, **k: Reply("conversa", 0.0, 0, 0))
    monkeypatch.setattr(dev, "spend_of", lambda name: 0.0)
    monkeypatch.setattr(harness, "resolve", lambda name, agent, msg: harness.Spec(name, ["x"], {}, 5, (), {"image": "i"}))

    def fake_run(spec, cwd, log_path=None):
        vistos["harness"] = spec.name
        (cwd / "web/contato.html").write_text("<form>")   # dentro da área do front: fica
        (cwd / "app/main.py").write_text("ESTRAGOU")       # fora: tem que voltar
        return 0, "[resumo] página criada\n..."
    monkeypatch.setattr(harness, "run", fake_run)

    r = dev.build_dev_graph(ws, FLOW, team=TEAM).invoke(state())
    tasks = {t["num"]: t for t in board.tasks("run-team")}
    assert vistos["harness"] == "openhands-docker", "o front tem motor OpenHands: roda no container"
    assert "fora da sua área" in vistos["back_fora"]
    assert (ws.root / "web/contato.html").exists() and (ws.root / "app/main.py").read_text() == "ORIGINAL"
    assert "DESFEITO" in tasks[2]["result"] and "app/main.py" in tasks[2]["result"] and "página criada" in tasks[2]["result"]
    assert "área: web/**" in ctx[0] and "motor: openhands" in ctx[0] and "Plano aprovado" in ctx[0]
    assert "Sua ÁREA: app/**" in vistos["gato-back"][0]
    assert r["notes"]["gerente_finalizou"] == "1"


def test_fluxo_de_time_sem_time_no_projeto_explica(tmp_path):
    r = dev.build_dev_graph(make_ws(tmp_path), FLOW, team=[]).invoke(state(run_id="run-vazio"))
    assert "não tem time" in r["notes"]["g"] and r["notes"]["gerente_finalizou"] == ""


def test_gerente_recebe_a_rejeicao_do_revisor(tmp_path, monkeypatch):
    ctx = []

    def fake_tools(agent, msg, *, tools, call_tool, **k):
        ctx.append(msg); call_tool("finish", {"summary": "ok"})
        return Reply("ok", 0.0, 0, 0)
    monkeypatch.setattr(dev, "ask_tools", fake_tools)
    dev.build_dev_graph(make_ws(tmp_path), FLOW, team=TEAM).invoke(state(run_id="run-rev", review="REJEITADO: falta validar e-mail", approved=False))
    assert "falta validar e-mail" in ctx[0]


# ---------- harness em container ----------

def test_docker_argv_isola_e_nao_poe_segredo_na_linha_de_comando(tmp_path):
    spec = harness.Spec("openhands-docker", ["openhands", "-t", "x"], {"LLM_API_KEY": "sk-segredo", "LLM_MODEL": "m"}, 10, (),
                        {"image": "leona-openhands:1.16.0", "network": "leona-agentes", "memory": "2g"})
    argv = harness.docker_argv(spec, tmp_path, "leona-h-1")
    joined = " ".join(argv)
    assert "sk-segredo" not in joined and "-e LLM_API_KEY" in joined
    for flag in ["--cap-drop ALL", "--network leona-agentes", "no-new-privileges", "--memory 2g", f"{tmp_path.resolve()}:/workspace"]:
        assert flag in joined
    assert argv[-3:] == ["openhands", "-t", "x"]


def test_harness_docker_do_repo_esta_na_rede_interna():
    h = harness.load_harnesses()["openhands-docker"]
    assert h["docker"]["network"] == "leona-agentes" and h["env"]["LLM_BASE_URL"].startswith("http://litellm:")
    assert "{agent_key}" in h["env"]["LLM_API_KEY"]


def test_resumo_do_openhands():
    out = '{"action": {"kind": "FinishAction", "message": "Criei a página"}}\nGoodbye'
    assert harness.summary(out) == "Criei a página"
    assert harness.summary("[resumo] feito\nresto") == "feito"
