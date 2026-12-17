import pytest

from leona_agent import apps, chat, execucao as E, projetos as P
from leona_agent.llm import Reply
from tests.test_execucao import _ready_project, fake_run


@pytest.fixture(autouse=True)
def no_docker_apps(monkeypatch):
    monkeypatch.setattr(apps, "status", lambda slug: None)
    monkeypatch.setattr(apps, "stop", lambda slug: None)


def test_mentions_by_nick_or_name_ignoring_accents(team):
    from leona_agent.agents import list_agents
    ags = list_agents()
    assert chat.mentions("@pipoca como tá?", ags) == ["pipoca"]
    assert chat.mentions("oi @BISCOITO e @Pipóca", ags) == ["biscoito", "pipoca"]
    assert chat.mentions("sem citação", ags) == []


def test_card_lifecycle_posts_in_chat_and_offers_local_run(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"app.py": "1"}, msg="**Fiz** a API"))
    E.start(p["slug"], background=False)
    msgs = chat.messages(p["slug"])
    assert msgs[0]["quem"] == "biscoito" and msgs[0]["texto"].startswith("Peguei o C1")
    last = msgs[-1]
    assert last["pergunta"] == "rodar_local" and "rode local" in last["texto"] and "**" not in last["texto"]
    assert chat.pending_cat(P.load(p["slug"])) == "biscoito"


def test_route_goes_to_cited_cat_then_pending_then_leader(team, monkeypatch):
    p = _ready_project(team)
    seen = []

    def fake(agent, system, messages, *, tools, call_tool, session):
        seen.append((agent.name, system))
        return Reply("ok?" if agent.name == "pipoca" else "ok", 0, 0, 0)

    chat.route(p["slug"], "@pipoca como está?", chat=fake)
    assert seen[-1][0] == "pipoca" and "Meus cards" in seen[-1][1]
    chat.route(p["slug"], "sim", chat=fake)                 # a Pipoca perguntou: o "sim" vai para ela
    assert seen[-1][0] == "pipoca"
    chat.route(p["slug"], "@mapa e agora?", chat=fake)       # citou o líder: vai para o líder
    assert seen[-1][0] == "mapa"
    tl = chat.timeline(P.load(p["slug"]))
    assert [m["quem"] for m in tl][:2] == ["voce", "pipoca"]


def test_status_answer_sees_live_steps(team, monkeypatch):
    p = _ready_project(team)
    E._set(p["slug"], "C1", status="fazendo", inicio="2026-12-17T08:00:00", log=str(E.DATA_DIR / "l.log"))
    (E.DATA_DIR / "l.log").write_text('{"summary": "Run pytest", "action": {"kind": "TerminalAction", "command": "pytest -q"}}\n')
    txt = chat.situation(P.load(p["slug"]), __import__("leona_agent.agents", fromlist=["x"]).load_agent("biscoito"))
    assert "C1" in txt and "fazendo" in txt and "Run pytest" in txt and "$ pytest -q" in txt


def test_approve_by_chat_needs_explicit_words(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"app.py": "1"}))
    E.start(p["slug"], background=False)
    from leona_agent.agents import load_agent
    b = load_agent("biscoito")
    log = []
    no = chat.make_call_tool(p["slug"], b, "legal, gostei", log)("aprovar", {"card": "C1"})
    assert no.startswith("ERRO") and E.state(p["slug"])["C1"]["status"] == "revisar"
    yes = chat.make_call_tool(p["slug"], b, "pode aprovar", log)("aprovar", {"card": "C1"})
    assert "aprovado" in yes and E.state(p["slug"])["C1"]["status"] == "feito"


def test_app_plan_detects_stacks(tmp_path):
    (tmp_path / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    assert apps.plan(tmp_path)[1:] == (8000, "FastAPI (main.py)")
    (tmp_path / "package.json").write_text('{"dependencies": {"next": "15"}, "scripts": {"dev": "next dev"}}')
    cmd, port, how = apps.plan(tmp_path)
    assert port == 3000 and "next dev" in cmd and how.startswith("Next")
    empty = tmp_path / "vazio"
    empty.mkdir()
    with pytest.raises(ValueError):
        apps.plan(empty)


def test_card_id_normalized():
    assert E.card_id_of('C1 "Setup inicial do Next.js"') == "C1"
    assert E.card_id_of("c12") == "C12"


def test_run_local_refuses_when_nothing_to_run_or_card_running(team, monkeypatch):
    from leona_agent.agents import load_agent
    p = _ready_project(team)
    b = load_agent("biscoito")
    assert chat.start_app(p["slug"], b, None).startswith("ERRO: o projeto ainda não tem código")
    monkeypatch.setattr(E, "run_card", fake_run({"notas.txt": "sem app"}))
    E.start(p["slug"], background=False)
    r = chat.start_app(p["slug"], b, 'C1 "API"')
    assert r.startswith("ERRO: não há app para rodar no C1")
    E._set(p["slug"], "C1", status="fazendo")
    assert "está sendo feito agora" in chat.start_app(p["slug"], b, "C1")


def test_bare_yes_never_discards_a_card(team, monkeypatch):
    from leona_agent.agents import load_agent
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"app.py": "1"}))
    E.start(p["slug"], background=False)
    b = load_agent("biscoito")
    r = chat.make_call_tool(p["slug"], b, "sim", [])("pedir_ajuste", {"card": "C1", "feedback": "algo"})
    assert r.startswith("ERRO") and E.state(p["slug"])["C1"]["status"] == "revisar"
