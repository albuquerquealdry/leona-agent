"""Projetos: cadastro, repositório próprio, requisitos, autonomia e entrega local (git de verdade, em pastas temporárias)."""
import subprocess

import pytest

from leona_agent import projects as P


@pytest.fixture(autouse=True)
def isolado(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "PROJECTS_DIR", tmp_path / "cadastro")
    monkeypatch.setenv("LEONA_PROJECTS_HOME", str(tmp_path / "home"))


REQ = [{"text": "página inicial lista 3 produtos", "accept": "GET / contém 3 preços"}, {"text": "carrinho soma o total"}]


def test_cria_repositorio_proprio_com_commit_e_cadastro(tmp_path):
    p = P.create_project("site-teclados", "loja", REQ)
    repo = tmp_path / "home" / "site-teclados"
    assert p.path == str(repo) and (repo / "REQUISITOS.md").exists() and "R1" in (repo / "REQUISITOS.md").read_text()
    assert subprocess.run(["git", "log", "--oneline"], cwd=repo, capture_output=True, text=True).stdout.strip()
    again = P.load_project("site-teclados")
    assert again.requirements[1]["id"] == "R2" and again.level == 1 and again.port == 8100


def test_portas_nao_se_repetem_e_nome_duplicado_e_recusado():
    a, b = P.create_project("a"), P.create_project("b")
    assert a.port != b.port
    with pytest.raises(ValueError):
        P.create_project("a")
    for ruim in ("Nome Ruim", "../x", ""):
        with pytest.raises(ValueError):
            P.create_project(ruim)


@pytest.mark.parametrize("nivel,esperado", [(0, (True, True, True)), (1, (True, False, True)), (2, (False, False, True)), (3, (False, False, False))])
def test_niveis_de_autonomia(nivel, esperado):
    g = P.create_project(f"n{nivel}", level=nivel).gates
    assert (g["plan"], g["sandbox"], g["deliver"]) == esperado


def test_ajuste_fino_sobrescreve_so_a_etapa_pedida():
    p = P.create_project("fino", level=2, overrides={"sandbox": True})
    assert p.gates == {"plan": False, "sandbox": True, "deliver": True}
    with pytest.raises(ValueError):
        P.update_project("fino", overrides={"voar": True})
    with pytest.raises(ValueError):
        P.update_project("fino", level=9)


def test_requisito_sem_texto_e_recusado():
    with pytest.raises(ValueError):
        P.create_project("x", requirements=[{"text": "  "}])


def test_texto_da_tarefa_leva_requisitos_e_ambiente():
    t = P.create_project("loja", "uma loja", REQ).task_suffix()
    assert "R1: página inicial" in t and "aceite: GET / contém 3 preços" in t and "Dockerfile" in t and "porta 8000" in t
    assert "NÃO rode pip" in t


def _agent_branch(repo, run="r1"):
    """Simula o trabalho de um agente: worktree + branch com um commit."""
    wt = repo.parent / f"wt-{run}"
    subprocess.run(["git", "worktree", "add", "-q", "-b", f"leona/{run}", str(wt), "HEAD"], cwd=repo, check=True)
    (wt / "app.py").write_text("print('oi')\n")
    env = {**__import__("os").environ, **P.GIT_ID}
    subprocess.run(["git", "add", "-A"], cwd=wt, check=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "agente"], cwd=wt, check=True, env=env)
    return {"run_id": run, "branch": f"leona/{run}", "worktree": str(wt)}


def test_entrega_local_mescla_na_main_e_limpa(tmp_path):
    p = P.create_project("ent")
    s = _agent_branch(tmp_path / "home" / "ent")
    msg = P.deliver(p, s)
    assert "mesclado" in msg and (tmp_path / "home" / "ent" / "app.py").exists()
    assert not (tmp_path / "wt-r1").exists()
    assert "leona/r1" not in subprocess.run(["git", "branch"], cwd=p.path, capture_output=True, text=True).stdout


def test_entrega_recusa_main_suja(tmp_path):
    p = P.create_project("suja")
    s = _agent_branch(tmp_path / "home" / "suja")
    (tmp_path / "home" / "suja" / "README.md").write_text("mexi na mão\n")
    with pytest.raises(RuntimeError) as e:
        P.deliver(p, s)
    assert "não commitadas" in str(e.value)


def test_entrega_com_conflito_aborta_e_deixa_a_main_intacta(tmp_path):
    """Dois jobs do mesmo projeto mexem na mesma linha: o segundo não pode deixar a main no meio de um merge."""
    p = P.create_project("conf")
    repo = tmp_path / "home" / "conf"
    env = {**__import__("os").environ, **P.GIT_ID}
    (repo / "app.py").write_text("x = 0\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env); subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True, env=env)

    def job(run, conteudo):
        wt = tmp_path / f"wt-{run}"
        subprocess.run(["git", "worktree", "add", "-q", "-b", f"leona/{run}", str(wt), "HEAD"], cwd=repo, check=True)
        (wt / "app.py").write_text(conteudo)
        subprocess.run(["git", "commit", "-qam", run], cwd=wt, check=True, env=env)
        return {"run_id": run, "branch": f"leona/{run}", "worktree": str(wt)}

    a, b = job("a", "x = 1\n"), job("b", "x = 2\n")
    P.deliver(p, a)
    antes = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout
    with pytest.raises(RuntimeError) as e:
        P.deliver(p, b)
    assert "conflita" in str(e.value) and "intacta" in str(e.value)
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout.strip() == "", "não pode sobrar merge pela metade"
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout == antes
    assert (repo / "app.py").read_text() == "x = 1\n"
