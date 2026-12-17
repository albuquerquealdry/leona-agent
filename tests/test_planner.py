from leona_agent import planner, projetos
from leona_agent.llm import Reply


def test_turn_runs_tools_and_records(team):
    p = projetos.new("Agenda", "mapa")
    seen = {}

    def fake_chat(agent, system, messages, *, tools, call_tool, session):
        seen.setdefault("system", system)
        seen.setdefault("messages", messages)
        seen["calls"] = seen.get("calls", 0) + 1
        if seen["calls"] > 1:                      # a segunda chamada é o aviso dos erros de ferramenta
            assert "deram erro" in messages[-1]["content"]
            return Reply("Separei em um segmento; o X não deu (gato inexistente). Faz sentido?", 0.001, 0, 0)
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
    assert projetos.load(p["slug"])["custo"] == 0.002      # resposta + a correção depois do erro de ferramenta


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


def test_claim_without_tool_gets_a_second_chance(team):
    p = projetos.new("Agenda", "mapa")
    calls = []

    def fake(agent, system, messages, *, tools, call_tool, session):
        calls.append(messages[-1]["content"])
        if len(calls) == 1:
            return Reply("Ajustei o objetivo do S1!", 0.001, 0, 0)        # mentira: não chamou ferramenta
        call_tool("atualizar_resumo", {"objetivo": "agenda local"})
        return Reply("Agora sim, atualizei o objetivo.", 0.001, 0, 0)

    out = planner.turn(p["slug"], "muda o objetivo", chat=fake)
    assert len(calls) == 2 and "aviso do sistema" in calls[1]
    assert out["resumo"]["objetivo"] == "agenda local" and out["conversa"][-1]["texto"].startswith("Agora sim")


def test_leader_status_is_spelled_out_and_memory_tools(team):
    from leona_agent import agents
    p = projetos.new("Agenda", "mapa")
    projetos.atualizar_resumo(p, objetivo="x")
    projetos.salvar_segmento(p, team, nome="API", time=["biscoito"])
    projetos.salvar_card(p, team, segmento="S1", titulo="API", criterios=["ok"], responsavel="biscoito")
    projetos.marcar_pronto(p, team)
    projetos.save(p)
    sysmsg = planner.system_for(agents.load_agent("mapa"), list(team.values()), p)
    assert "na fila (ainda não começou)" in sysmsg and "NUNCA diga que fez" in sysmsg
    log = []
    call = planner.make_call_tool(p, team, log, "mapa")
    call("lembrar", {"fato": "Projetos não têm paleta fixa"})
    assert "Projetos não têm paleta fixa" in agents.load_agent("mapa").memory
    call("esquecer", {"trecho": "paleta fixa"})
    assert agents.load_agent("mapa").memory == []
    assert call("esquecer", {"trecho": "não existe"}).startswith("ERRO")
