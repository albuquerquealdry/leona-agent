import json
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

from leona_agent import panel, planner
from leona_agent.llm import Reply


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(panel.keys, "sync_agent", lambda *a, **k: "criada")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), panel.make_handler(0))
    port = srv.server_address[1]
    srv.RequestHandlerClass = panel.make_handler(port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()


def post(url, body):
    return requests.post(url, data=json.dumps(body), headers={"Content-Type": "application/json"}, timeout=5)


def test_host_guard_and_json_required(server):
    assert requests.get(server + "/api/agentes", headers={"Host": "evil.com"}, timeout=5).status_code == 403
    assert requests.post(server + "/api/agentes", data="name=x", timeout=5).status_code == 415


def test_agent_crud(server):
    r = post(server + "/api/agentes", {"novo": True, "name": "pipoca", "model": "m", "especialidade": "front"})
    assert r.status_code == 200, r.text
    assert post(server + "/api/agentes", {"novo": True, "name": "pipoca", "model": "m"}).status_code == 400
    assert [a["name"] for a in requests.get(server + "/api/agentes", timeout=5).json()] == ["pipoca"]
    assert post(server + "/api/agentes/pipoca/apagar", {}).status_code == 200
    assert requests.get(server + "/api/agentes/pipoca", timeout=5).status_code == 404


def test_project_flow(server, team, monkeypatch):
    assert post(server + "/api/projetos", {"nome": "x", "lider": "pipoca"}).status_code == 400   # não é líder
    slug = post(server + "/api/projetos", {"nome": "Agenda", "lider": "mapa"}).json()["slug"]

    def fake_chat(agent, system, messages, *, tools, call_tool, session):
        call_tool("atualizar_resumo", {"objetivo": "contatos"})
        call_tool("salvar_segmento", {"nome": "API", "time": ["biscoito"]})
        call_tool("salvar_card", {"segmento": "S1", "titulo": "CRUD", "descricao": "d", "criterios": ["ok"], "responsavel": "biscoito"})
        return Reply("feito", 0, 0, 0)

    monkeypatch.setattr(planner.llm, "chat", fake_chat)
    monkeypatch.setattr(planner, "turn", lambda slug, text, chat=fake_chat, _t=planner.turn: _t(slug, text, chat=chat))
    p = post(server + f"/api/projetos/{slug}/mensagem", {"texto": "agenda"}).json()
    assert p["problemas"] == [] and p["cards"][0]["responsavel"] == "biscoito"
    p = post(server + f"/api/projetos/{slug}/pronto", {}).json()
    assert p["etapa"] == "pronto"
    assert requests.get(server + "/api/projetos", timeout=5).json()[0]["cards"] == 1
