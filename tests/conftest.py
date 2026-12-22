"""Todo teste roda com gatos, projetos e chaves numa pasta temporária (nunca mexe nos dados reais)."""
import pytest

from leona_agent import agente, agents, alvos, ambiente, aprovacoes, apps, ferramentas, chat, execucao, iac, keys, openhands, ops, projetos, skills


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(projetos, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(execucao, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(chat, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(apps, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(execucao, "PROJECTS_DIR", tmp_path / "leona-projects")
    monkeypatch.setattr(openhands, "check", lambda: None)
    monkeypatch.setattr(keys, "spend_of", lambda name: 0.0)
    monkeypatch.setattr(keys, "AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(keys, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(ops, "DATA_DIR", tmp_path / "dados")
    monkeypatch.setattr(ops, "OPS_DIR", tmp_path / "ops")
    monkeypatch.setattr(ops, "KEY", tmp_path / "ops" / "leona_ops_ed25519")
    monkeypatch.setattr(ops, "KNOWN", tmp_path / "ops" / "known_hosts")
    aprovacoes.use_memory()
    monkeypatch.setattr(ambiente, "DATA_DIR", tmp_path / "dados")

    def _sem_rede(*a, **k):
        raise ValueError("teste: sem acesso a alvo de verdade")
    monkeypatch.setattr(alvos, "_pve", _sem_rede)               # nenhum teste fala com um Proxmox de verdade
    monkeypatch.setattr(alvos, "_url_status", lambda url: None)
    ferramentas.use_inprocess()
    agente.use_memory()
    monkeypatch.setenv("LEONA_TELEMETRIA", "0")      # testes nunca mandam trace para o Langfuse de verdade
    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "skills")
    monkeypatch.setattr(alvos, "VAULT", tmp_path / "ops" / "cofre.json")
    monkeypatch.setattr(alvos, "INFO", {})
    monkeypatch.setattr(iac, "DATA_DIR", tmp_path / "dados")
    return tmp_path


@pytest.fixture
def team():
    for d in [dict(name="mapa", papel="lider", especialidade="produto", model="m"),
              dict(name="pipoca", nick="Pipoca", especialidade="front", model="m"),
              dict(name="biscoito", nick="Biscoito", especialidade="back", model="m")]:
        agents.save_agent(agents.validate(d))
    return {a.name: a for a in agents.team()}
