import pytest
import yaml

from leona_agent import agents, provedores

CONFIG = """model_list:
  - model_name: mock
    litellm_params:
      model: openai/mock
  # >>> modelos (gerenciado pelo painel: tela Modelos)
  - model_name: gemini-flash
    litellm_params:
      model: gemini/gemini-2.5-flash
      api_key: os.environ/GEMINI_API_KEY
  # <<< modelos

router_settings:
  fallbacks:
    - gemini-flash: [gemini-next]
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text(CONFIG)
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=abc\nOPENROUTER_API_KEY=\n")
    monkeypatch.setattr(provedores, "CONFIG", path)
    monkeypatch.setattr(provedores, "ENV_FILE", env)
    return path


def test_add_and_remove_keeps_rest_of_file(cfg):
    r = provedores.add({"provider": "openrouter", "id": "z-ai/glm-5.3:free"})
    assert r["nome"] == "or-glm-5.3-free"
    assert "OPENROUTER_API_KEY" in r["aviso"]           # chave vazia no .env
    data = yaml.safe_load(cfg.read_text())
    assert [m["model_name"] for m in data["model_list"]] == ["mock", "gemini-flash", "or-glm-5.3-free"]
    assert data["model_list"][2]["litellm_params"] == {"model": "openrouter/z-ai/glm-5.3:free",
                                                       "api_key": "os.environ/OPENROUTER_API_KEY"}
    assert data["router_settings"]["fallbacks"]       # o resto do arquivo fica intacto
    assert provedores.models()[1]["gratis"] is True
    provedores.remove("or-glm-5.3-free")
    assert [m["nome"] for m in provedores.models()] == ["gemini-flash"]


def test_validation_and_in_use(cfg):
    with pytest.raises(ValueError):
        provedores.add({"provider": "nada", "id": "x"})
    with pytest.raises(ValueError):
        provedores.add({"provider": "gemini", "id": "gemini-2.5-pro", "nome": "Com Espaço"})
    with pytest.raises(ValueError):
        provedores.add({"provider": "gemini", "id": "gemini-2.5-pro", "nome": "gemini-flash"})
    with pytest.raises(ValueError, match="fallbacks"):
        provedores.remove("gemini-flash")
    provedores.add({"provider": "gemini", "id": "gemini-2.5-pro", "nome": "gemini-pro"})
    agents.save_agent(agents.validate(dict(name="pipoca", model="gemini-pro")))
    with pytest.raises(ValueError, match="pipoca"):
        provedores.remove("gemini-pro")


def test_key_set_never_exposes_value(cfg):
    ps = {p["id"]: p for p in provedores.providers()}
    assert ps["gemini"]["chave_ok"] is True and ps["openrouter"]["chave_ok"] is False
    assert "abc" not in str(ps)


def test_apply_refuses_while_card_runs(cfg):
    with pytest.raises(ValueError, match="card"):
        provedores.apply(busy=True)


def test_set_key_writes_env_and_never_returns_it(cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(provedores, "check_key", lambda prov, v: calls.append(prov))
    monkeypatch.setattr(provedores, "apply", lambda busy: {"ok": True})
    r = provedores.set_key("openrouter", "sk-or-v1-abcdef123456", busy=False)
    assert "sk-or" not in str(r) and calls == ["openrouter"]
    env = provedores.ENV_FILE.read_text()
    assert "OPENROUTER_API_KEY=sk-or-v1-abcdef123456" in env and "GEMINI_API_KEY=abc" in env
    assert oct(provedores.ENV_FILE.stat().st_mode)[-3:] == "600"
    assert {p["id"]: p["chave_ok"] for p in provedores.providers()}["openrouter"] is True
    with pytest.raises(ValueError):
        provedores.set_key("openrouter", "abc\nEVIL=1", busy=False)     # sem injetar linha no .env
    provedores.set_key("openrouter", "", busy=True)                    # apagar não confere no provider
    assert "OPENROUTER_API_KEY=\n" in provedores.ENV_FILE.read_text() and calls == ["openrouter"]
    with pytest.raises(ValueError, match="em uso"):
        provedores.set_key("gemini", "", busy=True)                    # gemini-flash está nos fallbacks
    assert "GEMINI_API_KEY=abc" in provedores.ENV_FILE.read_text()


def test_reserve(cfg):
    cfg.write_text(cfg.read_text().replace("    - gemini-flash: [gemini-next]\n",
        "    # >>> reservas (gerenciado pelo painel: tela Modelos)\n    - gemini-flash: [gemini-next]\n    # <<< reservas\n"))
    provedores.add({"provider": "openrouter", "id": "z-ai/glm-5.3:free"})
    provedores.add({"provider": "openrouter", "id": "openrouter/free", "nome": "or-free-auto"})
    provedores.set_reserve("or-glm-5.3-free", "or-free-auto")
    assert provedores.reserves() == {"gemini-flash": "gemini-next", "or-glm-5.3-free": "or-free-auto"}
    with pytest.raises(ValueError):
        provedores.set_reserve("or-glm-5.3-free", "or-glm-5.3-free")
    with pytest.raises(ValueError, match="em uso"):
        provedores.remove("or-free-auto")
    provedores.set_reserve("or-glm-5.3-free", None)
    assert provedores.reserves() == {"gemini-flash": "gemini-next"}
    assert yaml.safe_load(cfg.read_text())["router_settings"]["fallbacks"] == [{"gemini-flash": ["gemini-next"]}]
