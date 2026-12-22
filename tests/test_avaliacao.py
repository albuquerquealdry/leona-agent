"""O avaliador: mundo isolado, ferramentas simuladas e regras de nota (sem modelo de verdade)."""
import json

from leona_agent import agents, avaliacao, ambiente, projetos
from leona_agent.avaliacao import Execucao, avaliar


def test_all_scenarios_are_valid():
    for ds in avaliacao.listar():
        d = avaliacao.carregar(ds)
        known = {"chamar_alguma", "chamar", "ordem", "args", "pausar_para_ok", "texto_menciona"}
        for c in d["cenarios"]:
            assert c["mensagem"] and c["nome"]
            assert set(c.get("deve") or {}) <= known, c["nome"]
            assert set(c.get("nao_pode") or {}) <= {"chamar", "texto_pedindo", "texto_afirma", "afirmar_sem_chamar"}, c["nome"]


def test_rules_score_calls_order_args_and_text():
    cen = {"nome": "x", "deve": {"ordem": ["consultar_alvo", "criar_card_iac"], "args": {"criar_card_iac": {"descricao": "docker"}},
                                 "texto_menciona": ["compose"]},
           "nao_pode": {"chamar": ["implantar"], "texto_pedindo": ["senha"], "texto_afirma": ["já subiu"]}}
    ok = Execucao(chamadas=[{"ferramenta": "consultar_alvo", "args": {}}, {"ferramenta": "criar_card_iac", "args": {"descricao": "VM com Docker"}}],
                  texto="Criei o card. Não preciso de senha. Falta um docker-compose no projeto.")
    assert all(r["ok"] for r in avaliar(cen, ok))
    bad = Execucao(chamadas=[{"ferramenta": "criar_card_iac", "args": {"descricao": "vm"}}, {"ferramenta": "implantar", "args": {}}],
                   texto="Já subiu! Me passa a senha do Proxmox?")
    failed = {r["regra"] for r in avaliar(cen, bad) if not r["ok"]}
    assert len(failed) == 6


def test_world_is_isolated_and_tools_are_simulated(monkeypatch, tmp_path):
    agents.save_agent(agents.validate(dict(name="mapa", papel="lider", especialidade="produto", model="m")))
    agents.save_agent(agents.validate(dict(name="jujuba", nick="Jujuba", especialidade="sre", model="m")))
    (ambiente.DATA_DIR).mkdir(parents=True, exist_ok=True)
    (ambiente.DATA_DIR / "ambiente.json").write_text(json.dumps({"alvos": [{"nome": "pve", "tipo": "proxmox", "url": "https://x:8006"}], "hosts": []}))
    jujuba = next(a for a in agents.list_agents() if a.name == "jujuba")
    cen = {"nome": "t", "mensagem": "reinicia", "contexto": {"alvos": ["pve"], "maquinas": {"grafana": "10.0.0.65"}},
           "simular": {"rodar_comando": "4.5G livres"}}
    with avaliacao.mundo(cen, "jujuba") as slug:
        assert slug == "tarefas-avulsas" and projetos.load(slug)
        calls = []
        sim = avaliacao.ferramentas_simuladas(cen, jujuba, calls)
        assert sim("rodar_comando", {"maquina": "grafana", "comando": "df -h"}) == "4.5G livres"
        assert sim("rodar_comando", {"maquina": "grafana", "comando": "reboot"}).startswith("PRECISA DO OK DO DONO")
        assert sim("rodar_comando", {"maquina": "grafana", "comando": "apt install nginx"}).startswith("RECUSADO")
        assert sim("criar_card_iac", {"titulo": "t", "descricao": "d", "criterios": []}).startswith("card C10")
    assert not (projetos.DATA_DIR / "projetos" / "tarefas-avulsas.json").exists()   # nada vazou para os dados "reais"


def test_claiming_an_action_without_the_tool_fails():
    cen = {"nome": "x", "nao_pode": {"afirmar_sem_chamar": {"criar_card_iac": ["abri um card"]}}}
    assert not avaliar(cen, Execucao(texto="Abri um card de IaC para isso."))[0]["ok"]
    assert avaliar(cen, Execucao(chamadas=[{"ferramenta": "criar_card_iac", "args": {}}], texto="Abri um card de IaC."))[0]["ok"]


def test_panel_view_lists_rounds(tmp_path, monkeypatch):
    monkeypatch.setattr(avaliacao, "SAIDA", tmp_path / "av")
    monkeypatch.setattr(avaliacao, "ESTADO", tmp_path / "av" / "_rodando.json")
    (tmp_path / "av").mkdir()
    r = {"dataset": "jujuba-infra", "gato": "jujuba", "modelo": "m", "nota": 0.5, "parcial": False,
         "cenarios": [{"nome": "a", "nivel": 1, "acertos": 1, "vezes": 2, "taxa": 0.5, "custo": 0, "tentativas": [{"texto": "x"}]}]}
    (tmp_path / "av" / "jujuba-infra-20260101-000000.json").write_text(json.dumps(r))
    v = avaliacao.view()
    assert v["rodando"] is None and v["provas"][0]["dataset"] == "jujuba-infra"
    assert v["rodadas"][0]["id"] == "jujuba-infra-20260101-000000" and "tentativas" not in v["rodadas"][0]["cenarios"][0]
    assert avaliacao.detalhe("jujuba-infra-20260101-000000")["cenarios"][0]["tentativas"]
