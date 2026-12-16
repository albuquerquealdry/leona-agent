"""Valida infra/gateway/config.yaml sem precisar do Docker: fallbacks apontam para modelos que existem e não fazem laço."""
from pathlib import Path

import yaml

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "infra" / "gateway" / "config.yaml").read_text())
MODELS = {m["model_name"] for m in CFG["model_list"]}


def test_todo_fallback_aponta_para_modelo_existente():
    for rule in CFG["router_settings"]["fallbacks"]:
        for origem, destinos in rule.items():
            assert origem in MODELS
            assert destinos and all(d in MODELS for d in destinos), f"{origem} -> {destinos}"
            assert origem not in destinos


def test_ha_retentativas_e_timeout():
    r = CFG["router_settings"]
    assert r["num_retries"] >= 1 and r["timeout"] > 0


def test_todo_modelo_dos_agentes_existe_no_gateway():
    from leona_agent.agents import load_agent
    from leona_agent.config import AGENTS_DIR
    for p in AGENTS_DIR.glob("*.md"):
        assert load_agent(p.stem).model in MODELS, p.stem
