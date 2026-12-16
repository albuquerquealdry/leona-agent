

def test_cliente_tem_teto_de_tempo_e_nao_repete_sozinho():
    """Sem isso a biblioteca espera 600 s e repete 2x por conta própria: um job fica 30 min pendurado num provider lento."""
    from leona_agent import llm
    from leona_agent.agents import load_agent
    llm._clients.clear()
    c = llm._client_for(load_agent("planner"))
    assert c.max_retries == 0 and float(c.timeout) <= 300


def test_cota_esgotada_explica_quando_volta():
    from leona_agent.worker import explain
    msg = explain(RuntimeError("RateLimitError 429 You exceeded your current quota ... free_tier ... Please retry in 9h17m4.6s"))
    assert "cota" in msg and "9h17min" in msg
