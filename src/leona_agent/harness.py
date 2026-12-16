"""Harnesses externos (OpenHands etc.) como passo do fluxo, com comandos de uma lista fixa (harnesses.yaml)."""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

from .agents import Agent
from .config import GATEWAY_KEY, GATEWAY_URL, ROOT
from .keys import key_for

HARNESS_FILE = ROOT / "harnesses.yaml"
MAX_OUTPUT = 4000


class HarnessUnavailable(RuntimeError):
    pass


@dataclass
class Spec:
    name: str
    argv: list[str]
    env: dict[str, str]
    timeout: int
    fail_patterns: tuple = ()


def load_harnesses() -> dict[str, dict]:
    return yaml.safe_load(HARNESS_FILE.read_text()) or {} if HARNESS_FILE.exists() else {}


def resolve(name: str, agent: Agent, task: str, *, gateway_url: str = GATEWAY_URL, table: dict | None = None) -> Spec:
    table = load_harnesses() if table is None else table
    if name not in table:
        raise HarnessUnavailable(f"harness {name!r} não está em harnesses.yaml (disponíveis: {', '.join(table) or 'nenhum'})")
    h = table[name]
    values = {"task": task, "model": agent.model, "gateway_url": gateway_url, "agent_key": key_for(agent.name) or GATEWAY_KEY}
    argv = [part.format(**values) for part in h["command"]]
    exe = shutil.which(argv[0])
    if exe is None:
        raise HarnessUnavailable(f"{argv[0]} não está instalado. Instale com: {h.get('install_hint', 'veja a documentação')}")
    argv[0] = exe
    env = {k: str(v).format(**values) for k, v in (h.get("env") or {}).items()}
    return Spec(name, argv, env, int(h.get("timeout", 600)), tuple(h.get("fail_patterns") or ()))


def run(spec: Spec, cwd: Path) -> tuple[int, str]:
    """Roda o harness no worktree. Ambiente mínimo e HOME descartável: nada do host (chaves, configs) é herdado."""
    with tempfile.TemporaryDirectory(prefix="leona-home-") as home:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "LANG": "C.UTF-8", "TERM": "dumb", **spec.env}
        try:
            r = subprocess.run(spec.argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=spec.timeout)
        except subprocess.TimeoutExpired:
            return 124, f"ERRO: {spec.name} passou de {spec.timeout}s e foi interrompido"
    full = r.stdout + r.stderr
    code = r.returncode
    for pat in spec.fail_patterns:   # falha silenciosa: saiu 0, mas a saída mostra que não funcionou
        m = re.search(pat, full)
        if code == 0 and m:
            code = 1
            full += f"\nERRO detectado pelo leona (padrão {pat!r}): {full[max(0, m.start() - 40): m.end() + 260]}"
    return code, full[-MAX_OUTPUT:]
