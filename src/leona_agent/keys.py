"""Uma chave virtual do gateway por agente, com budget diário. O gateway corta sozinho quando estoura."""
import json
import os

import requests

from .agents import Agent
from .config import AGENTS_DIR, GATEWAY_KEY, GATEWAY_URL, RUNS_DIR, ROOT  # noqa: F401
from .agents import load_agent

KEYS_FILE = RUNS_DIR / "agent-keys.json"
_BASE = GATEWAY_URL.rsplit("/v1", 1)[0]


def _hdr() -> dict:
    return {"Authorization": f"Bearer {GATEWAY_KEY}", "Content-Type": "application/json"}


def load_keys() -> dict[str, str]:
    return json.loads(KEYS_FILE.read_text()) if KEYS_FILE.exists() else {}


def key_for(agent_name: str) -> str | None:
    return load_keys().get(agent_name)


def _save(keys: dict[str, str]) -> None:
    KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEYS_FILE.write_text(json.dumps(keys, indent=2))
    os.chmod(KEYS_FILE, 0o600)


def sync_agent(agent: Agent, keys: dict[str, str]) -> str:
    """Cria a chave do agente ou atualiza budget/modelo da existente. Devolve 'criada' ou 'atualizada'."""
    body = {"max_budget": agent.daily_budget_usd, "budget_duration": "1d", "models": [agent.model]}
    existing = keys.get(agent.name)
    if existing:
        r = requests.post(f"{_BASE}/key/update", headers=_hdr(), json={"key": existing, **body}, timeout=15)
        if r.status_code == 200:
            return "atualizada"
    r = requests.post(f"{_BASE}/key/generate", headers=_hdr(), json={"key_alias": f"agent-{agent.name}", **body}, timeout=15)
    r.raise_for_status()
    keys[agent.name] = r.json()["key"]
    return "criada"


def sync_all() -> dict[str, str]:
    keys = load_keys()
    out = {}
    for path in sorted(AGENTS_DIR.glob("*.md")):
        agent = load_agent(path.stem)
        out[agent.name] = sync_agent(agent, keys)
    _save(keys)
    return out


def spend_of(agent_name: str) -> float:
    """Gasto acumulado da chave virtual do agente no gateway (0 se não houver chave ou o gateway não responder)."""
    key = key_for(agent_name)
    if not key:
        return 0.0
    try:
        r = requests.get(f"{_BASE}/key/info", headers=_hdr(), params={"key": key}, timeout=10)
        return float(r.json()["info"].get("spend") or 0.0) if r.status_code == 200 else 0.0
    except Exception:  # noqa: BLE001
        return 0.0
