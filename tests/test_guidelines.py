"""Diretrizes e o Guardião: a trava automática da definição de pronto."""
from pathlib import Path

import pytest

from leona_agent import dev, guidelines
from leona_agent.flow import parse_flow
from leona_agent.llm import Reply


def diff_de(arquivos: dict[str, list[str]], removidas: dict[str, list[str]] | None = None) -> str:
    out = []
    for f, linhas in arquivos.items():
        out += [f"diff --git a/{f} b/{f}", f"--- a/{f}", f"+++ b/{f}", "@@ -0,0 +1 @@"] + [f"+{l}" for l in linhas]
        out += [f"-{l}" for l in (removidas or {}).get(f, [])]
    return "\n".join(out)


@pytest.fixture
def proj(tmp_path):
    (tmp_path / "README.md").write_text("# Projeto\n\nO que é, como rodar e como testar o projeto.\n")
    return tmp_path


def test_encontra_segredos_so_nas_linhas_adicionadas():
    d = diff_de({"config.py": ["TOKEN = 'ghp_" + "a" * 36 + "'", "KEY = 'AIza" + "b" * 35 + "'", "password = 'minhasenha123'", "x = 1"]},
                removidas={"config.py": ["OLD = 'ghp_" + "c" * 36 + "'"]})
    achados = guidelines.scan_secrets(d)
    assert any("GitHub" in a for a in achados) and any("Google" in a for a in achados) and any("senha" in a for a in achados)
    assert guidelines.scan_secrets(diff_de({"a.py": ["def soma(a, b):", "    return a + b", "token = os.environ['TOKEN']"]})) == []


def test_checagens_passam_quando_tudo_esta_certo(proj):
    d = diff_de({"app.py": ["def f(): return 1"], "tests/test_app.py": ["def test_f(): assert f() == 1"]})
    r = guidelines.check(proj, d, tests_ok=True)
    assert all(x["ok"] for x in r) and {x["id"] for x in r} == {"testes_passando", "readme", "sem_segredos", "teste_para_codigo_novo", "max_linhas_alteradas"}


@pytest.mark.parametrize("cenario,id_esperado", [
    ("sem_readme", "readme"), ("codigo_sem_teste", "teste_para_codigo_novo"), ("segredo", "sem_segredos"), ("testes_falhando", "testes_passando"), ("grande", "max_linhas_alteradas")])
def test_cada_falha_e_apontada_com_motivo(proj, cenario, id_esperado):
    d, tests_ok = diff_de({"app.py": ["x = 1"], "tests/test_app.py": ["def test(): pass"]}), True
    if cenario == "sem_readme":
        (proj / "README.md").unlink()
    if cenario == "codigo_sem_teste":
        d = diff_de({"app.py": ["x = 1"]})
    if cenario == "segredo":
        d = diff_de({"app.py": ["api_key = 'sk-" + "z" * 30 + "'"], "tests/test_app.py": ["def test(): pass"]})
    if cenario == "testes_falhando":
        tests_ok = False
    if cenario == "grande":
        d = diff_de({"app.py": ["x = 1"] * 1300, "tests/test_app.py": ["def test(): pass"]})
    falhas = [x for x in guidelines.check(proj, d, tests_ok) if not x["ok"]]
    assert [f["id"] for f in falhas] == [id_esperado] and falhas[0]["detail"]


def test_projeto_sobrescreve_os_limites_da_casa(proj):
    (proj / "diretrizes.yaml").write_text("definicao_de_pronto:\n  changelog: true\n  readme: false\n  coisa_inventada: true\n")
    r = guidelines.rules_for(proj)
    assert r["changelog"] is True and r["readme"] is False and "coisa_inventada" not in r
    falhas = [x["id"] for x in guidelines.check(proj, diff_de({"app.py": ["x"], "tests/test_a.py": ["y"]}), True) if not x["ok"]]
    assert falhas == ["changelog"]


def test_contexto_junta_casa_projeto_e_definicao_de_pronto(proj):
    (proj / "AGENTS.md").write_text("Use FastAPI. Porta 8000.")
    c = guidelines.context(proj)
    assert "Diretrizes da casa" in c and "Use FastAPI" in c and "Definição de pronto" in c and "Nenhum segredo no código" in c


def test_sem_testes_no_fluxo_a_checagem_de_testes_nao_aparece(proj):
    assert "testes_passando" not in {x["id"] for x in guidelines.check(proj, "", tests_ok=None)}


# ---- o passo Guardião dentro do fluxo ----
FLOW = parse_flow("""start: c
steps:
  c: {type: code, agent: dev-coder, next: t}
  t: {type: tests, on_pass: g, on_fail: c}
  g: {type: guardian, on_pass: end, on_fail: c}
""")


def test_guardiao_devolve_ao_coder_com_a_lista_e_libera_quando_corrigido(proj, monkeypatch):
    diffs = iter([diff_de({"app.py": ["chave = 'AIza" + "k" * 35 + "'"], "tests/test_app.py": ["t"]}),
                  diff_de({"app.py": ["chave = os.environ['CHAVE']"], "tests/test_app.py": ["t"]})])

    class Ws:
        workdir, root = ".", proj
        def list_files(self, p="."): return ""
        def run_tests(self): return True, "ok"
        def diff(self): return next(diffs)

    msgs = []
    monkeypatch.setattr(dev, "ask_tools", lambda a, m, **k: (msgs.append(m), Reply("feito", 0.0, 1, 1))[1])
    st = {"run_id": "r", "task": "t", "plan": "p", "tests_ok": False, "test_output": "", "review": "", "approved": False, "iteration": 0, "steps": 0,
          "notes": {}, "paused_at": "", "gates_passed": [], "sandbox_ok": True, "sandbox_log": "", "sandbox_url": "", "guard_ok": True, "guard_report": "",
          "max_iterations": 4, "max_cost_usd": 1.0, "cost_usd": 0.0, "cost_by_agent": {}, "transcript": []}
    r = dev.build_dev_graph(Ws(), FLOW).invoke(st)
    assert r["guard_ok"] and len(msgs) == 2
    assert "GUARDIÃO devolveu" in msgs[1] and "chave do Google" in msgs[1] and "GUARDIÃO" not in msgs[0]
    assert [t["agent"] for t in r["transcript"]].count("guardiao") == 2


def test_diretrizes_da_casa_existem_e_sao_validas():
    assert "Diretrizes da casa" in guidelines.house_text()
    assert guidelines.house_rules()["sem_segredos"] is True
