"""APROVAÇÕES como registro (fase 12, etapa 2): tudo que só o dono decide fica numa tabela, com quem decidiu e quando.

Tipos: card (juntar código na main), apply (aplicar plano de infraestrutura), comando (comando perigoso numa máquina),
deploy (implantar numa máquina). Um pedido nasce 'pendente'; o dono aprova ou recusa; um pedido aprovado é CONSUMIDO
uma vez (o efeito não se repete com o mesmo OK).

Backend: Postgres (tabela `aprovacoes` no banco `leona`); nos testes, memória (`use_memory()`).
"""
import json
import time
from datetime import datetime

SCHEMA = """
create table if not exists aprovacoes (
  id bigserial primary key, slug text not null, tipo text not null, chave text not null,
  pedido jsonb not null default '{}', quem_pediu text not null default '',
  status text not null default 'pendente',        -- pendente | aprovado | recusado | consumido | expirado
  decidido_por text not null default '', motivo text not null default '',
  criado timestamptz not null default now(), decidido timestamptz);
create index if not exists aprovacoes_por_projeto on aprovacoes (slug, criado desc);
"""
_mem: list[dict] | None = None


def use_memory() -> None:
    global _mem
    _mem = []


def _db():
    from . import runtime
    return runtime._connect()


def ensure() -> None:
    if _mem is None:
        with _db() as c:
            c.execute(SCHEMA)


def _row(r) -> dict:
    keys = ("id", "slug", "tipo", "chave", "pedido", "quem_pediu", "status", "decidido_por", "motivo", "criado", "decidido")
    d = dict(zip(keys, r))
    for k in ("criado", "decidido"):
        if d[k] is not None and not isinstance(d[k], str):
            d[k] = d[k].isoformat(timespec="seconds")
    return d


def pedir(slug: str, tipo: str, chave: str, pedido: dict, quem: str) -> dict:
    """Abre (ou reaproveita) o pedido pendente desta chave."""
    atual = pendente(slug, tipo, chave)
    if atual:
        return atual
    if _mem is not None:
        item = {"id": len(_mem) + 1, "slug": slug, "tipo": tipo, "chave": chave, "pedido": pedido, "quem_pediu": quem,
                "status": "pendente", "decidido_por": "", "motivo": "", "criado": datetime.now().isoformat(timespec="seconds"),
                "decidido": None, "_t": time.time()}
        _mem.append(item)
        return item
    with _db() as c:
        r = c.execute("insert into aprovacoes (slug, tipo, chave, pedido, quem_pediu) values (%s,%s,%s,%s,%s) returning *",
                      (slug, tipo, chave, json.dumps(pedido, ensure_ascii=False), quem)).fetchone()
    return _row(r)


def pendente(slug: str, tipo: str, chave: str, ttl: float | None = None) -> dict | None:
    if _mem is not None:
        for it in reversed(_mem):
            if (it["slug"], it["tipo"], it["chave"], it["status"]) == (slug, tipo, chave, "pendente"):
                return None if ttl and time.time() - it["_t"] > ttl else it
        return None
    with _db() as c:
        q = "select * from aprovacoes where slug=%s and tipo=%s and chave=%s and status='pendente'"
        if ttl:
            q += f" and criado > now() - interval '{int(ttl)} seconds'"
        r = c.execute(q + " order by id desc limit 1", (slug, tipo, chave)).fetchone()
    return _row(r) if r else None


def decidir(slug: str, tipo: str, chave: str, aprovado: bool, quem: str = "dono", motivo: str = "",
            pedido: dict | None = None) -> dict:
    """Registra a decisão do dono. Sem pedido pendente (ex: aprovar pela tela um card em revisão), cria e decide."""
    it = pendente(slug, tipo, chave) or pedir(slug, tipo, chave, pedido or {}, quem="")
    status = "aprovado" if aprovado else "recusado"
    if _mem is not None:
        it.update(status=status, decidido_por=quem, motivo=motivo, decidido=datetime.now().isoformat(timespec="seconds"))
        return it
    with _db() as c:
        r = c.execute("update aprovacoes set status=%s, decidido_por=%s, motivo=%s, decidido=now() where id=%s returning *",
                      (status, quem, motivo, it["id"])).fetchone()
    return _row(r)


def ultimo(slug: str, tipo: str, chave: str, status: str) -> dict | None:
    if _mem is not None:
        return next((it for it in reversed(_mem) if (it["slug"], it["tipo"], it["chave"], it["status"]) == (slug, tipo, chave, status)), None)
    with _db() as c:
        r = c.execute("select * from aprovacoes where slug=%s and tipo=%s and chave=%s and status=%s order by id desc limit 1",
                      (slug, tipo, chave, status)).fetchone()
    return _row(r) if r else None


def consumir(item: dict) -> None:
    """O efeito aprovado foi executado: o mesmo OK não vale de novo."""
    if _mem is not None:
        item["status"] = "consumido"
        return
    with _db() as c:
        c.execute("update aprovacoes set status='consumido' where id=%s", (item["id"],))


def historico(slug: str, n: int = 50) -> list[dict]:
    if _mem is not None:
        return [{k: v for k, v in it.items() if not k.startswith("_")} for it in reversed(_mem) if it["slug"] == slug][:n]
    try:
        with _db() as c:
            return [_row(r) for r in c.execute("select * from aprovacoes where slug=%s order by id desc limit %s", (slug, n)).fetchall()]
    except Exception:  # noqa: BLE001
        return []
