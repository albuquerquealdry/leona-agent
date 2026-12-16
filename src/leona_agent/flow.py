"""Definição de fluxo em YAML (flows/*.yaml), validada antes de virar grafo."""
from dataclasses import dataclass, field

import yaml

from .config import ROOT

FLOWS_DIR = ROOT / "flows"
ROUTES = {"plan": ("next",), "code": ("next",), "tests": ("on_pass", "on_fail"), "review": ("on_approve", "on_reject")}
NEEDS_AGENT = {"plan", "code", "review"}


@dataclass
class Flow:
    name: str
    start: str
    steps: dict[str, dict]
    max_iterations: int = 4
    max_cost_usd: float = 0.30
    raw: str = field(default="", repr=False)


def parse_flow(text: str) -> Flow:
    from .agents import load_agent

    data = yaml.safe_load(text) or {}
    steps = data.get("steps") or {}
    errors = []
    if data.get("start") not in steps:
        errors.append(f"'start' ({data.get('start')!r}) não é um passo")
    for name, st in steps.items():
        kind = st.get("type")
        if kind not in ROUTES:
            errors.append(f"{name}: tipo {kind!r} inválido (use {', '.join(ROUTES)})")
            continue
        if kind in NEEDS_AGENT:
            try:
                load_agent(st.get("agent", ""))
            except Exception:  # noqa: BLE001
                errors.append(f"{name}: agente {st.get('agent')!r} não existe em agents/")
        for route in ROUTES[kind]:
            target = st.get(route)
            if target != "end" and target not in steps:
                errors.append(f"{name}.{route}: destino {target!r} não existe (use um passo ou 'end')")
    if errors:
        raise ValueError("fluxo inválido:\n- " + "\n- ".join(errors))
    lim = data.get("limits") or {}
    return Flow(name=data.get("name", "dev"), start=data["start"], steps=steps, raw=text,
                max_iterations=int(lim.get("max_iterations", 4)), max_cost_usd=float(lim.get("max_cost_usd", 0.30)))


def load_flow(name: str = "dev") -> Flow:
    path = FLOWS_DIR / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"fluxo '{name}' não existe em {FLOWS_DIR}")
    return parse_flow(path.read_text())
