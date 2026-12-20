from leona_agent import agents, catalogo


def test_catalog_is_consistent():
    c = catalogo.load()
    rules = {r["id"] for r in c["regras"]}
    jeitos = {j["id"] for j in c["jeitos"]}
    assert len(rules) == len(c["regras"]) and len(jeitos) == len(c["jeitos"])
    assert len(c["nomes"]) >= 10
    ids = set()
    for m in c["modelos"]:
        assert m["id"] not in ids
        ids.add(m["id"])
        assert m["papel"] in agents.PAPEIS and m["especialidade"] in agents.ESPECIALIDADES, m["id"]
        assert m["jeito"] in jeitos and set(m["regras"]) <= rules, m["id"]
        cat = m["cat"]
        assert cat["shape"] in agents.CAT_SHAPES and cat["pattern"] in agents.CAT_PATTERNS and cat["accessory"] in agents.CAT_ACCESSORIES
    assert {"sre", "front", "back", "lider-produto"} <= ids
