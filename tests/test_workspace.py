"""O worktree é a única superfície que o modelo toca: testa isolamento e ferramentas."""
import subprocess

import pytest

from leona_agent.workspace import Workspace


@pytest.fixture
def ws(tmp_path):
    repo = tmp_path / "repo"
    (repo / "proj" / "tests").mkdir(parents=True)
    (repo / "proj" / "tests" / "test_ok.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"]):
        subprocess.run(["git", *cmd], cwd=repo, check=True)
    w = Workspace(repo, "t1", "proj", base=tmp_path / "out")
    w.create()
    return w


def test_escrita_fora_do_worktree_e_bloqueada(ws):
    assert "fora do worktree" in ws.call("write_file", {"path": "../fora.txt", "content": "x"})
    assert "fora do worktree" in ws.call("read_file", {"path": "/etc/passwd"})


def test_git_e_inacessivel(ws):
    assert "não é permitido" in ws.call("read_file", {"path": ".git/config"})


def test_escreve_le_e_gera_diff(ws):
    ws.call("write_file", {"path": "proj/novo.py", "content": "x = 1\n"})
    assert ws.call("read_file", {"path": "proj/novo.py"}) == "x = 1\n"
    assert "proj/novo.py" in ws.diff()


def test_run_tests_passa_e_falha(ws):
    assert ws.call("run_tests", {}).startswith("TESTES PASSARAM")
    ws.call("write_file", {"path": "proj/tests/test_ruim.py", "content": "def test_ruim():\n    assert False\n"})
    assert ws.call("run_tests", {}).startswith("TESTES FALHARAM")


def test_run_tests_nao_enxerga_segredos_do_host(ws, monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "segredo-nao-pode-vazar")
    ws.call("write_file", {"path": "proj/tests/test_env.py",
                           "content": "import os\ndef test_sem_segredo():\n    assert 'LITELLM_MASTER_KEY' not in os.environ\n"})
    assert ws.call("run_tests", {}).startswith("TESTES PASSARAM")


def test_ferramenta_desconhecida_vira_erro_de_texto(ws):
    assert ws.call("rm_rf", {}).startswith("ERRO")


def test_commit_fica_na_branch_do_run(ws):
    ws.call("write_file", {"path": "proj/a.py", "content": "a = 1\n"})
    assert ws.commit("teste")
    assert ws.branch == "leona/t1"


def test_pasta_evals_e_invisivel_e_ilegivel(ws):
    """Os testes escondidos das avaliações moram em evals/: o agente não pode listá-los nem lê-los."""
    (ws.root / "evals" / "hidden").mkdir(parents=True)
    (ws.root / "evals" / "hidden" / "test_x.py").write_text("segredo = 1\n")
    assert "reservada" in ws.call("read_file", {"path": "evals/hidden/test_x.py"})
    assert "evals" not in ws.call("list_files", {"path": "."})


def test_com_requirements_usa_venv_proprio_e_so_wheels(ws, monkeypatch, tmp_path):
    from leona_agent import workspace as W
    monkeypatch.setattr(W, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(W.shutil, "which", lambda x: "/usr/bin/uv")
    chamadas = []

    def fake_run(cmd, **k):
        chamadas.append(cmd)
        if cmd[:2] == ["uv", "venv"]:
            (tmp_path / "runs" / "venvs").mkdir(parents=True, exist_ok=True)
            (__import__("pathlib").Path(cmd[-1]) / "bin").mkdir(parents=True)
            (__import__("pathlib").Path(cmd[-1]) / "bin" / "python").write_text("")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(W.subprocess, "run", fake_run)
    ws.call("write_file", {"path": "proj/requirements.txt", "content": "fastapi\n"})
    py = ws._test_python(ws._safe("proj"))
    assert py.endswith("/bin/python") and "venvs" in py
    install = next(c for c in chamadas if "install" in c)
    assert "--only-binary" in install and ":all:" in install and "pytest" in install
    n = len(chamadas)
    assert ws._test_python(ws._safe("proj")) == py and len(chamadas) == n, "segunda vez usa o venv em cache"


def test_falha_ao_instalar_dependencias_volta_como_erro_de_teste(ws, monkeypatch, tmp_path):
    from leona_agent import workspace as W
    monkeypatch.setattr(W, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(W.shutil, "which", lambda x: "/usr/bin/uv")
    monkeypatch.setattr(W.subprocess, "run", lambda cmd, **k: type("R", (), {"returncode": 1, "stdout": "", "stderr": "pacote-que-nao-existe: not found"})())
    ws.call("write_file", {"path": "proj/requirements.txt", "content": "pacote-que-nao-existe\n"})
    ok, out = ws.run_tests()
    assert not ok and "ambiente de testes" in out and "pacote-que-nao-existe" in out


def test_uv_nao_baixa_python_e_usa_o_que_ja_existe(ws, monkeypatch, tmp_path):
    from leona_agent import workspace as W
    monkeypatch.setattr(W, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(W.shutil, "which", lambda x: "/usr/bin/uv")
    vistos = []

    def fake_run(cmd, **k):
        vistos.append(k.get("env", {}))
        if cmd[:2] == ["uv", "venv"]:
            pasta = __import__("pathlib").Path(cmd[-1]); (pasta / "bin").mkdir(parents=True); (pasta / "bin" / "python").write_text("")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(W.subprocess, "run", fake_run)
    ws.call("write_file", {"path": "proj/requirements.txt", "content": "x\n"})
    ws._test_python(ws._safe("proj"))
    assert all(e.get("UV_PYTHON_DOWNLOADS") == "never" and "python" in e["UV_PYTHON_INSTALL_DIR"] for e in vistos)


def test_python_do_venv_sumiu_vira_falha_de_teste_e_nao_excecao(ws, monkeypatch):
    monkeypatch.setattr(ws, "_test_python", lambda cwd: "/nao/existe/bin/python")
    ok, out = ws.run_tests()
    assert not ok and "ERRO ao executar o pytest" in out


def test_venv_quebrado_de_tentativa_anterior_e_refeito(ws, monkeypatch, tmp_path):
    from leona_agent import workspace as W
    monkeypatch.setattr(W, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(W.shutil, "which", lambda x: "/usr/bin/uv")
    ws.call("write_file", {"path": "proj/requirements.txt", "content": "y\n"})
    import hashlib
    h = hashlib.sha256((ws._safe("proj") / "requirements.txt").read_bytes()).hexdigest()[:10]
    quebrado = tmp_path / "runs" / "venvs" / f"{ws.repo.name}-{h}"
    (quebrado / "bin").mkdir(parents=True); (quebrado / "bin" / "python").symlink_to("/caminho/apagado/python")   # link solto
    criados = []

    def fake_run(cmd, **k):
        if cmd[:2] == ["uv", "venv"]:
            criados.append(1); (quebrado / "bin").mkdir(parents=True); (quebrado / "bin" / "python").write_text("")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(W.subprocess, "run", fake_run)
    assert ws._test_python(ws._safe("proj")).endswith("python") and criados == [1]


def test_diff_mostra_o_trabalho_todo_mesmo_depois_de_um_commit(ws):
    """Bug do job 9: depois do commit da 1ª rodada, `git diff HEAD` ficava vazio e o reviewer reprovava sem ver nada."""
    ws.call("write_file", {"path": "proj/feito.py", "content": "ok = 1\n"})
    ws.commit("1ª rodada")
    assert "proj/feito.py" in ws.diff(), "trabalho já commitado precisa continuar no diff"
    ws.call("write_file", {"path": "proj/novo.py", "content": "x = 2\n"})
    d = ws.diff()
    assert "proj/feito.py" in d and "proj/novo.py" in d
