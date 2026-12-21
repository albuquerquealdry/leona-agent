"""AMBIENTE GERAL: alvos de IaC (ex: o Proxmox de casa) e máquinas cadastrados UMA vez, valendo para todos os projetos.

Cada projeto herda o ambiente geral e pode ter coisas próprias por cima (mesmo nome = a do projeto vale). Assim um gato
de ops consegue atender "sobe um grafana no proxmox" em qualquer projeto, inclusive no projeto fixo "Tarefas avulsas".
Guardado em dados/ambiente.json; os segredos dos alvos gerais ficam no mesmo cofre, na chave GERAL.
"""
import json

from . import projetos
from .config import DATA_DIR

GERAL = "_geral"
AVULSO = "tarefas-avulsas"


def _file():
    return DATA_DIR / "ambiente.json"


def geral() -> dict:
    f = _file()
    data = json.loads(f.read_text()) if f.exists() else {}
    return {"slug": GERAL, "ambiente": {"alvos": data.get("alvos", []), "hosts": data.get("hosts", [])}}


def ctx(slug: str) -> dict:
    """O 'dono' do inventário: um projeto, ou o ambiente geral."""
    return geral() if slug == GERAL else projetos.load(slug)


def save_ctx(p: dict) -> None:
    if p["slug"] == GERAL:
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(p["ambiente"], ensure_ascii=False, indent=2))
    else:
        projetos.save(p)


def own(p: dict, key: str) -> list[dict]:
    return (p.get("ambiente") or {}).get(key) or []


def merged(p: dict, key: str) -> list[dict]:
    """Os itens do projeto + os do ambiente geral que o projeto não sobrescreveu (marcados com origem='geral')."""
    mine = own(p, key)
    if p.get("slug") == GERAL:
        return mine
    names = {x["nome"] for x in mine}
    return mine + [{**x, "origem": "geral"} for x in own(geral(), key) if x["nome"] not in names]


def ensure_avulso() -> str | None:
    """Projeto fixo para pedidos fora de projeto ("@jujuba sobe um grafana"): sempre pronto, sem plano a fazer."""
    from .agents import list_agents
    try:
        projetos.load(AVULSO)
        return AVULSO
    except FileNotFoundError:
        pass
    lideres = [a.name for a in list_agents() if a.papel == "lider"]
    if not lideres:
        return None
    p = projetos.new("Tarefas avulsas", lideres[0])
    assert p["slug"] == AVULSO, p["slug"]
    p["resumo"]["objetivo"] = "Pedidos soltos para os gatos, fora de um projeto (ex: subir um serviço no Proxmox)."
    p["resumo"]["notas"] = "Projeto fixo do leona. Os gatos criam os próprios cards aqui quando o dono pede algo direto."
    p["etapa"] = "pronto"
    projetos.save(p)
    return AVULSO
