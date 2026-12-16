"""Um agente é um arquivo em agents/<nome>.md: frontmatter YAML + prompt de sistema."""
from dataclasses import dataclass, field

import yaml

from .config import AGENTS_DIR

TOOL_NAMES = ["list_files", "read_file", "write_file", "run_tests"]


@dataclass(frozen=True)
class Agent:
    name: str
    model: str
    system: str
    max_tokens: int = 4000
    temperature: float = 0.2
    budget_usd: float = 0.05          # teto por rodada (aplicado no código)
    daily_budget_usd: float = 0.50    # teto por dia (aplicado pelo gateway, com chave virtual própria)
    role: str = ""                    # uma frase: o que este gatinho faz
    tools: list = field(default_factory=list)   # ferramentas permitidas (vazio = só conversa)
    cat: dict = field(default_factory=dict)     # aparência no painel: color, accessory, stripes
    profile: dict = field(default_factory=dict) # como ele trabalha, montado por cliques no painel (objetivo, tom, formato, regras...)
    grants: list = field(default_factory=list)  # permissões: [{tool, policy: allow|ask|deny, connection, scope, limit_per_job}]
    nick: str = ""                    # apelido que aparece no escritório (ex: Biscoito)
    personality: str = ""             # jeito de trabalhar, em uma ou duas frases (vai no prompt e na ficha do gato)
    memory: list = field(default_factory=list)  # o que ele lembra (fatos curtos); entra no contexto de cada tarefa


MODEL_OVERRIDE: str | None = None   # usado pelas avaliações para comparar modelos sem mexer nos arquivos


def set_model_override(model: str | None) -> None:
    global MODEL_OVERRIDE
    MODEL_OVERRIDE = model


def effective_grants(agent: "Agent") -> list[dict]:
    """Permissões em vigor: `tools` (lista simples antiga, vale como 'permitir') + `grants` (completas). `grants` vence."""
    out = {n: {"tool": n, "policy": "allow", "connection": None, "scope": {}} for n in agent.tools}
    for g in agent.grants:
        out[g["tool"]] = {"tool": g["tool"], "policy": g.get("policy", "allow"), "connection": g.get("connection"),
                          "scope": g.get("scope") or {}, "limit_per_job": g.get("limit_per_job")}
    return list(out.values())


def load_agent(name: str) -> Agent:
    path = AGENTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"agente '{name}' não existe em {AGENTS_DIR}")
    _, front, body = path.read_text().split("---", 2)
    meta = yaml.safe_load(front)
    if MODEL_OVERRIDE:
        meta = {**meta, "model": MODEL_OVERRIDE}
    return Agent(system=body.strip(), **meta)
