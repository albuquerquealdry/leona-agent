"""Projeto em planejamento: o que o líder e o dono montam juntos, por etapas.

  ideia  -> o que é, para quem, qual problema, o que fica de fora
  escopo -> segmentos (partes entregáveis do projeto)
  time   -> quem do time cuida de cada segmento e o que falta no time
  cards  -> cards pequenos, cada um com responsável, critérios de aceite e dependências
  pronto -> revisado: os cards ficam prontos para o time executar

Tudo fica em dados/projetos/<slug>.json (ignorado pelo git). As funções daqui são as únicas que mudam
o projeto; o líder chega nelas pelas ferramentas (planner.py) e o painel pelo /api.
"""
import json
import re
import unicodedata
from datetime import datetime

from .config import DATA_DIR

ETAPAS = ("ideia", "escopo", "time", "cards", "pronto")
TAMANHOS = ("P", "M", "G")
RESUMO = ("problema", "objetivo", "publico", "stack", "fora_do_escopo", "notas")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


def _dir():
    d = DATA_DIR / "projetos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "projeto"


def new(nome: str, lider: str) -> dict:
    nome = (nome or "").strip() or "Projeto sem nome"
    base = slugify(nome)
    slug, n = base, 2
    while (_dir() / f"{slug}.json").exists():
        slug, n = f"{base}-{n}", n + 1
    p = {"slug": slug, "nome": nome[:80], "lider": lider, "etapa": "ideia", "criado": _now(), "atualizado": _now(),
         "resumo": {k: "" for k in RESUMO}, "segmentos": [], "lacunas": [], "cards": [], "conversa": [], "custo": 0.0}
    save(p)
    return p


def load(slug: str) -> dict:
    if not SLUG.match(slug or ""):
        raise ValueError("projeto inválido")
    path = _dir() / f"{slug}.json"
    if not path.exists():
        raise FileNotFoundError(f"projeto '{slug}' não existe")
    return json.loads(path.read_text())


def save(p: dict) -> None:
    p["atualizado"] = _now()
    path = _dir() / f"{p['slug']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2))
    tmp.replace(path)


def list_all() -> list[dict]:
    out = []
    for path in _dir().glob("*.json"):
        if path.name.endswith(".exec.json"):     # estado da execução (execucao.py), não é um projeto
            continue
        p = json.loads(path.read_text())
        out.append({k: p[k] for k in ("slug", "nome", "lider", "etapa", "atualizado", "custo")}
                   | {"segmentos": len(p["segmentos"]), "cards": len(p["cards"]), "objetivo": p["resumo"].get("objetivo", "")})
    return sorted(out, key=lambda x: x["atualizado"], reverse=True)


def delete(slug: str) -> None:
    load(slug)
    (_dir() / f"{slug}.json").unlink()


# ---------- operações (o líder usa pelas ferramentas; erro = ValueError com mensagem para ele corrigir) ----------

def _next_id(items: list[dict], prefix: str) -> str:
    nums = [int(i["id"][1:]) for i in items if i["id"][1:].isdigit()]
    return f"{prefix}{max(nums, default=0) + 1}"


def _find(items: list[dict], id_: str, what: str) -> dict:
    for i in items:
        if i["id"] == id_:
            return i
    raise ValueError(f"{what} {id_} não existe")


def _existing(items: list[dict], id_: str | None, prefix: str) -> str | None:
    """id que já existe = atualizar. id novo no formato certo (ex: o líder cria C1, C2 e C3 de uma vez e já
    liga as dependências) = criar com esse id. Qualquer outra coisa é erro."""
    if not id_ or any(i["id"] == id_ for i in items):
        return id_
    if re.fullmatch(rf"{prefix}\d+", id_):
        return None
    raise ValueError(f"id inválido: {id_} (use o formato {prefix}1, {prefix}2...)")


def _executed(p: dict, card_id: str) -> str | None:
    """Estado de execução do card (execucao.py grava em <slug>.exec.json). Fazendo ou feito trava a edição; em revisão
    ou que falhou pode editar (o próximo passo é pedir ajuste, que refaz o card com o texto novo)."""
    path = DATA_DIR / "projetos" / f"{p['slug']}.exec.json"
    st = json.loads(path.read_text()).get(card_id, {}) if path.exists() else {}
    return st.get("status") if st.get("status") in ("fazendo", "feito") else None


def _reopen(p: dict) -> None:
    """Criou ou removeu segmento/card depois de pronto: o plano mudou de forma, volta para revisão.
    (Corrigir o texto de um segmento ou card que já existe não chama isto: o projeto segue pronto e executando.)"""
    if p["etapa"] == "pronto":
        p["etapa"] = "cards"
        for c in p["cards"]:
            c["status"] = "rascunho"


def atualizar_resumo(p: dict, nome: str | None = None, **campos) -> str:
    if nome and nome.strip():
        p["nome"] = nome.strip()[:80]
    unknown = [k for k in campos if k not in RESUMO]
    for k, v in campos.items():
        if k in RESUMO and v is not None:
            p["resumo"][k] = str(v).strip()[:2000]
    if unknown:
        return f"resumo atualizado; ignorei {', '.join(unknown)} (campos válidos: {', '.join(RESUMO)})"
    return "resumo atualizado"


def definir_etapa(p: dict, etapa: str) -> str:
    if etapa not in ETAPAS:
        raise ValueError(f"etapa inválida (use {', '.join(ETAPAS)})")
    if etapa == "pronto":
        raise ValueError("para chegar em 'pronto' use marcar_pronto (ele confere tudo antes)")
    p["etapa"] = etapa
    for c in p["cards"]:
        c["status"] = "rascunho"
    return f"etapa agora: {etapa}"


def salvar_segmento(p: dict, team: dict, nome: str, objetivo: str = "", id: str | None = None,
                    time: list | None = None) -> str:
    if not (nome or "").strip():
        raise ValueError("segmento precisa de nome")
    members = [str(t) for t in (time or [])]
    unknown = [m for m in members if m not in team]
    if unknown:
        raise ValueError(f"não existe no time: {', '.join(unknown)}. Time: {', '.join(team) or '(vazio)'}")
    new_id = id if id and not any(x["id"] == id for x in p["segmentos"]) else None
    id = _existing(p["segmentos"], id, "S")
    if not id:
        _reopen(p)
    if id:
        s = _find(p["segmentos"], id, "segmento")
        s.update(nome=nome.strip()[:80], objetivo=(objetivo or s["objetivo"]).strip()[:600])
        if time is not None:
            s["time"] = members
        return f"segmento {id} atualizado"
    sid = new_id or _next_id(p["segmentos"], "S")
    p["segmentos"].append({"id": sid, "nome": nome.strip()[:80], "objetivo": (objetivo or "").strip()[:600], "time": members})
    return f"segmento {sid} criado"


def remover_segmento(p: dict, id: str) -> str:
    _find(p["segmentos"], id, "segmento")
    if any(c["segmento"] == id for c in p["cards"]):
        raise ValueError(f"o segmento {id} ainda tem cards; remova ou mova os cards antes")
    _reopen(p)
    p["segmentos"] = [s for s in p["segmentos"] if s["id"] != id]
    return f"segmento {id} removido"


def definir_lacunas(p: dict, lacunas: list) -> str:
    out = []
    for item in lacunas or []:
        if isinstance(item, dict) and str(item.get("especialidade", "")).strip():
            out.append({"especialidade": str(item["especialidade"]).strip()[:40], "motivo": str(item.get("motivo", "")).strip()[:300]})
    p["lacunas"] = out
    return f"{len(out)} lacuna(s) registrada(s)" if out else "sem lacunas no time"


def _has_cycle(cards: list[dict]) -> bool:
    deps = {c["id"]: c["depende_de"] for c in cards}
    state: dict[str, int] = {}

    def visit(n: str) -> bool:
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        if any(visit(d) for d in deps.get(n, [])):
            return True
        state[n] = 2
        return False

    return any(visit(n) for n in deps)


def salvar_card(p: dict, team: dict, segmento: str, titulo: str, descricao: str = "", criterios: list | None = None,
                responsavel: str = "", depende_de: list | None = None, tamanho: str = "M", id: str | None = None) -> str:
    _find(p["segmentos"], segmento, "segmento")
    if not (titulo or "").strip():
        raise ValueError("card precisa de título")
    if responsavel and responsavel not in team:
        raise ValueError(f"'{responsavel}' não está no time. Time: {', '.join(team) or '(vazio)'}")
    tamanho = (tamanho or "M").upper()
    if tamanho not in TAMANHOS:
        raise ValueError("tamanho é P, M ou G")
    new_id = id if id and not any(x["id"] == id for x in p["cards"]) else None
    id = _existing(p["cards"], id, "C")
    deps = [str(d) for d in (depende_de or [])]
    ids = {c["id"] for c in p["cards"]}
    missing = [d for d in deps if d not in ids]
    if missing:
        raise ValueError(f"dependência inexistente: {', '.join(missing)}")
    fields = {"segmento": segmento, "titulo": titulo.strip()[:140], "descricao": (descricao or "").strip()[:3000],
              "criterios": [str(c).strip()[:300] for c in (criterios or []) if str(c).strip()][:12],
              "responsavel": responsavel, "depende_de": deps, "tamanho": tamanho, "status": "rascunho"}
    before = json.dumps(p["cards"])
    if not id:
        _reopen(p)
    if id and (ex := _executed(p, id)):
        raise ValueError(f"o card {id} já está '{ex}' na execução; crie um card novo para o que mudou")
    if id:
        card = _find(p["cards"], id, "card")
        if id in deps:
            raise ValueError("um card não depende dele mesmo")
        card.update(fields)
        msg = f"card {id} atualizado"
    else:
        cid = new_id or _next_id(p["cards"], "C")
        if cid in deps:
            raise ValueError("um card não depende dele mesmo")
        p["cards"].append({"id": cid, **fields})
        msg = f"card {cid} criado"
    if _has_cycle(p["cards"]):
        p["cards"] = json.loads(before)
        raise ValueError("essas dependências fazem um ciclo (um card esperando o outro para sempre)")
    return msg


def remover_card(p: dict, id: str) -> str:
    _find(p["cards"], id, "card")
    if ex := _executed(p, id):
        raise ValueError(f"o card {id} já está '{ex}' na execução e não pode ser removido")
    _reopen(p)
    p["cards"] = [c for c in p["cards"] if c["id"] != id]
    for c in p["cards"]:
        c["depende_de"] = [d for d in c["depende_de"] if d != id]
    return f"card {id} removido"


def problemas(p: dict, team: dict) -> list[str]:
    """O que falta para os cards estarem prontos para o time executar."""
    out = []
    if not p["resumo"].get("objetivo"):
        out.append("o projeto ainda não tem objetivo")
    if not p["segmentos"]:
        out.append("nenhum segmento definido")
    for s in p["segmentos"]:
        if not any(c["segmento"] == s["id"] for c in p["cards"]):
            out.append(f"segmento {s['id']} ({s['nome']}) sem cards")
    for c in p["cards"]:
        if not c["responsavel"]:
            out.append(f"{c['id']} sem responsável")
        elif c["responsavel"] not in team:
            out.append(f"{c['id']}: '{c['responsavel']}' não está mais no time")
        if not c["criterios"]:
            out.append(f"{c['id']} sem critérios de aceite")
    return out


def marcar_pronto(p: dict, team: dict) -> str:
    falta = problemas(p, team)
    if falta:
        raise ValueError("ainda não dá: " + "; ".join(falta))
    p["etapa"] = "pronto"
    for c in p["cards"]:
        c["status"] = "pronto"
    return f"pronto: {len(p['cards'])} cards prontos para o time"


def ordem(p: dict) -> list[str]:
    """Ordem de execução que respeita as dependências (o que pode começar primeiro vem antes)."""
    done: list[str] = []
    pending = list(p["cards"])
    while pending:
        ready = [c for c in pending if set(c["depende_de"]) <= set(done)]
        if not ready:
            break
        for c in ready:
            done.append(c["id"])
            pending.remove(c)
    return done + [c["id"] for c in pending]
