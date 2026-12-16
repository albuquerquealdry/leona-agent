"""Harness externo: lista fixa de comandos, ambiente mínimo, custo pela chave do agente. Usa um harness falso (script)."""
import os
import stat

import pytest

from leona_agent import dev, harness
from leona_agent.agents import load_agent
from leona_agent.flow import parse_flow


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    """Um 'openhands' falso: escreve um arquivo no cwd e imprime as variáveis que recebeu."""
    exe = tmp_path / "fakehands"
    exe.write_text('#!/bin/sh\necho "feito" > saida.txt\necho "MODEL=$LLM_MODEL BASE=$LLM_BASE_URL KEY=$LLM_API_KEY SEGREDO=${LITELLM_MASTER_KEY:-vazio} TASK=$1"\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    return exe


TABLE = {"fake": {"command": ["fakehands", "{task}"], "env": {"LLM_MODEL": "openai/{model}", "LLM_BASE_URL": "{gateway_url}", "LLM_API_KEY": "{agent_key}"}, "timeout": 20,
                  "install_hint": "instale o fakehands"}}


def test_resolve_usa_modelo_e_gateway_do_agente(fake_bin):
    spec = harness.resolve("fake", load_agent("dev-coder"), "faça X", gateway_url="http://gw/v1", table=TABLE)
    assert spec.env["LLM_MODEL"] == "openai/gemini-flash" and spec.env["LLM_BASE_URL"] == "http://gw/v1" and spec.argv[1] == "faça X"


def test_harness_fora_da_lista_e_recusado():
    with pytest.raises(harness.HarnessUnavailable) as e:
        harness.resolve("rm-rf", load_agent("dev-coder"), "x", table=TABLE)
    assert "harnesses.yaml" in str(e.value)


def test_binario_ausente_explica_como_instalar(monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    with pytest.raises(harness.HarnessUnavailable) as e:
        harness.resolve("fake", load_agent("dev-coder"), "x", table=TABLE)
    assert "instale o fakehands" in str(e.value)


def test_roda_no_worktree_sem_vazar_segredos_do_host(fake_bin, tmp_path, monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "segredo-do-host")
    spec = harness.resolve("fake", load_agent("dev-coder"), "tarefa", gateway_url="http://gw/v1", table=TABLE)
    work = tmp_path / "wt"; work.mkdir()
    code, out = harness.run(spec, work)
    assert code == 0 and (work / "saida.txt").exists()
    assert "SEGREDO=vazio" in out and "segredo-do-host" not in out and "MODEL=openai/gemini-flash" in out


def test_passo_harness_no_fluxo_registra_custo_pela_chave(fake_bin, tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "load_harnesses", lambda: TABLE)
    f = parse_flow("start: h\nsteps:\n  h: {type: harness, harness: fake, agent: dev-coder, next: t}\n  t: {type: tests, on_pass: end, on_fail: h}\n")
    gastos = iter([1.00, 1.25])  # antes e depois
    monkeypatch.setattr(dev, "spend_of", lambda name: next(gastos))

    class Ws:
        workdir, root = ".", tmp_path
        def list_files(self, p="."): return ""
        def run_tests(self): return True, "1 passed"
        def diff(self): return ""

    (tmp_path / "wt").mkdir(exist_ok=True)
    monkeypatch.setattr(harness, "run", lambda spec, cwd, log_path=None: (0, "ok"))
    monkeypatch.setattr(harness, "resolve", lambda *a, **k: harness.Spec("fake", ["x"], {}, 5))
    final = dev.build_dev_graph(Ws(), f).invoke({"run_id": "t", "task": "x", "plan": "", "tests_ok": False, "test_output": "", "review": "", "approved": False,
        "iteration": 0, "steps": 0, "notes": {}, "max_iterations": 3, "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []})
    assert final["tests_ok"] and abs(final["cost_by_agent"]["dev-coder"] - 0.25) < 1e-9


def test_fluxo_com_harness_inexistente_nao_valida():
    with pytest.raises(ValueError) as e:
        parse_flow("start: h\nsteps:\n  h: {type: harness, harness: nao-existe, agent: dev-coder, next: end}\n")
    assert "harnesses.yaml" in str(e.value)


def test_saida_zero_com_erro_no_json_conta_como_falha(tmp_path, monkeypatch):
    """O OpenHands real sai com 0 mesmo quando o modelo recusa a chamada. A saída entrega o erro."""
    exe = tmp_path / "fakehands"
    exe.write_text('#!/bin/sh\necho \'{"source": "environment", "code": "LLMBadRequestError", "detail": "gemini does not support parameters"}\'\nexit 0\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    table = {"f": {"command": ["fakehands"], "fail_patterns": ['"code": "[A-Za-z]*Error']}}
    spec = harness.resolve("f", load_agent("dev-coder"), "x", table=table)
    work = tmp_path / "wt"; work.mkdir()
    code, out = harness.run(spec, work)
    assert code == 1 and "ERRO detectado pelo leona" in out and "LLMBadRequestError" in out


def test_harness_real_do_repo_valida_e_aponta_o_fluxo_certo():
    from leona_agent.flow import load_flow
    assert load_flow("dev-openhands").steps["coder"]["harness"] == "openhands"
    assert "authlib" in harness.load_harnesses()["openhands"]["install_hint"]
