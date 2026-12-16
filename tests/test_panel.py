"""Proteções do painel e validação do que ele grava (servidor real em porta efêmera, sem gateway)."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from leona_agent import panel


@pytest.fixture
def srv():
    s = ThreadingHTTPServer(("127.0.0.1", 0), panel.make_handler(0))
    port = s.server_address[1]
    s.RequestHandlerClass = panel.make_handler(port)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield port
    s.shutdown()


def _req(port, path, body=None, headers=None, host=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if host:
        h["Host"] = host
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                               headers=h, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_pagina_inicial_abre_ou_avisa_que_falta_build(srv):
    code, body = _req(srv, "/")
    assert (code == 200 and "Leona Agent" in body) or (code == 503 and "npm run build" in body)


def test_host_estranho_e_bloqueado(srv):
    assert _req(srv, "/api/git", host="evil.com")[0] == 403


def test_post_sem_json_e_recusado(srv):
    r = urllib.request.Request(f"http://127.0.0.1:{srv}/api/jobs", data=b"x=1", method="POST",
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(r)
    assert e.value.code == 415


def test_fluxo_invalido_nao_e_gravado(srv, tmp_path, monkeypatch):
    monkeypatch.setattr("leona_agent.flow.FLOWS_DIR", tmp_path)
    code, body = _req(srv, "/api/flow", {"raw": "start: x\nsteps: {}"})
    assert code == 400 and "inválido" in json.loads(body)["erro"] and not (tmp_path / "dev.yaml").exists()


def test_fluxo_valido_e_gravado(srv, tmp_path, monkeypatch):
    monkeypatch.setattr("leona_agent.flow.FLOWS_DIR", tmp_path)
    raw = "start: p\nsteps:\n  p: {type: plan, agent: planner, next: end}\n"
    assert _req(srv, "/api/flow", {"raw": raw})[0] == 200 and (tmp_path / "dev.yaml").read_text() == raw


def test_tarefa_vazia_e_recusada(srv):
    assert _req(srv, "/api/jobs", {"task": "  "})[0] == 400


def test_front_conhece_todos_os_desenhos_do_backend():
    """A lista valida no Python e o desenho em Cat.tsx precisam andar juntos."""
    cat = (panel.ROOT / "web" / "src" / "components" / "Cat.tsx").read_text()
    for shape in panel.CAT_SHAPES:
        assert f"{shape}: {{" in cat or f"{shape}:" in cat, f"formato {shape} sem desenho"
    for pat in panel.CAT_PATTERNS:
        assert pat in cat, f"padrão {pat} sem desenho"
    for acc in panel.CAT_ACCESSORIES:
        assert f'case "{acc}"' in cat or acc == "none", f"acessório {acc} sem desenho"


def test_estaticos_nao_saem_da_pasta_do_front(srv):
    import http.client
    for evil in ("/../panel.py", "/_next/../../src/leona_agent/panel.py", "/%2e%2e/%2e%2e/etc/passwd"):
        c = http.client.HTTPConnection("127.0.0.1", srv)
        c.request("GET", evil, headers={"Host": f"127.0.0.1:{srv}"})
        assert c.getresponse().status in (403, 404, 503), evil


def test_agente_novo_valida_nome_ferramenta_e_aparencia(srv, monkeypatch):
    monkeypatch.setattr(panel, "models", lambda: ["gemini-flash"])
    base = {"model": "gemini-flash", "max_tokens": 10, "temperature": 0, "budget_usd": 1, "daily_budget_usd": 1, "system": "x"}
    assert _req(srv, "/api/agents", {**base, "name": "Nome Ruim"})[0] == 400
    assert _req(srv, "/api/agents", {**base, "name": "ok", "tools": ["rm_rf"]})[0] == 400
    assert _req(srv, "/api/agents", {**base, "name": "ok", "cat": {"shape": "blob"}})[0] == 400


def test_nao_apaga_agente_usado_por_fluxo(srv):
    code, body = _req(srv, "/api/agents/planner/delete", {})
    assert code == 400 and "dev" in json.loads(body)["erro"]
