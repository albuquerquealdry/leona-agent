from leona_agent import planner, projetos
from leona_agent.llm import Reply


def test_turn_runs_tools_and_records(team):
    p = projetos.new("Agenda", "mapa")
    seen = {}

    def fake_chat(agent, system, messages, *, tools, call_tool, session):
        seen["system"], seen["messages"] = system, messages
        call_tool("atualizar_resumo", {"objetivo": "guardar contatos"})
        call_tool("salvar_segmento", {"nome": "API", "time": ["biscoito"]})
        call_tool("salvar_segmento", {"nome": "X", "time": ["inexistente"]})   # erro volta para o líder, não derruba
        call_tool("definir_etapa", {"etapa": "escopo"})
        return Reply("Separei em um segmento. Faz sentido?", 0.001, 10, 5)

    out = planner.turn(p["slug"], "quero uma agenda de contatos", chat=fake_chat)
    assert "pipoca (Pipoca), especialidade: front" in seen["system"] and "mapa" not in planner.roster(list(team.values()))
    assert seen["messages"][-1] == {"role": "user", "content": "quero uma agenda de contatos"}
    assert out["resumo"]["objetivo"] == "guardar contatos" and out["etapa"] == "escopo"
    assert [s["nome"] for s in out["segmentos"]] == ["API"]
    last = out["conversa"][-1]
    assert last["quem"] == "lider" and last["texto"].startswith("Separei")
    assert any(a["resultado"].startswith("ERRO") for a in last["acoes"])
    assert projetos.load(p["slug"])["custo"] == 0.001


def test_turn_turns_errors_into_a_message(team):
    p = projetos.new("Agenda", "mapa")

    def broken(*a, **k):
        raise RuntimeError("gateway caiu")

    out = planner.turn(p["slug"], "oi", chat=broken)
    assert "Não consegui responder" in out["conversa"][-1]["texto"]
    assert len(out["conversa"]) == 2


def test_empty_reply_gets_default_text(team):
    p = projetos.new("Agenda", "mapa")
    out = planner.turn(p["slug"], "oi", chat=lambda *a, **k: Reply("", 0, 0, 0))
    assert out["conversa"][-1]["texto"]
