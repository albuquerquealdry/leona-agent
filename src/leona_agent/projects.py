"""Projetos: cadastro versionado (projects/<nome>.yaml) + repositório git próprio em ~/leona-projects/<nome>.

O cadastro guarda requisitos, ambiente (porta do sandbox) e autonomia. O código do app mora no repositório
do projeto, fora do leona-agent, e os agentes só trabalham em worktrees dele (nunca direto na main).
"""
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import team as team_mod
from .config import ROOT

PROJECTS_DIR = ROOT / "projects"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
GATES = ("plan", "sandbox", "deliver")
GATE_LABEL = {"plan": "aprovar o plano", "sandbox": "subir o sandbox", "deliver": "aprovar a entrega"}
# True = o gatinho PARA e espera a sua aprovação nesta etapa
LEVELS = {
    0: {"plan": True, "sandbox": True, "deliver": True},
    1: {"plan": True, "sandbox": False, "deliver": True},
    2: {"plan": False, "sandbox": False, "deliver": True},
    3: {"plan": False, "sandbox": False, "deliver": False},
}
LEVEL_LABEL = {0: "Assistido", 1: "Plano aprovado", 2: "Até o sandbox", 3: "Até a entrega"}
PORT_RANGE = range(8100, 8200)
GIT_ID = {"GIT_AUTHOR_NAME": "leona-agent", "GIT_AUTHOR_EMAIL": "leona-agent@localhost",
          "GIT_COMMITTER_NAME": "leona-agent", "GIT_COMMITTER_EMAIL": "leona-agent@localhost"}


def projects_home() -> Path:
    return Path(os.environ.get("LEONA_PROJECTS_HOME") or Path.home() / "leona-projects")


@dataclass
class Project:
    name: str
    path: str
    port: int
    description: str = ""
    requirements: list[dict] = field(default_factory=list)
    level: int = 1
    overrides: dict = field(default_factory=dict)
    flow: str = "projeto"
    remote: str | None = None
    manager: str = "gerente"
    team: list[dict] = field(default_factory=list)   # [{papel, agente, area: [globs], motor}] ver team.py

    @property
    def gates(self) -> dict[str, bool]:
        return {**LEVELS[self.level], **{k: bool(v) for k, v in self.overrides.items() if k in GATES}}

    def task_suffix(self) -> str:
        reqs = "\n".join(f"- {r['id']}: {r['text']}" + (f" (aceite: {r['accept']})" if r.get("accept") else "") for r in self.requirements) or "- (sem requisitos cadastrados)"
        return (f"\n\n## Projeto \"{self.name}\"\n{self.description}\n\n## Requisitos (cada um precisa de pelo menos um teste automatizado)\n{reqs}\n\n"
                "## Ambiente\nO app roda num container Docker (sandbox local). Crie um `Dockerfile` na raiz do projeto: o app deve escutar em "
                "0.0.0.0 na porta 8000 e `GET /` deve responder 200. Use dependências leves (imagens `-slim` ou `-alpine`). "
                "Os testes ficam em `tests/` e rodam com pytest. As dependências do `requirements.txt` (mais o pytest) já são instaladas pela plataforma "
                "antes dos testes: NÃO rode pip nem instale pacotes dentro dos testes ou do código.")

    def as_dict(self) -> dict:
        return {"name": self.name, "description": self.description, "path": self.path, "port": self.port, "level": self.level,
                "overrides": self.overrides, "flow": self.flow, "remote": self.remote, "requirements": self.requirements,
                "manager": self.manager, "team": self.team}


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **GIT_ID})
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def _normalize_requirements(reqs: list[dict]) -> list[dict]:
    out = []
    for i, r in enumerate(reqs or [], 1):
        text = str(r.get("text", "")).strip()
        if not text:
            raise ValueError(f"o requisito {i} está sem texto")
        out.append({"id": str(r.get("id") or f"R{i}"), "text": text, "accept": str(r.get("accept", "")).strip()})
    return out


def _check(level: int, overrides: dict) -> None:
    if level not in LEVELS:
        raise ValueError("nível de autonomia deve ser 0, 1, 2 ou 3")
    bad = [k for k in overrides if k not in GATES]
    if bad:
        raise ValueError(f"etapa desconhecida em overrides: {', '.join(bad)} (use {', '.join(GATES)})")


def _file(name: str) -> Path:
    if not NAME_RE.fullmatch(name):
        raise ValueError("nome inválido (use letras minúsculas, números e hífen)")
    return PROJECTS_DIR / f"{name}.yaml"


def list_projects() -> list[Project]:
    return [load_project(p.stem) for p in sorted(PROJECTS_DIR.glob("*.yaml"))] if PROJECTS_DIR.exists() else []


def load_project(name: str) -> Project:
    f = _file(name)
    if not f.exists():
        raise FileNotFoundError(f"projeto '{name}' não existe")
    return Project(**yaml.safe_load(f.read_text()))


def save_project(p: Project) -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    _file(p.name).write_text(yaml.safe_dump(p.as_dict(), sort_keys=False, allow_unicode=True))


def free_port() -> int:
    used = {p.port for p in list_projects()}
    for port in PORT_RANGE:
        if port not in used:
            return port
    raise RuntimeError("não há porta livre para o sandbox")


def create_project(name: str, description: str = "", requirements: list[dict] | None = None, level: int = 1,
                   overrides: dict | None = None, flow: str | None = None, team: list[dict] | None = None, manager: str = "gerente") -> Project:
    f = _file(name)
    if f.exists():
        raise ValueError(f"já existe o projeto {name}")
    overrides = overrides or {}
    _check(level, overrides)
    reqs = _normalize_requirements(requirements or [])
    members = team_mod.normalize(team, manager)
    flow = flow or ("projeto-time" if members else "projeto")
    path = projects_home() / name
    if path.exists() and any(path.iterdir()):
        raise ValueError(f"a pasta {path} já existe e não está vazia")
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "README.md").write_text(f"# {name}\n\n{description}\n")
    (path / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n.venv/\nnode_modules/\n")
    (path / "REQUISITOS.md").write_text("# Requisitos\n\n" + "\n".join(f"- **{r['id']}**: {r['text']}" + (f"  \n  Aceite: {r['accept']}" if r["accept"] else "") for r in reqs) + "\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "projeto criado pelo leona-agent")
    p = Project(name=name, path=str(path), port=free_port(), description=description, requirements=reqs, level=level, overrides=overrides, flow=flow,
                manager=manager, team=members)
    save_project(p)
    return p


def update_project(name: str, *, description: str | None = None, requirements: list[dict] | None = None, level: int | None = None,
                   overrides: dict | None = None, team: list[dict] | None = None, flow: str | None = None) -> Project:
    p = load_project(name)
    if team is not None:
        p.team = team_mod.normalize(team, p.manager)
        if flow is None and p.flow in ("projeto", "projeto-time"):   # fluxo padrão acompanha: com time, gerente distribui
            p.flow = "projeto-time" if p.team else "projeto"
    if flow is not None:
        from .flow import load_flow
        load_flow(flow)   # valida antes de gravar
        p.flow = flow
    if description is not None:
        p.description = description
    if requirements is not None:
        p.requirements = _normalize_requirements(requirements)
    if level is not None or overrides is not None:
        p.level = p.level if level is None else int(level)
        p.overrides = p.overrides if overrides is None else overrides
        _check(p.level, p.overrides)
    save_project(p)
    return p


def deliver(p: Project, summary: dict) -> str:
    """Entrega do trabalho do agente. Sem remoto: mescla a branch na main do projeto e limpa. (Com remoto: ainda não implementado.)"""
    if p.remote:
        raise NotImplementedError("entrega por PR em projeto com remoto ainda não existe; use a entrega local")
    repo, branch = Path(p.path), summary["branch"]
    if _git(repo, "status", "--porcelain"):
        raise RuntimeError(f"a main de {p.name} tem alterações não commitadas; commite ou descarte antes de entregar")
    if _git(repo, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        raise RuntimeError(f"o repositório de {p.name} não está na branch main")
    try:
        _git(repo, "merge", "--no-ff", "-m", f"leona {summary['run_id']}: entrega", branch)
    except RuntimeError as e:   # conflito: desfaz o merge pela metade e deixa a main exatamente como estava
        subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True, env={**os.environ, **GIT_ID})
        raise RuntimeError(
            f"A entrega conflita com a main de {p.name}: outro trabalho já entregue mexeu nas mesmas linhas. A main ficou intacta. "
            "Descarte este job e peça de novo (botão de resposta) para o gatinho refazer em cima da main atual.") from e
    sha = _git(repo, "rev-parse", "--short", "HEAD")
    subprocess.run(["git", "worktree", "remove", "--force", summary["worktree"]], cwd=repo, capture_output=True)
    subprocess.run(["git", "branch", "-d", branch], cwd=repo, capture_output=True)
    return f"mesclado na main de {p.name} (commit {sha})"
