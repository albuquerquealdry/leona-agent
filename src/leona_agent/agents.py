"""Um agente (gato) é um arquivo em agents/<nome>.md: frontmatter YAML + instruções extras dele.

Dois papéis:
- lider: conversa com o dono e monta o projeto (ideia, segmentos, time, cards).
- time:  executa os cards (por enquanto só aparece para o líder saber com quem pode contar).
"""
import re
from dataclasses import asdict, dataclass, field

import yaml

from .config import AGENTS_DIR

PAPEIS = ("lider", "time")
ESPECIALIDADES = ("produto", "front", "back", "fullstack", "mobile", "dados", "infra", "qa", "design", "docs", "sre", "redes")
OPS = ("sre", "redes")     # time de operações: mexe nas máquinas do projeto (ops.py)
CAT_SHAPES = ("sitting", "round", "box", "pointy")
CAT_PATTERNS = ("none", "spots", "stripes", "patch")
CAT_ACCESSORIES = ("none", "glasses", "headphones", "magnifier", "monocle", "hat", "bow", "scarf", "bell", "star")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
DEFAULT_CAT = {"shape": "sitting", "pattern": "none", "accessory": "none"}


@dataclass(frozen=True)
class Agent:
    name: str
    model: str
    nick: str = ""
    papel: str = "time"
    especialidade: str = "fullstack"
    role: str = ""                     # uma frase: o que ele faz
    personality: str = ""              # jeito dele (vai no prompt)
    system: str = ""                   # instruções extras (vai no prompt)
    memory: list = field(default_factory=list)
    temperature: float = 0.3
    max_tokens: int = 6000
    budget_usd: float = 0.05           # teto por mensagem (aplicado no código)
    daily_budget_usd: float = 1.0      # teto por dia (aplicado pelo gateway, chave virtual própria)
    cat: dict = field(default_factory=lambda: dict(DEFAULT_CAT))
    skills: list = field(default_factory=list)   # ids em skills/<id>.md que o dono deu para este gato
    capacidades: list = field(default_factory=list)   # o que ele pode fazer (capacidades.py); vazio = padrão da especialidade

    @property
    def display(self) -> str:
        return self.nick or self.name


FIELDS = [f for f in Agent.__dataclass_fields__ if f != "system"]


def _path(name: str):
    return AGENTS_DIR / f"{name}.md"


def load_agent(name: str) -> Agent:
    if not NAME.match(name or ""):
        raise ValueError(f"nome de agente inválido: {name!r}")
    path = _path(name)
    if not path.exists():
        raise FileNotFoundError(f"agente '{name}' não existe")
    _, front, body = path.read_text().split("---", 2)
    meta = {k: v for k, v in (yaml.safe_load(front) or {}).items() if k in FIELDS}
    return Agent(system=body.strip(), **meta)


def list_agents() -> list[Agent]:
    return [load_agent(p.stem) for p in sorted(AGENTS_DIR.glob("*.md"))]


def team() -> list[Agent]:
    return [a for a in list_agents() if a.papel == "time"]


def validate(data: dict) -> Agent:
    """Monta um Agent a partir do formulário do painel, recusando o que não faz sentido."""
    name = str(data.get("name", "")).strip().lower()
    if not NAME.match(name):
        raise ValueError("o nome técnico usa só letras minúsculas, números e hífen (ex: gato-front)")
    if not str(data.get("model", "")).strip():
        raise ValueError("escolha o cérebro (modelo) do gato")
    papel = data.get("papel", "time")
    if papel not in PAPEIS:
        raise ValueError(f"papel inválido: {papel}")
    esp = str(data.get("especialidade", "fullstack"))
    if esp not in ESPECIALIDADES:
        raise ValueError(f"especialidade inválida: {esp}")
    cat = {**DEFAULT_CAT, **(data.get("cat") or {})}
    if cat["shape"] not in CAT_SHAPES or cat["pattern"] not in CAT_PATTERNS or cat["accessory"] not in CAT_ACCESSORIES:
        raise ValueError("aparência inválida")
    memory = [str(m).strip()[:300] for m in (data.get("memory") or []) if str(m).strip()][:30]
    from . import skills as _skills
    known = {x["id"] for x in _skills.list_skills()}
    wanted = [str(x) for x in (data.get("skills") or [])]
    missing = [x for x in wanted if x not in known]
    if missing:
        raise ValueError(f"skill que não existe: {', '.join(missing)}")
    agent_skills = list(dict.fromkeys(wanted))
    from . import capacidades as _caps
    caps = [str(c) for c in (data.get("capacidades") or [])]
    bad = [c for c in caps if c not in _caps.BY_ID]
    if bad:
        raise ValueError(f"capacidade que não existe: {', '.join(bad)}")
    try:
        temperature = min(1.0, max(0.0, float(data.get("temperature", 0.3))))
        daily = min(20.0, max(0.01, float(data.get("daily_budget_usd", 1.0))))
    except (TypeError, ValueError) as e:
        raise ValueError("temperatura e orçamento precisam ser números") from e
    return Agent(
        name=name, model=str(data["model"]).strip(), nick=str(data.get("nick", "")).strip()[:40] or name,
        papel=papel, especialidade=esp, role=str(data.get("role", "")).strip()[:200],
        personality=str(data.get("personality", "")).strip()[:600], system=str(data.get("system", "")).strip()[:6000],
        memory=memory, temperature=temperature, daily_budget_usd=daily,
        cat={k: cat[k] for k in DEFAULT_CAT}, skills=agent_skills, capacidades=list(dict.fromkeys(caps)),
    )


def save_agent(agent: Agent) -> None:
    meta = {k: v for k, v in asdict(agent).items() if k != "system"}
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    _path(agent.name).write_text("---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n" + agent.system + "\n")


def delete_agent(name: str) -> None:
    if not NAME.match(name or ""):
        raise ValueError("nome inválido")
    _path(name).unlink(missing_ok=True)


def to_dict(agent: Agent) -> dict:
    return asdict(agent)
