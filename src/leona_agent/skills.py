"""SKILLS: o que o dono ensina aos gatos (runbooks), um arquivo por skill em skills/<id>.md, versionado.

Frontmatter: titulo, descricao, especialidades (lista; vazia = vale para todos os gatos). O corpo é o passo a passo.
Os gatos recebem no prompt as skills da especialidade deles (ex: "como ver a rede da vm-web", "nunca reiniciar o banco
em horário comercial").
"""
import re
from pathlib import Path

import yaml

from .config import ROOT

SKILLS_DIR = ROOT / "skills"
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


def _slug(text: str) -> str:
    t = re.sub(r"[^a-z0-9]+", "-", text.lower().translate(str.maketrans("áàâãéêíóôõúç", "aaaaeeiooouc"))).strip("-")
    return t[:60] or "skill"


def list_skills() -> list[dict]:
    if not SKILLS_DIR.exists():
        return []
    return [load(p.stem) for p in sorted(SKILLS_DIR.glob("*.md"))]


def load(sid: str) -> dict:
    if not ID.match(sid or ""):
        raise ValueError(f"id de skill inválido: {sid!r}")
    path = SKILLS_DIR / f"{sid}.md"
    if not path.exists():
        raise FileNotFoundError(f"skill {sid} não existe")
    _, front, body = path.read_text().split("---", 2)
    meta = yaml.safe_load(front) or {}
    return {"id": sid, "titulo": meta.get("titulo", sid), "descricao": meta.get("descricao", ""),
            "especialidades": list(meta.get("especialidades") or []), "corpo": body.strip()}


def save(body: dict) -> dict:
    from .agents import ESPECIALIDADES
    titulo = str(body.get("titulo", "")).strip()
    if not titulo:
        raise ValueError("dê um título para a skill")
    corpo = str(body.get("corpo", "")).strip()
    if not corpo:
        raise ValueError("escreva o passo a passo da skill")
    esp = [e for e in body.get("especialidades") or [] if e in ESPECIALIDADES]
    sid = str(body.get("id") or _slug(titulo))
    if not ID.match(sid):
        raise ValueError("id inválido")
    if body.get("novo") and (SKILLS_DIR / f"{sid}.md").exists():
        raise ValueError(f"já existe uma skill {sid}")
    front = yaml.safe_dump({"titulo": titulo, "descricao": str(body.get("descricao", "")).strip()[:300],
                            "especialidades": esp}, allow_unicode=True, sort_keys=False)
    SKILLS_DIR.mkdir(exist_ok=True)
    (SKILLS_DIR / f"{sid}.md").write_text(f"---\n{front}---\n\n{corpo[:20000]}\n")
    return load(sid)


def delete(sid: str) -> None:
    load(sid)
    (SKILLS_DIR / f"{sid}.md").unlink()


def for_agent(especialidade: str) -> list[dict]:
    return [s for s in list_skills() if not s["especialidades"] or especialidade in s["especialidades"]]


def prompt_for(especialidade: str, limit: int = 12000) -> str:
    out, used = [], 0
    for s in for_agent(especialidade):
        block = f"### {s['titulo']}\n{s['descricao']}\n{s['corpo']}".strip()
        if used + len(block) > limit:
            out.append(f"### {s['titulo']} (cortada: grande demais para o prompt)")
            continue
        out.append(block)
        used += len(block)
    return "\n\n".join(out)


def export_for(especialidade: str, dest: Path) -> int:
    """Escreve as skills da especialidade no formato nativo do OpenHands (AgentSkills): dest/<id>/SKILL.md.

    O OpenHands lista nome + descrição de cada uma no prompt e só lê o arquivo inteiro quando precisa, então dá para
    ter muitas skills sem encher o contexto."""
    import shutil
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    items = for_agent(especialidade)
    for s in items:
        desc = (s["descricao"] or s["titulo"]).replace("\n", " ")
        front = yaml.safe_dump({"name": s["id"], "description": f"{s['titulo']}: {desc}"[:1000]}, allow_unicode=True, sort_keys=False)
        (dest / s["id"]).mkdir()
        (dest / s["id"] / "SKILL.md").write_text(f"---\n{front}---\n\n# {s['titulo']}\n\n{s['corpo']}\n")
    return len(items)
