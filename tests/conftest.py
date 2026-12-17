"""Todo teste roda com gatos, projetos e chaves numa pasta temporária (nunca mexe nos dados reais)."""
import pytest

from leona_agent import agents, keys, projetos


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(projetos, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(keys, "AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(keys, "KEYS_FILE", tmp_path / "keys.json")
    return tmp_path


@pytest.fixture
def team():
    for d in [dict(name="mapa", papel="lider", especialidade="produto", model="m"),
              dict(name="pipoca", nick="Pipoca", especialidade="front", model="m"),
              dict(name="biscoito", nick="Biscoito", especialidade="back", model="m")]:
        agents.save_agent(agents.validate(d))
    return {a.name: a for a in agents.team()}
