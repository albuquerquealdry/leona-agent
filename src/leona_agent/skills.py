"""SKILLS: o que o dono ensina aos gatos (runbooks), um arquivo por skill em skills/<id>.md, versionado.

Frontmatter: titulo, descricao (quando usar). O corpo é o passo a passo. O dono dá cada skill a gatos específicos na
tela Gatos (campo `skills` do gato); a skill só vale para quem a recebeu.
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
    return {"id": sid, "titulo": meta.get("titulo", sid), "descricao": meta.get("descricao", ""), "corpo": body.strip()}


def save(body: dict) -> dict:
    titulo = str(body.get("titulo", "")).strip()
    if not titulo:
        raise ValueError("dê um título para a skill")
    corpo = str(body.get("corpo", "")).strip()
    if not corpo:
        raise ValueError("escreva o passo a passo da skill")
    sid = str(body.get("id") or _slug(titulo))
    if not ID.match(sid):
        raise ValueError("id inválido")
    if body.get("novo") and (SKILLS_DIR / f"{sid}.md").exists():
        raise ValueError(f"já existe uma skill {sid}")
    front = yaml.safe_dump({"titulo": titulo, "descricao": str(body.get("descricao", "")).strip()[:300]},
                           allow_unicode=True, sort_keys=False)
    SKILLS_DIR.mkdir(exist_ok=True)
    (SKILLS_DIR / f"{sid}.md").write_text(f"---\n{front}---\n\n{corpo[:20000]}\n")
    return load(sid)


def users(sid: str) -> list[str]:
    from .agents import list_agents
    return [a.name for a in list_agents() if sid in a.skills]


def list_with_users() -> list[dict]:
    return [{**s, "gatos": users(s["id"])} for s in list_skills()]


def delete(sid: str) -> None:
    load(sid)
    who = users(sid)
    if who:
        raise ValueError(f"a skill está com: {', '.join(who)}. Tire dela na tela Gatos antes de apagar.")
    (SKILLS_DIR / f"{sid}.md").unlink()


def for_agent(agent) -> list[dict]:
    """As skills que o dono deu para este gato (ignora id que sumiu)."""
    out = []
    for sid in getattr(agent, "skills", None) or []:
        try:
            out.append(load(sid))
        except (FileNotFoundError, ValueError):
            pass
    return out


def prompt_for(agent, limit: int = 12000) -> str:
    out, used = [], 0
    for s in for_agent(agent):
        block = f"### {s['titulo']}\n{s['descricao']}\n{s['corpo']}".strip()
        if used + len(block) > limit:
            out.append(f"### {s['titulo']} (cortada: grande demais para o prompt)")
            continue
        out.append(block)
        used += len(block)
    return "\n\n".join(out)


def export_for(agent, dest: Path) -> int:
    """Escreve as skills do gato no formato nativo do OpenHands (AgentSkills): dest/<id>/SKILL.md.

    O OpenHands lista nome + descrição de cada uma no prompt e só lê o arquivo inteiro quando precisa, então dá para
    ter muitas skills sem encher o contexto."""
    import shutil
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    items = for_agent(agent)
    for s in items:
        desc = (s["descricao"] or s["titulo"]).replace("\n", " ")
        front = yaml.safe_dump({"name": s["id"], "description": f"{s['titulo']}: {desc}"[:1000]}, allow_unicode=True, sort_keys=False)
        (dest / s["id"]).mkdir()
        (dest / s["id"] / "SKILL.md").write_text(f"---\n{front}---\n\n# {s['titulo']}\n\n{s['corpo']}\n")
    return len(items)


def set_cats(sid: str, gatos: list) -> dict:
    """Define quais gatos têm esta skill (tela Skills). Mexe só no campo `skills` de cada gato."""
    from .agents import list_agents, save_agent, validate, to_dict
    load(sid)
    want = {str(g) for g in gatos or []}
    names = {a.name for a in list_agents()}
    unknown = want - names
    if unknown:
        raise ValueError(f"gato que não existe: {', '.join(sorted(unknown))}")
    for a in list_agents():
        has = sid in a.skills
        if (a.name in want) != has:
            new = [*a.skills, sid] if a.name in want else [x for x in a.skills if x != sid]
            save_agent(validate({**to_dict(a), "skills": new}))
    return {**load(sid), "gatos": users(sid)}
