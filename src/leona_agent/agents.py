"""Um agente é um arquivo em agents/<nome>.md: frontmatter YAML + prompt de sistema."""
from dataclasses import dataclass
import yaml

from .config import AGENTS_DIR


@dataclass(frozen=True)
class Agent:
    name: str
    model: str
    system: str
    max_tokens: int = 4000
    temperature: float = 0.2
    budget_usd: float = 0.05          # teto por rodada (aplicado no código)
    daily_budget_usd: float = 0.50    # teto por dia (aplicado pelo gateway, com chave virtual própria)


def load_agent(name: str) -> Agent:
    path = AGENTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"agente '{name}' não existe em {AGENTS_DIR}")
    _, front, body = path.read_text().split("---", 2)
    meta = yaml.safe_load(front)
    return Agent(system=body.strip(), **meta)
