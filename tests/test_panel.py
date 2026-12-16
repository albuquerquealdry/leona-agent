"""Proteções do painel e validação do que ele grava (servidor real em porta efêmera, sem gateway)."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from leona_agent import panel


@pytest.fixture
def srv(monkeypatch, tmp_path):
    monkeypatch.setattr(panel, "FLOWS_DIR", tmp_path)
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


def test_pagina_inicial_abre(srv):
    code, body = _req(srv, "/")
    assert code == 200 and "Leona Agent" in body


def test_host_estranho_e_bloqueado(srv):
    assert _req(srv, "/api/git", host="evil.com")[0] == 403


def test_post_sem_json_e_recusado(srv):
    r = urllib.request.Request(f"http://127.0.0.1:{srv}/api/jobs", data=b"x=1", method="POST",
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(r)
    assert e.value.code == 415


def test_fluxo_invalido_nao_e_gravado(srv, tmp_path):
    code, body = _req(srv, "/api/flow", {"raw": "start: x\nsteps: {}"})
    assert code == 400 and "inválido" in json.loads(body)["erro"] and not (tmp_path / "dev.yaml").exists()


def test_fluxo_valido_e_gravado(srv, tmp_path):
    from leona_agent.flow import FLOWS_DIR  # noqa: F401  (o real, só para garantir que o import funciona)
    raw = "start: p\nsteps:\n  p: {type: plan, agent: planner, next: end}\n"
    assert _req(srv, "/api/flow", {"raw": raw})[0] == 200 and (tmp_path / "dev.yaml").read_text() == raw


def test_tarefa_vazia_e_recusada(srv):
    assert _req(srv, "/api/jobs", {"task": "  "})[0] == 400


def test_html_escapa_conteudo_dinamico():
    assert "const esc=" in panel.HTML and "esc(j.task" in panel.HTML
