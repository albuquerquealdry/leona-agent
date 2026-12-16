"""Os testes NUNCA tocam no cofre de credenciais nem no banco de auditoria reais."""
import pytest


@pytest.fixture(autouse=True)
def isolar_cofre_e_auditoria(tmp_path, monkeypatch):
    monkeypatch.setenv("LEONA_CONNECTIONS_FILE", str(tmp_path / "cofre" / "connections.json"))
    monkeypatch.setenv("LEONA_TOOLS_DB", str(tmp_path / "tools.db"))
    monkeypatch.setenv("LEONA_BOARD_DB", str(tmp_path / "board.db"))
