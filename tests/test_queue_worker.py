"""Fila e worker sem modelo e sem GitHub: runner e notificação são trocados por falsos."""
import pytest

from leona_agent import github, worker
from leona_agent.queue import Queue


@pytest.fixture
def q(tmp_path):
    return Queue(tmp_path / "q.db")


@pytest.fixture(autouse=True)
def sem_aviso_real(monkeypatch):
    avisos = []
    monkeypatch.setattr(worker, "notify", lambda t, m: avisos.append((t, m)))
    monkeypatch.setattr(worker.suggest, "suggest", lambda *a, **k: {"message": "ok?", "options": ["Testar de novo"]})   # sem chamar modelo
    return avisos


def _res(ok=True, tests_ok=True):
    return {"run_id": "r1", "branch": "leona/r1", "worktree": "/x", "commit": "abc", "ok": ok, "tests_ok": tests_ok,
            "reviewer_approved": ok, "iterations": 1, "cost_usd": 0.01, "cost_by_agent": {"dev-coder": 0.01},
            "plan": "p", "review": "VEREDITO: APROVADO", "test_output": "", "diff_path": "/d", "trace": "t",
            "files_changed": ["a.py"]}


def test_ref_duplicada_nao_cria_outro_job(q):
    assert q.add("x", source="issue#1", ref="issue#1") == 1
    assert q.add("x", source="issue#1", ref="issue#1") is None


def test_job_ok_para_na_aprovacao_e_avisa(q, sem_aviso_real):
    q.add("tarefa")
    assert worker.process_one(q, runner=lambda *a, **k: _res()) is True
    assert q.get(1)["status"] == "awaiting_approval" and q.get(1)["branch"] == "leona/r1"
    assert "aprovação" in sem_aviso_real[0][0]


def test_testes_falhando_vira_failed(q):
    q.add("tarefa")
    worker.process_one(q, runner=lambda *a, **k: _res(ok=False, tests_ok=False))
    assert q.get(1)["status"] == "failed" and "testes" in q.get(1)["error"]


def test_excecao_no_runner_nao_derruba_o_worker(q):
    q.add("a")
    q.add("b")

    def runner(task, *a, **k):
        if task == "a":
            raise RuntimeError("boom")
        return _res()

    while worker.process_one(q, runner=runner):
        pass
    assert q.get(1)["status"] == "failed" and "boom" in q.get(1)["error"]
    assert q.get(2)["status"] == "awaiting_approval"


def test_fila_vazia(q):
    assert worker.process_one(q, runner=lambda *a, **k: _res()) is False


def test_job_interrompido_volta_para_a_fila(q):
    q.add("x")
    q.claim_next()
    assert q.recover_interrupted() == 1 and q.get(1)["status"] == "queued"


def test_ordem_fifo(q):
    q.add("primeiro")
    q.add("segundo")
    assert q.claim_next()["task"] == "primeiro"


def test_issue_define_workdir_pelo_corpo():
    task, wd = github.parse_issue({"number": 3, "title": "Corrigir X", "body": "detalhes\nworkdir: examples/textutils"})
    assert wd == "examples/textutils" and "Corrigir X" in task and "workdir" not in task
    assert github.parse_issue({"number": 4, "title": "T", "body": None})[1] == "."


def test_intake_ignora_quando_nao_ha_gh(q, monkeypatch):
    monkeypatch.setattr(github, "has_gh", lambda: False)
    assert worker.intake_issues(q) == 0


def test_intake_enfileira_issues_sem_duplicar(q, monkeypatch):
    monkeypatch.setattr(github, "has_gh", lambda: True)
    monkeypatch.setattr(github, "fetch_issues", lambda label="leona": [{"number": 7, "title": "T", "body": ""}])
    assert worker.intake_issues(q) == 1 and worker.intake_issues(q) == 0
