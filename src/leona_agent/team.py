"""Time do projeto: quem trabalha nele, em qual papel, em qual ÁREA do código e com qual MOTOR.

Cada membro é {papel, agente, area: [globs], motor: openhands|nativo}. O gerente do projeto distribui as tarefas
pelo papel/área. A área é trava, não sugestão: depois de cada tarefa, o que o membro mexeu FORA da área dele é
desfeito e o gerente fica sabendo. Motor `openhands` = o OpenHands num container isolado (harness openhands-docker);
`nativo` = o loop de ferramentas da plataforma (ler/escrever/testar, com permissões e auditoria).
"""
import re
from pathlib import Path

from .agents import load_agent

MOTORS = {"openhands": "OpenHands (container isolado, terminal liberado)", "nativo": "Nativo (ferramentas da plataforma)"}
HARNESS_FOR = {"openhands": "openhands-docker"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".next", "dist", "build"}
MAX_SNAPSHOT_FILE = 2_000_000


def normalize(team: list[dict] | None, manager: str = "gerente") -> list[dict]:
    """Valida e limpa o time. Erros em PT-BR, prontos para o painel."""
    out, seen = [], set()
    for i, m in enumerate(team or [], 1):
        agente = str(m.get("agente", "")).strip()
        papel = str(m.get("papel", "")).strip() or agente
        if not agente:
            raise ValueError(f"membro {i} do time está sem gatinho")
        try:
            load_agent(agente)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"membro {i}: o gatinho {agente!r} não existe") from e
        if agente == manager:
            raise ValueError(f"o gerente ({manager}) não pode ser membro do próprio time")
        if agente in seen:
            raise ValueError(f"o gatinho {agente} aparece duas vezes no time")
        seen.add(agente)
        motor = str(m.get("motor", "openhands")).strip()
        if motor not in MOTORS:
            raise ValueError(f"membro {agente}: motor {motor!r} inválido (use {', '.join(MOTORS)})")
        area = m.get("area") or []
        if isinstance(area, str):
            area = [a for a in re.split(r"[,\s]+", area) if a]
        clean = []
        for a in (str(x).strip() for x in area):
            if not a:
                continue
            if ".." in Path(a).parts or a.startswith("/") or a.startswith("~"):
                raise ValueError(f"membro {agente}: área {a!r} precisa ser um caminho relativo dentro do projeto")
            clean.append(a[2:] if a.startswith("./") else a)
        area = clean
        out.append({"papel": papel, "agente": agente, "area": area, "motor": motor})
    return out


def _glob_re(glob: str) -> re.Pattern:
    """`web/**` casa tudo dentro de web/; `*` não atravessa pastas; uma pasta sem curinga vale como `pasta/**`."""
    if not any(c in glob for c in "*?["):   # nome puro: o próprio arquivo OU tudo dentro da pasta com esse nome
        return re.compile(re.escape(glob.rstrip("/")) + r"(?:/.*)?\Z")
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def in_area(path: str, area: list[str]) -> bool:
    """Área vazia = o projeto todo."""
    if not area:
        return True
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return any(_glob_re(g).match(p) for g in area)


def snapshot(root: Path) -> dict[str, bytes]:
    """Foto do conteúdo dos arquivos do worktree (sem .git, node_modules etc.), para desfazer o que sair da área."""
    root = Path(root)
    snap = {}
    for f in root.rglob("*"):
        rel = f.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or not f.is_file() or f.is_symlink():
            continue
        try:
            if f.stat().st_size <= MAX_SNAPSHOT_FILE:
                snap[rel.as_posix()] = f.read_bytes()
        except OSError:
            continue
    return snap


def enforce(root: Path, before: dict[str, bytes], area: list[str]) -> tuple[list[str], list[str]]:
    """Compara com a foto: devolve (mexidos dentro da área, desfeitos por estarem fora). Os de fora voltam ao que eram."""
    root = Path(root)
    after = snapshot(root)
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    inside, reverted = [], []
    for p in changed:
        if in_area(p, area):
            inside.append(p)
            continue
        target = root / p
        if p in before:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(before[p])
        elif target.exists():
            target.unlink()
        reverted.append(p)
    return inside, reverted


def roster_line(m: dict, role: str) -> str:
    area = ", ".join(m["area"]) or "projeto todo"
    return f"- {m['agente']} ({m['papel']}): {role or 'sem descrição'} | área: {area} | motor: {m['motor']}"
