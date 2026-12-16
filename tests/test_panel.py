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


# ---- ferramentas, conexões e aprovações pela API ----
SEGREDO = "ghp_SEGREDO_QUE_NAO_PODE_VAZAR_9999"


def test_segredo_da_conexao_nunca_sai_por_nenhuma_rota(srv):
    assert _req(srv, "/api/connections", {"name": "github-pessoal", "type": "github", "secret": SEGREDO, "note": "meu"})[0] == 200
    for rota in ("/api/connections", "/api/agents", "/api/tools", "/api/approvals", "/api/audit", "/api/connection-types"):
        code, body = _req(srv, rota)
        assert code == 200 and SEGREDO not in body, rota
    assert "9999" in _req(srv, "/api/connections")[1]


def test_conexao_em_uso_nao_pode_ser_apagada(srv, monkeypatch):
    _req(srv, "/api/connections", {"name": "github-pessoal", "type": "github", "secret": SEGREDO})
    monkeypatch.setattr(panel, "list_agents", lambda: [{"name": "escritor", "grants": [{"tool": "github_issue_create", "connection": "github-pessoal"}]}])
    code, body = _req(srv, "/api/connections/github-pessoal/delete", {})
    assert code == 400 and "escritor" in json.loads(body)["erro"]
    monkeypatch.setattr(panel, "list_agents", lambda: [])
    assert _req(srv, "/api/connections/github-pessoal/delete", {})[0] == 200


def test_permissoes_invalidas_sao_recusadas_ao_salvar_agente(srv, monkeypatch):
    monkeypatch.setattr(panel, "models", lambda: ["gemini-flash"])
    base = {"model": "gemini-flash", "max_tokens": 10, "temperature": 0, "budget_usd": 1, "daily_budget_usd": 1, "system": "x", "name": "novo-agente"}
    code, body = _req(srv, "/api/agents", {**base, "grants": [{"tool": "github_issue_create", "policy": "allow"}]})
    assert code == 400 and "conexão" in json.loads(body)["erro"]
    code, body = _req(srv, "/api/agents", {**base, "grants": [{"tool": "write_file", "policy": "ask"}]})
    assert code == 400 and "só aceitam" in json.loads(body)["erro"]
    assert not (panel.AGENTS_DIR / "novo-agente.md").exists()


def test_caixa_de_aprovacao_pela_api(srv, monkeypatch):
    from leona_agent import toolkit, toolruntime
    from leona_agent.agents import Agent
    _req(srv, "/api/connections", {"name": "github-pessoal", "type": "github", "secret": SEGREDO})
    exec_ = []
    monkeypatch.setattr(toolkit, "execute", lambda t, a, s: (exec_.append(s), "issue criada: https://github.com/a/b/issues/1")[1])
    ag = Agent(name="escritor", model="m", system="s", grants=[{"tool": "github_issue_create", "policy": "ask", "connection": "github-pessoal", "scope": {"repos": ["a/b"]}}])
    toolruntime.Runtime(None, "run-x").call(ag, "github_issue_create", {"repo": "a/b", "title": "T"})
    code, body = _req(srv, "/api/approvals")
    lista = json.loads(body)
    assert code == 200 and len(lista) == 1 and lista[0]["tool"] == "github_issue_create" and SEGREDO not in body and exec_ == []
    code, body = _req(srv, f"/api/approvals/{lista[0]['id']}/approve", {})
    assert code == 200 and json.loads(body)["ok"] and exec_ == [SEGREDO]
    assert json.loads(_req(srv, "/api/approvals")[1]) == []
    assert any(r["decision"] == "approved" for r in json.loads(_req(srv, "/api/audit?external=1")[1]))


def test_fluxo_pode_ser_salvo_pelo_editor_visual_como_objeto(srv, tmp_path, monkeypatch):
    monkeypatch.setattr("leona_agent.flow.FLOWS_DIR", tmp_path)
    doc = {"name": "visual", "start": "g", "steps": {"g": {"type": "manager", "agent": "gerente", "team": ["dev-coder"], "next": "t"},
                                                     "t": {"type": "tests", "on_pass": "end", "on_fail": "g"}}}
    code, body = _req(srv, "/api/flow/validate", {"doc": doc})
    assert code == 200 and json.loads(body)["steps"]["steps"]["g"]["team"] == ["dev-coder"]
    assert _req(srv, "/api/flow", {"name": "visual", "doc": doc})[0] == 200 and "type: manager" in (tmp_path / "visual.yaml").read_text()
    code, body = _req(srv, "/api/flow", {"name": "visual", "doc": {**doc, "start": "nada"}})
    assert code == 400


def test_perfil_do_agente_so_aceita_campos_conhecidos():
    p = panel._profile({"objective": "x" * 5000, "rules": ["a"] * 50, "manual": 1, "hack": "nao"})
    assert len(p["objective"]) == 2000 and len(p["rules"]) == 20 and p["manual"] is True and "hack" not in p


def test_diretrizes_da_casa_pela_api(srv, tmp_path, monkeypatch):
    from leona_agent import guidelines
    monkeypatch.setattr(guidelines, "HOUSE_DIR", tmp_path / "diretrizes")
    assert _req(srv, "/api/guidelines", {"text": "curto", "rules": {}})[0] == 400
    code, _ = _req(srv, "/api/guidelines", {"text": "# Diretrizes\nSempre escreva testes e documente.", "rules": {"changelog": True, "max_linhas_alteradas": 10, "inventada": True}})
    assert code == 200
    r = json.loads(_req(srv, "/api/guidelines")[1])
    assert r["rules"]["changelog"] is True and r["rules"]["max_linhas_alteradas"] == 50 and "inventada" not in r["rules"] and "Sempre escreva" in r["text"]


def test_diretrizes_do_projeto_viram_agents_md_commitado(srv, tmp_path, monkeypatch):
    import subprocess
    from leona_agent import projects as P
    monkeypatch.setattr(P, "PROJECTS_DIR", tmp_path / "cadastro")
    monkeypatch.setenv("LEONA_PROJECTS_HOME", str(tmp_path / "home"))
    P.create_project("loja")
    assert _req(srv, "/api/projects/loja/guidelines", {"text": "Use FastAPI na porta 8000."})[0] == 200
    repo = tmp_path / "home" / "loja"
    assert (repo / "AGENTS.md").read_text().startswith("Use FastAPI")
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout == "", "a main continua limpa"
    assert "Use FastAPI" in json.loads(_req(srv, "/api/projects/loja/guidelines")[1])["text"]
