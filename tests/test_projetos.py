import pytest

from leona_agent import projetos as P


def _base(team):
    p = P.new("Agenda de Contatos", "mapa")
    P.atualizar_resumo(p, objetivo="guardar contatos", publico="eu")
    P.salvar_segmento(p, team, nome="API", objetivo="CRUD", time=["biscoito"])
    P.salvar_segmento(p, team, nome="Tela", time=["pipoca"])
    return p


def test_new_slug_unique():
    a, b = P.new("Agenda de Contatos!", "mapa"), P.new("Agenda de Contatos!", "mapa")
    assert a["slug"] == "agenda-de-contatos" and b["slug"] == "agenda-de-contatos-2"
    assert {x["slug"] for x in P.list_all()} == {a["slug"], b["slug"]}


def test_segment_rejects_unknown_cat(team):
    p = P.new("x", "mapa")
    with pytest.raises(ValueError, match="não existe no time"):
        P.salvar_segmento(p, team, nome="API", time=["gato-fantasma"])


def test_cards_and_ready_flow(team):
    p = _base(team)
    assert "segmento S1 (API) sem cards" in P.problemas(p, team)
    P.salvar_card(p, team, segmento="S1", titulo="POST /contatos", criterios=["201 com JSON"], responsavel="biscoito", tamanho="p")
    P.salvar_card(p, team, segmento="S2", titulo="Formulário", criterios=["mostra erro"], responsavel="pipoca", depende_de=["C1"])
    assert P.problemas(p, team) == []
    assert P.marcar_pronto(p, team).startswith("pronto")
    assert p["etapa"] == "pronto" and all(c["status"] == "pronto" for c in p["cards"])
    assert P.ordem(p) == ["C1", "C2"]
    # corrigir o texto de um card que já existe não tira o projeto de pronto
    P.salvar_card(p, team, id="C2", segmento="S2", titulo="Formulário v2", criterios=["x"], responsavel="pipoca", depende_de=["C1"])
    assert p["etapa"] == "pronto"
    # criar um card novo depois de pronto muda o plano: volta para revisão
    P.salvar_card(p, team, segmento="S2", titulo="Extra", criterios=["y"], responsavel="pipoca")
    assert p["etapa"] == "cards" and all(c["status"] == "rascunho" for c in p["cards"])


def test_ready_refuses_with_gaps(team):
    p = _base(team)
    P.salvar_card(p, team, segmento="S1", titulo="sem critério", responsavel="biscoito")
    with pytest.raises(ValueError, match="sem critérios"):
        P.marcar_pronto(p, team)
    assert p["etapa"] != "pronto"


def test_card_validation(team):
    p = _base(team)
    with pytest.raises(ValueError, match="não está no time"):
        P.salvar_card(p, team, segmento="S1", titulo="a", responsavel="mapa")
    with pytest.raises(ValueError, match="segmento S9"):
        P.salvar_card(p, team, segmento="S9", titulo="a")
    with pytest.raises(ValueError, match="dependência"):
        P.salvar_card(p, team, segmento="S1", titulo="a", depende_de=["C7"])


def test_cycle_rejected_and_rolled_back(team):
    p = _base(team)
    P.salvar_card(p, team, segmento="S1", titulo="a")
    P.salvar_card(p, team, segmento="S1", titulo="b", depende_de=["C1"])
    with pytest.raises(ValueError, match="ciclo"):
        P.salvar_card(p, team, id="C1", segmento="S1", titulo="a", depende_de=["C2"])
    assert p["cards"][0]["depende_de"] == []


def test_remove_card_cleans_deps_and_segment_guard(team):
    p = _base(team)
    P.salvar_card(p, team, segmento="S1", titulo="a")
    P.salvar_card(p, team, segmento="S1", titulo="b", depende_de=["C1"])
    with pytest.raises(ValueError, match="ainda tem cards"):
        P.remover_segmento(p, "S1")
    P.remover_card(p, "C1")
    assert p["cards"][0]["depende_de"] == []


def test_ready_stage_only_via_marcar_pronto(team):
    p = _base(team)
    with pytest.raises(ValueError):
        P.definir_etapa(p, "pronto")


def test_load_rejects_bad_slug():
    with pytest.raises(ValueError):
        P.load("../../etc")


def test_create_with_explicit_new_ids_keeps_deps(team):
    p = _base(team)
    P.salvar_card(p, team, id="C1", segmento="S1", titulo="a")
    P.salvar_card(p, team, id="C2", segmento="S2", titulo="b", depende_de=["C1"])
    assert [(c["id"], c["depende_de"]) for c in p["cards"]] == [("C1", []), ("C2", ["C1"])]
    with pytest.raises(ValueError, match="id inválido"):
        P.salvar_card(p, team, id="card-x", segmento="S1", titulo="c")
    P.salvar_segmento(p, team, id="S5", nome="Deploy")
    assert p["segmentos"][-1]["id"] == "S5"
