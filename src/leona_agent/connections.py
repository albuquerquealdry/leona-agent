"""Conexões: o cofre de credenciais. Cada conexão é um nome + tipo + segredo.

O segredo fica FORA do repositório (~/.config/leona-agent/connections.json, permissão 600) e nunca sai por API: a tela só
vê os 4 últimos caracteres. A ferramenta recebe o segredo na hora da chamada; o modelo nunca o vê.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

import requests

TYPES = {"github": "Token do GitHub (fine-grained, só os repositórios necessários)", "bearer": "Token genérico (cabeçalho Authorization: Bearer)"}
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


def _path() -> Path:
    return Path(os.environ.get("LEONA_CONNECTIONS_FILE") or Path.home() / ".config" / "leona-agent" / "connections.json")


def _load() -> dict:
    p = _path()
    return json.loads(p.read_text()) if p.exists() else {}


def _save(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2))
    os.chmod(p, 0o600)


def public() -> list[dict]:
    return [{"name": n, "type": c["type"], "hint": "••••" + c["secret"][-4:], "note": c.get("note", ""), "created": c.get("created", "")} for n, c in sorted(_load().items())]


def upsert(name: str, type_: str, secret: str, note: str = "") -> None:
    if not NAME_RE.fullmatch(name):
        raise ValueError("nome inválido (use letras minúsculas, números e hífen)")
    if type_ not in TYPES:
        raise ValueError(f"tipo inválido (use {', '.join(TYPES)})")
    data = _load()
    secret = secret.strip()
    if not secret and name in data:   # editar sem trocar o segredo
        secret = data[name]["secret"]
    if len(secret) < 8:
        raise ValueError("o segredo parece curto demais")
    data[name] = {"type": type_, "secret": secret, "note": note[:200], "created": data.get(name, {}).get("created") or datetime.now().isoformat(timespec="seconds")}
    _save(data)


def delete(name: str) -> None:
    data = _load()
    if name not in data:
        raise ValueError("conexão inexistente")
    del data[name]
    _save(data)


def exists(name: str) -> bool:
    return name in _load()


def type_of(name: str) -> str | None:
    return (_load().get(name) or {}).get("type")


def secret_of(name: str) -> str | None:
    return (_load().get(name) or {}).get("secret")


def test(name: str) -> dict:
    c = _load().get(name)
    if not c:
        raise ValueError("conexão inexistente")
    if c["type"] != "github":
        return {"ok": True, "detail": "salva (este tipo não tem teste automático)"}
    try:
        r = requests.get("https://api.github.com/user", timeout=15, headers={"Authorization": f"Bearer {c['secret']}", "User-Agent": "leona-agent"})
    except requests.RequestException as e:
        return {"ok": False, "detail": f"sem rede: {type(e).__name__}"}
    if r.status_code != 200:
        return {"ok": False, "detail": f"o GitHub recusou o token ({r.status_code})"}
    return {"ok": True, "detail": f"conectado como {r.json().get('login')}"}


def first_of_type(type_: str) -> str | None:
    """Nome da primeira conexão do tipo (ex: a do GitHub usada pela plataforma para abrir PR e ler issues)."""
    return next((n for n, c in sorted(_load().items()) if c["type"] == type_), None)
