"""Deploy com gate e rollback, testado em repositórios git de mentira (nada do projeto real é tocado)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy.sh"


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def env(tmp_path):
    remote, work, other = tmp_path / "remote.git", tmp_path / "work", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", "-q", str(remote), str(work))
    (work / "scripts").mkdir()
    shutil.copy(SCRIPT, work / "scripts" / "deploy.sh")
    (work / "versao.txt").write_text("1\n")
    git(work, "add", "-A"); git(work, "commit", "-q", "-m", "v1"); git(work, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(other))
    (other / "versao.txt").write_text("2\n")
    git(other, "commit", "-qam", "v2"); git(other, "push", "-q", "origin", "main")
    return work


def deploy(work, **cmds):
    e = {**os.environ, "DEPLOY_GATE_CMD": "true", "DEPLOY_BUILD_CMD": "true", "DEPLOY_RESTART_CMD": "true", "DEPLOY_SMOKE_CMD": "true", **cmds}
    return subprocess.run(["sh", "scripts/deploy.sh"], cwd=work, env=e, capture_output=True, text=True)


def test_deploy_ok_avanca_para_a_nova_versao(env):
    r = deploy(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (env / "versao.txt").read_text() == "2\n" and "deploy concluído" in r.stdout


@pytest.mark.parametrize("etapa,rotulo", [("DEPLOY_GATE_CMD", "gate"), ("DEPLOY_BUILD_CMD", "build"), ("DEPLOY_RESTART_CMD", "reinício"), ("DEPLOY_SMOKE_CMD", "fumaça")])
def test_falha_em_qualquer_etapa_volta_para_a_versao_anterior(env, etapa, rotulo):
    antes = git(env, "rev-parse", "HEAD")
    so_na_v2 = 'test "$(cat versao.txt)" = 1'   # passa na versão antiga, quebra na nova: o rollback precisa conseguir rodar
    r = deploy(env, **{etapa: so_na_v2 if etapa in ("DEPLOY_BUILD_CMD", "DEPLOY_RESTART_CMD") else "false"})
    assert r.returncode == 1, r.stdout + r.stderr
    assert git(env, "rev-parse", "HEAD") == antes and (env / "versao.txt").read_text() == "1\n"
    assert "rollback concluído" in r.stdout and rotulo in r.stdout


def test_sem_novidade_nao_faz_nada(env):
    assert deploy(env).returncode == 0
    r = deploy(env)
    assert r.returncode == 0 and "nada a fazer" in r.stdout


def test_recusa_deploy_com_arquivo_versionado_alterado(env):
    (env / "versao.txt").write_text("sujo\n")
    r = deploy(env)
    assert r.returncode == 3 and "não commitadas" in r.stdout


def test_rollback_que_tambem_falha_avisa_alto(env):
    r = deploy(env, DEPLOY_GATE_CMD="false", DEPLOY_RESTART_CMD="false")
    assert r.returncode == 2 and "ROLLBACK TAMBÉM FALHOU" in r.stdout
