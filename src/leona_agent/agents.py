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


MODEL_OVERRIDE: str | None = None   # usado pelas avaliações para comparar modelos sem mexer nos arquivos


def set_model_override(model: str | None) -> None:
    global MODEL_OVERRIDE
    MODEL_OVERRIDE = model


def load_agent(name: str) -> Agent:
    path = AGENTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"agente '{name}' não existe em {AGENTS_DIR}")
    _, front, body = path.read_text().split("---", 2)
    meta = yaml.safe_load(front)
    if MODEL_OVERRIDE:
        meta = {**meta, "model": MODEL_OVERRIDE}
    return Agent(system=body.strip(), **meta)
