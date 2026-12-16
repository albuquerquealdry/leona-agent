"""GitHub de ponta a ponta com respostas simuladas: PR pela API, leitura de issues e a configuração dos gatinhos."""
import pytest

from leona_agent import connections, github, toolkit, worker
from leona_agent.agents import effective_grants, load_agent
from leona_agent.flow import load_flow
from leona_agent.queue import Queue
from leona_agent.toolruntime import validate_grants

TOKEN = "github_pat_TOKEN_DE_TESTE_123456789"
JOB = {"task": "Adicionar filtro\n\ndetalhes", "ref": None}
SUMMARY = {"branch": "leona/r1", "run_id": "r1", "tests_ok": True, "reviewer_approved": True, "iterations": 1, "cost_usd": 0.01,
           "cost_by_agent": {"dev-coder": 0.01}, "files_changed": ["a.py"], "plan": "p", "review": "ok"}


class R:
    def __init__(self, code=201, data=None, text=""):
        self.status_code, self._d, self.text = code, data if data is not None else {}, text
    def json(self): return self._d
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture
def envio(monkeypatch):
    """Simula o git push e o repositório origin."""
    monkeypatch.setattr(github.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(github, "repo_slug", lambda: "dono/repo")


def test_aprovar_com_conexao_abre_o_pr_pela_api(envio, monkeypatch):
    connections.upsert("github-pessoal", "github", TOKEN)
    vistos = {}
    monkeypatch.setattr(github, "_api", lambda m, p, t, **kw: (vistos.update(m=m, p=p, t=t, json=kw["json"]), R(201, {"html_url": "https://github.com/dono/repo/pull/5"}))[1])
    url, nota = github.publish(JOB, SUMMARY)
    assert url.endswith("/pull/5") and nota == "PR aberto:"
    assert vistos["p"] == "/repos/dono/repo/pulls" and vistos["t"] == TOKEN
    assert vistos["json"]["head"] == "leona/r1" and vistos["json"]["base"] == "main" and "Resultado" in vistos["json"]["body"]


def test_sem_conexao_devolve_o_link_de_comparacao(envio):
    url, nota = github.publish(JOB, SUMMARY)
    assert url == "https://github.com/dono/repo/compare/main...leona/r1?expand=1" and "Sem conexão" in nota


@pytest.mark.parametrize("codigo,trecho", [(403, "Pull requests: Read and write"), (422, "recusou")])
def test_api_recusando_nao_perde_o_trabalho_e_explica(envio, monkeypatch, codigo, trecho):
    connections.upsert("github-pessoal", "github", TOKEN)
    monkeypatch.setattr(github, "_api", lambda *a, **k: R(codigo, {"message": "Resource not accessible"}))
    url, nota = github.publish(JOB, SUMMARY)
    assert "compare" in url and trecho in nota and TOKEN not in nota


def test_github_fora_do_ar_tambem_cai_no_link(envio, monkeypatch):
    connections.upsert("github-pessoal", "github", TOKEN)
    def fora(*a, **k): raise github.requests.ConnectionError("sem rede")
    monkeypatch.setattr(github, "_api", fora)
    url, nota = github.publish(JOB, SUMMARY)
    assert "compare" in url and "não respondeu" in nota


def test_leitura_de_issues_pela_api_so_do_dono_e_sem_prs(monkeypatch):
    monkeypatch.setattr(github, "repo_slug", lambda: "dono/repo")
    pedidos = {}
    monkeypatch.setattr(github, "_api", lambda m, p, t, **kw: (pedidos.update(p=p, params=kw["params"]), R(200, [
        {"number": 1, "title": "Faça X", "body": "detalhe"}, {"number": 2, "title": "Um PR", "pull_request": {}, "body": ""}]))[1])
    out = github.fetch_issues_api(TOKEN)
    assert [i["number"] for i in out] == [1]
    assert pedidos["params"]["creator"] == "dono" and pedidos["params"]["labels"] == "leona", "issue de terceiros nunca vira tarefa"


def test_intake_usa_a_api_quando_ha_conexao_e_nao_duplica(tmp_path, monkeypatch):
    connections.upsert("github-pessoal", "github", TOKEN)
    monkeypatch.setattr(github, "fetch_issues_api", lambda tok, label="leona": [{"number": 7, "title": "Tarefa", "body": "workdir: examples/textutils"}])
    q = Queue(tmp_path / "q.db")
    assert worker.intake_issues(q) == 1 and worker.intake_issues(q) == 0
    j = q.get(1)
    assert j["workdir"] == "examples/textutils" and j["source"] == "issue#7"


# ---- os gatinhos do GitHub vieram configurados certo ----
def test_gatinhos_do_github_tem_permissoes_validas_e_escrita_pergunta():
    connections.upsert("github-pessoal", "github", TOKEN)
    for nome in ("escritor-de-issues", "codador-pr"):
        a = load_agent(nome)
        validate_grants(a.grants)   # conexão existe, tipo certo, escopo no formato certo
        pol = {g["tool"]: g["policy"] for g in effective_grants(a)}
        for t in toolkit.CATALOG.values():
            if t.risk == "external" and t.name in pol:
                assert pol[t.name] == "ask", f"{nome}: {t.name} nunca pode ser 'allow' sem você ter decidido isso"
    assert {g["tool"] for g in effective_grants(load_agent("codador-pr"))} >= {"write_file", "run_tests", "github_issue_read"}
    assert "github_issue_create" in {g["tool"] for g in effective_grants(load_agent("escritor-de-issues"))}


def test_gatinhos_do_github_so_enxergam_o_repositorio_liberado():
    for nome in ("escritor-de-issues", "codador-pr"):
        for g in effective_grants(load_agent(nome)):
            if g["tool"].startswith("github_"):
                assert g["scope"] == {"repos": ["albuquerquealdry/leona-agent"]} and g["connection"] == "github-pessoal"


def test_fluxos_do_github_validam_e_usam_os_gatinhos_certos():
    assert load_flow("ideia-para-issues").steps["escrever"]["agent"] == "escritor-de-issues"
    assert load_flow("issue-para-pr").steps["coder"]["agent"] == "codador-pr"
