"""Definição de fluxo em YAML (flows/*.yaml), validada antes de virar grafo.

Tipos de passo:
  plan    agente escreve o plano                       -> next
  code    agente com ferramentas altera o worktree     -> next
  harness harness externo (ex: openhands, de harnesses.yaml) altera o worktree, com o modelo e a chave do `agent` -> next
  tests   roda o pytest (sem modelo)                   -> on_pass / on_fail
  manager um GERENTE quebra o pedido em tarefas num quadro, distribui para o `team`, revisa e pede refação -> next
            team: [agentes] ou `projeto` (usa o time do projeto, com papel/área/motor)   max_rounds: rodadas de gestão (padrão 4)   max_tasks: tarefas no quadro (padrão 8)
  guardian o GUARDIÃO confere a definição de pronto das diretrizes (sem modelo) -> on_pass / on_fail
  sandbox constrói e sobe o app do projeto em Docker (sem modelo); se falhar, o log volta ao coder -> on_pass / on_fail
  review  agente aprova ou reprova o diff              -> on_approve / on_reject
  agent   passo genérico: qualquer agente, qualquer contexto
            include:     o que ele recebe (plan, test_output, review, diff, notes.<saida>)
            instruction: texto extra para este passo
            output:      nome onde o resultado fica guardado (vira notes.<output>)
            verdict:     true => ele aprova/reprova (1ª linha 'VEREDITO: APROVADO|REPROVADO')
                         e as rotas passam a ser on_approve / on_reject; senão, next
"""
import re
from dataclasses import dataclass, field

import yaml

from .config import ROOT

FLOWS_DIR = ROOT / "flows"
BASE_ROUTES = {"guardian": ("on_pass", "on_fail"), "manager": ("next",), "sandbox": ("on_pass", "on_fail"), "plan": ("next",), "code": ("next",), "harness": ("next",), "tests": ("on_pass", "on_fail"), "review": ("on_approve", "on_reject")}
NEEDS_AGENT = {"plan", "code", "review", "agent", "harness", "manager"}
INCLUDES = {"plan", "test_output", "review", "diff"}
FLOW_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def routes_for(step: dict) -> tuple[str, ...]:
    if step.get("type") == "agent":
        return ("on_approve", "on_reject") if step.get("verdict") else ("next",)
    return BASE_ROUTES.get(step.get("type"), ())


@dataclass
class Flow:
    name: str
    start: str
    steps: dict[str, dict]
    max_iterations: int = 4
    max_cost_usd: float = 0.30
    max_steps: int = 40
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
        if kind not in BASE_ROUTES and kind != "agent":
            errors.append(f"{name}: tipo {kind!r} inválido (use plan, code, tests, review ou agent)")
            continue
        if kind in NEEDS_AGENT:
            try:
                load_agent(st.get("agent", ""))
            except Exception:  # noqa: BLE001
                errors.append(f"{name}: agente {st.get('agent')!r} não existe em agents/")
        if kind == "harness":
            from .harness import load_harnesses
            if st.get("harness") not in load_harnesses():
                errors.append(f"{name}: harness {st.get('harness')!r} não está em harnesses.yaml")
        if kind == "manager":
            team = st.get("team") or []
            if team == "projeto":   # o time vem do projeto (projects/<nome>.yaml), resolvido na hora de rodar
                team = []
            elif not team:
                errors.append(f"{name}: o gerente precisa de um time (team: [agentes] ou team: projeto)")
            for member in team:
                if member == st.get("agent"):
                    errors.append(f"{name}: o gerente não pode estar no próprio time")
                    continue
                try:
                    load_agent(member)
                except Exception:  # noqa: BLE001
                    errors.append(f"{name}: membro do time {member!r} não existe em agents/")
        for item in st.get("include", []) or []:
            if item not in INCLUDES and not str(item).startswith("notes."):
                errors.append(f"{name}.include: {item!r} inválido (use {', '.join(sorted(INCLUDES))} ou notes.<saida>)")
        for route in routes_for(st):
            target = st.get(route)
            if target != "end" and target not in steps:
                errors.append(f"{name}.{route}: destino {target!r} não existe (use um passo ou 'end')")
    if errors:
        raise ValueError("fluxo inválido:\n- " + "\n- ".join(errors))
    lim = data.get("limits") or {}
    return Flow(name=data.get("name", "dev"), start=data["start"], steps=steps, raw=text,
                max_iterations=int(lim.get("max_iterations", 4)), max_cost_usd=float(lim.get("max_cost_usd", 0.30)),
                max_steps=int(lim.get("max_steps", 40)))


def flow_path(name: str):
    if not FLOW_NAME.fullmatch(name):
        raise ValueError("nome de fluxo inválido (use letras minúsculas, números e hífen)")
    return FLOWS_DIR / f"{name}.yaml"


def load_flow(name: str = "dev") -> Flow:
    path = flow_path(name)
    if not path.exists():
        raise FileNotFoundError(f"fluxo '{name}' não existe em {FLOWS_DIR}")
    return parse_flow(path.read_text())


def list_flows() -> list[str]:
    return sorted(p.stem for p in FLOWS_DIR.glob("*.yaml"))
