"""RUNTIME DE EXECUÇÃO (fase 12, etapa 1): o ciclo de um card é um grafo LangGraph com checkpoint no Postgres,
executado por um processo `leona worker` separado do painel.

- O painel só ENFILEIRA (tabela `runs`); quem executa é o worker. Reiniciar o painel não derruba card nenhum.
- Cada passo do grafo é gravado (checkpoint) antes do próximo começar. Se o worker morrer, ao subir ele retoma os
  runs que estavam 'rodando' do último passo concluído (o passo interrompido roda de novo; o OpenHands em particular
  recomeça a tentativa).
- Um run ativo por projeto (índice único parcial).

Grafo do card:
  executar (OpenHands) -> commitar -> [card mexeu em infra/?] -> planejar -> [falhou e ainda não corrigiu?] -> corrigir -> planejar
                                   \\-> finalizar                         \\-> finalizar
"""
import os
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import execucao as E
from . import keys, projetos, telemetria
from .agents import load_agent

PASSOS = {"executar": "o gato está trabalhando no OpenHands", "commitar": "guardando o que ele fez (git)",
          "planejar": "rodando o plano da infraestrutura", "corrigir": "o gato está corrigindo o plano",
          "finalizar": "fechando o card", "aplicar": "aplicando na infraestrutura", "juntar": "juntando o código na main",
          "replanejar": "rodando o plano de novo"}


def db_url(dbname: str = "leona") -> str:
    if os.environ.get("LEONA_DATABASE_URL"):
        return os.environ["LEONA_DATABASE_URL"]
    host = os.environ.get("LEONA_DB_HOST", "127.0.0.1")
    return f"postgresql://postgres:{os.environ.get('POSTGRES_PASSWORD', '')}@{host}:{os.environ.get('POSTGRES_PORT', '5432')}/{dbname}"


# ---------- fila de runs (Postgres) ----------

SCHEMA = """
create table if not exists runs (
  id bigserial primary key, slug text not null, card text not null, tentativa int not null,
  status text not null default 'pendente',          -- pendente | rodando | fim | erro
  passo text not null default '', worker text not null default '', erro text not null default '',
  criado timestamptz not null default now(), atualizado timestamptz not null default now());
create unique index if not exists runs_um_ativo_por_projeto on runs (slug) where status in ('pendente', 'rodando');
alter table runs add column if not exists tipo text not null default 'card';   -- card | aplicar | replanejar
"""


def _connect():
    import psycopg
    return psycopg.connect(db_url(), autocommit=True, connect_timeout=5)


def ensure_db() -> None:
    import psycopg
    try:
        with _connect() as c:
            c.execute(SCHEMA)
            return
    except psycopg.OperationalError as e:
        if 'database "leona" does not exist' not in str(e):
            raise
    with psycopg.connect(db_url("postgres"), autocommit=True, connect_timeout=5) as c:
        c.execute("create database leona")
    with _connect() as c:
        c.execute(SCHEMA)


@contextmanager
def _db():
    with _connect() as c:
        yield c


def enqueue(slug: str, card: str, tentativa: int, tipo: str = "card") -> None:
    import psycopg
    try:
        with _db() as c:
            c.execute("insert into runs (slug, card, tentativa, tipo) values (%s, %s, %s, %s)", (slug, card, tentativa, tipo))
    except psycopg.errors.UniqueViolation:
        raise ValueError("já tem um card rodando ou na fila neste projeto") from None


def active(slug: str) -> dict | None:
    try:
        with _db() as c:
            r = c.execute("select card, status, passo, tipo from runs where slug=%s and status in ('pendente','rodando')", (slug,)).fetchone()
    except Exception:  # noqa: BLE001 - banco fora do ar não derruba a tela
        return None
    if not r:
        return None
    desc = PASSOS.get(r[2]) or ("aprovado; na fila para aplicar" if r[3] == "aplicar" else "na fila do worker")
    return {"card": r[0], "status": r[1], "passo": r[2], "tipo": r[3], "descricao": desc}


def any_active() -> bool:
    try:
        with _db() as c:
            return bool(c.execute("select 1 from runs where status in ('pendente','rodando') limit 1").fetchone())
    except Exception:  # noqa: BLE001
        return False


def _set_run(run_id: int, **fields) -> None:
    sets = ", ".join(f"{k}=%s" for k in fields) + ", atualizado=now()"
    with _db() as c:
        c.execute(f"update runs set {sets} where id=%s", (*fields.values(), run_id))


# ---------- o grafo do card ----------

class CardState(TypedDict, total=False):
    slug: str
    card: str
    tentativa: int
    run_id: int
    ok: bool
    msg: str
    custo: float
    gasto_antes: float
    arquivos: list
    plano: dict
    correcoes: int
    cancelado: bool


def _ctx(s: CardState):
    p = projetos.load(s["slug"])
    card = next(c for c in p["cards"] if c["id"] == s["card"])
    return p, card, load_agent(card["responsavel"]), E.repo_of(p)


def _passo(s: CardState, nome: str) -> None:
    if s.get("run_id"):
        _set_run(s["run_id"], passo=nome)


def _log(s: CardState, sufixo: str = "") -> Path:
    return E.DATA_DIR / "execucoes" / s["slug"] / f"{s['card']}-{s['tentativa']}{sufixo}.log"


def executar(s: CardState) -> CardState:
    _passo(s, "executar")
    p, card, agent, repo = _ctx(s)
    wt = E.new_worktree(repo, s["slug"], s["card"])    # pasta própria do card; retomar aqui = recomeçar a tentativa limpa
    from . import alvos
    from . import capacidades
    E.write_context(s["slug"], s["card"], wt, with_targets=capacidades.has(agent, "iac") and bool(alvos.alvos(p)))
    before = keys.spend_of(agent.name)
    with telemetria.passo("openhands", tipo="agent", metadata={"chave_do_gato": f"agent-{agent.name}", "modelo": agent.model,
                                                             "worktree": str(wt), "log": str(_log(s))}) as oh:
        from datetime import datetime, timezone
        ini = datetime.now(timezone.utc).isoformat()
        ok, msg = E.run_card(agent, wt, E.task_for(p, card, E.state(s["slug"])), _log(s))
        telemetria.fim(oh, output=msg[:2000], level=None if ok else "ERROR",
                       metadata={"janela_inicio": ini, "janela_fim": datetime.now(timezone.utc).isoformat(), "ok": ok})
    cur = E.state(s["slug"]).get(s["card"], {})
    cancel = cur.get("status") != "fazendo" or cur.get("tentativa") != s["tentativa"]
    return {"ok": ok, "msg": msg, "gasto_antes": before, "custo": max(0.0, keys.spend_of(agent.name) - before), "cancelado": cancel}


def _commit(repo: Path, slug: str, card: dict, agent, titulo: str) -> list:
    """Commita no worktree do card (a pasta principal do projeto não é tocada)."""
    branch, wt = f"card/{card['id']}", E.worktree_of(slug, card["id"])
    E.ensure_gitignore(wt)
    E._git(wt, "rm", "-r", "-q", "--cached", "--ignore-unmatch", ".next", "node_modules", ".npm", check=False)
    E._git(wt, "add", "-A")
    if E._git(wt, "diff", "--cached", "--name-only"):
        E._git(wt, "commit", "-q", "--no-verify", "-m", f"{titulo}\n\nFeito por {agent.display} (OpenHands).")
    files = [ln.split("\t") for ln in E._git(repo, "diff", "--name-status", f"main...{branch}").splitlines() if ln]
    return [{"status": f[0][0], "arquivo": f[-1]} for f in files]


def commitar(s: CardState) -> CardState:
    _passo(s, "commitar")
    _, card, agent, repo = _ctx(s)
    return {"arquivos": _commit(repo, s["slug"], card, agent, f"{s['card']}: {card['titulo']}")}


def planejar(s: CardState) -> CardState:
    _passo(s, "planejar")
    from . import ferramentas
    pl = ferramentas.call("iac_plano", projeto=s["slug"], card=s["card"], ref=f"card/{s['card']}")   # segredos só no mcp-ops
    if (s.get("plano") or {}).get("correcao"):     # o plano depois da correção carrega o que o gato disse ao corrigir
        pl["correcao"] = s["plano"]["correcao"]
    return {"plano": pl}


def corrigir(s: CardState) -> CardState:
    _passo(s, "corrigir")
    p, card, agent, repo = _ctx(s)
    wt = E.worktree_of(s["slug"], s["card"])
    E.write_context(s["slug"], s["card"], wt, with_targets=True)       # inventário fresco para a correção também
    _, fmsg = E.run_card(agent, wt, E.fix_task(p, card, s["plano"]["texto"]), _log(s, "-correcao"))
    arquivos = _commit(repo, s["slug"], card, agent, f"{s['card']}: corrige o plano da infraestrutura")
    return {"correcoes": s.get("correcoes", 0) + 1, "arquivos": arquivos, "custo": max(0.0, keys.spend_of(agent.name) - s.get("gasto_antes", 0.0)),
            "plano": {**s["plano"], "correcao": fmsg[:1500]}}


def _final_scores(s: CardState, status: str) -> None:
    sl, c = s["slug"], s["card"]
    E._score(sl, c, "status_ao_terminar", status)
    E._score(sl, c, "tentativa", int(s.get("tentativa") or 1))
    E._score(sl, c, "custo_usd", round(float(s.get("custo") or 0.0), 5))
    pl = s.get("plano")
    if pl:
        txt = str(pl.get("texto", ""))
        E._score(sl, c, "plano_ok", bool(pl.get("ok")))
        E._score(sl, c, "revisao_barrou", "não vai funcionar no alvo" in txt or "recusei rodar o plan" in txt or bool(s.get("correcoes")))
        E._score(sl, c, "corrigiu_o_plano_sozinho", bool(s.get("correcoes")) and bool(pl.get("ok")))
        E._score(sl, c, "alvo_inacessivel", alvo_inacessivel(txt))


def finalizar(s: CardState) -> CardState:
    _passo(s, "finalizar")
    if s.get("cancelado"):
        return {}
    p, _, _, repo = _ctx(s)
    branch, files, msg, cost = f"card/{s['card']}", s.get("arquivos") or [], s.get("msg", ""), s.get("custo", 0.0)
    if not s.get("ok"):
        E._drop_branch(repo, branch)
        E._finish(s["slug"], s["card"], "falhou", msg, [], cost)
        _final_scores(s, "falhou")
    elif not files:
        E._drop_branch(repo, branch)
        E._finish(s["slug"], s["card"], "falhou", f"não mudou nenhum arquivo. O que ele disse: {msg}", [], cost)
        _final_scores(s, "falhou")
    else:
        pl = s.get("plano")
        if pl:
            E._set(s["slug"], s["card"], iac=pl)
            msg += ("\n\nPlano da infraestrutura: " + E._plan_line(pl)) if pl["ok"] or alvo_inacessivel(pl.get("texto", "")) \
                else "\n\nO plano da infraestrutura FALHOU (veja no card)."
        E.remove_worktree(repo, s["slug"], s["card"])   # a branch fica para revisão; a pasta do card não é mais precisa
        E._finish(s["slug"], s["card"], "revisar", msg, files, cost)
        _final_scores(s, "revisar")
    return {}


def _depois_commit(s: CardState) -> str:
    if s.get("cancelado") or not s.get("ok") or not s.get("arquivos"):
        return "finalizar"
    from . import alvos, iac
    p = projetos.load(s["slug"])
    return "planejar" if iac.touches_iac([f["arquivo"] for f in s["arquivos"]]) and alvos.alvos(p) else "finalizar"


REDE = ("ConnectTimeout", "não alcancei", "i/o timeout", "no route to host", "connection refused", "Connection reset",
        "dial tcp", "context deadline exceeded", "Temporary failure in name resolution")


def alvo_inacessivel(texto: str) -> bool:
    """O plano falhou porque a infraestrutura não respondeu (rede), não por erro no código: não adianta o gato corrigir."""
    t = (texto or "").lower()
    return any(k.lower() in t for k in REDE)


def _depois_plano(s: CardState) -> str:
    pl = s["plano"]
    if pl["ok"] or s.get("correcoes", 0) >= 1 or alvo_inacessivel(pl.get("texto", "")):
        return "finalizar"
    return "corrigir"


def _traced(name: str, fn, tipo: str = "chain"):
    """O nó do grafo vira uma observação no trace do trabalho (com o que mudou no estado como saída)."""
    def wrap(s):
        with telemetria.passo(name, tipo=tipo, metadata={"card": s.get("card"), "tentativa": s.get("tentativa")}) as obs:
            out = fn(s)
            telemetria.fim(obs, output={k: v for k, v in (out or {}).items() if k not in ("plano",)} | (
                {"plano_ok": out["plano"].get("ok")} if isinstance(out, dict) and out.get("plano") else {}))
            return out
    return wrap


def build():
    g = StateGraph(CardState)
    for name, fn in (("executar", executar), ("commitar", commitar), ("planejar", planejar), ("corrigir", corrigir), ("finalizar", finalizar)):
        g.add_node(name, _traced(name, fn, "agent" if name in ("executar", "corrigir") else "chain"))
    g.add_edge(START, "executar")
    g.add_conditional_edges("executar", lambda s: END if s.get("cancelado") else "commitar", ["commitar", END])
    g.add_conditional_edges("commitar", _depois_commit, ["planejar", "finalizar"])
    g.add_conditional_edges("planejar", _depois_plano, ["corrigir", "finalizar"])
    g.add_edge("corrigir", "planejar")
    g.add_edge("finalizar", END)
    return g


class ApplyState(TypedDict, total=False):
    slug: str
    card: str
    run_id: int
    erro: str


def aplicar(s: ApplyState) -> ApplyState:
    _passo(s, "aplicar")
    try:
        E.apply_phase(s["slug"], s["card"])          # se morrer aqui, ao retomar o apply roda de novo: plano velho é recusado
    except ValueError as e:
        return {"erro": str(e)}
    return {"erro": ""}


def juntar(s: ApplyState) -> ApplyState:
    _passo(s, "juntar")
    from . import aprovacoes
    if s.get("erro"):
        E._notify("apply_problem", s["slug"], s["card"], s["erro"])
        return {}
    E.merge_phase(s["slug"], s["card"])
    item = aprovacoes.ultimo(s["slug"], "apply", s["card"], "aprovado")
    if item:
        aprovacoes.consumir(item)
    E._notify("apply_done", s["slug"], s["card"])
    return {}


def build_apply():
    g = StateGraph(ApplyState)
    g.add_node("aplicar", _traced("aplicar", aplicar, "tool"))
    g.add_node("juntar", _traced("juntar", juntar))
    g.add_edge(START, "aplicar")
    g.add_edge("aplicar", "juntar")
    g.add_edge("juntar", END)
    return g


def run_inline(slug: str, card: str, tentativa: int) -> None:
    """Roda o grafo no próprio processo, sem banco (testes e modo sem worker)."""
    from langgraph.checkpoint.memory import InMemorySaver
    graph = build().compile(checkpointer=InMemorySaver())
    try:
        with telemetria.trabalho(f"card {card}", session=slug, tags=["card", "inline"], metadata={"projeto": slug, "card": card, "tentativa": tentativa}):
            tid = telemetria.trace_id()
            if tid:
                E._set(slug, card, trace_id=tid)
            _invoke(graph, {"slug": slug, "card": card, "tentativa": tentativa, "correcoes": 0}, slug, card, tentativa)
    except Exception:  # noqa: BLE001 - já virou card falhou dentro do _invoke
        pass


def _thread(slug: str, card: str, tentativa: int) -> dict:
    return {"configurable": {"thread_id": f"{slug}:{card}:{tentativa}"}}


def _invoke(graph, entrada, slug: str, card: str, tentativa: int) -> None:
    try:
        graph.invoke(entrada, _thread(slug, card, tentativa), durability="sync")
    except Exception as e:  # noqa: BLE001 - erro em qualquer passo vira card falhou, como antes
        try:
            E._drop_branch(E.repo_of(projetos.load(slug)), f"card/{card}")
        except Exception:  # noqa: BLE001
            pass
        E._finish(slug, card, "falhou", f"{type(e).__name__}: {e}", [], 0.0)
        raise


# ---------- o worker ----------

def _run_one(graphs: dict, run: tuple, resume: bool) -> None:
    run_id, slug, card, tentativa, tipo = run
    try:
        p = projetos.load(slug)
        c = next((x for x in p["cards"] if x["id"] == card), {})
        nome = {"aplicar": f"apply {card}", "replanejar": f"plano de novo {card}"}.get(tipo, f"card {card}")
        with telemetria.trabalho(nome, session=slug, user=c.get("responsavel"),
                                 tags=[tipo, f"gato:{c.get('responsavel')}", f"projeto:{slug}"] + (["retomado"] if resume else []),
                                 metadata={"projeto": slug, "card": card, "titulo": c.get("titulo"), "tentativa": tentativa, "run": run_id},
                                 input=c.get("descricao")):
            tid = telemetria.trace_id()
            if tid:
                E._set(slug, card, **({"trace_apply": tid} if tipo == "aplicar" else {"trace_id": tid}))
            _run_one_inner(graphs, run, resume)
    finally:
        telemetria.flush()


def _run_one_inner(graphs: dict, run: tuple, resume: bool) -> None:
    run_id, slug, card, tentativa, tipo = run
    try:
        if tipo == "replanejar":
            _set_run(run_id, passo="replanejar")
            E.replan(slug, card)
        elif tipo == "aplicar":
            entrada = None if resume else {"slug": slug, "card": card, "run_id": run_id}
            cfg = {"configurable": {"thread_id": f"{slug}:{card}:{tentativa}:aplicar:{run_id}"}}
            graphs["aplicar"].invoke(entrada, cfg, durability="sync")
        else:
            entrada = None if resume else {"slug": slug, "card": card, "tentativa": tentativa, "correcoes": 0, "run_id": run_id}
            _invoke(graphs["card"], entrada, slug, card, tentativa)
        _set_run(run_id, status="fim")
    except Exception as e:  # noqa: BLE001
        _set_run(run_id, status="erro", erro=f"{type(e).__name__}: {e}"[:2000])


def worker(poll: float = 2.0) -> None:
    from langgraph.checkpoint.postgres import PostgresSaver
    from . import openhands
    me = f"{socket.gethostname()}:{os.getpid()}"
    ensure_db()
    from . import aprovacoes
    aprovacoes.ensure()
    if os.environ.get("LEONA_FAKE_OPENHANDS"):   # só para testar o worker sem gastar modelo
        E.run_card = _fake_openhands
    with PostgresSaver.from_conn_string(db_url()) as cp:
        cp.setup()
        graphs = {"card": build().compile(checkpointer=cp), "aplicar": build_apply().compile(checkpointer=cp)}
        killed = openhands.cleanup_orphans()        # containers do worker que morreu: a tentativa recomeça
        with _db() as c:
            pend = c.execute("select id, slug, card, tentativa, tipo from runs where status='rodando' order by id").fetchall()
        print(f"worker {me} no ar; containers órfãos derrubados: {killed}; retomando: {[f'{r[1]}/{r[2]}' for r in pend] or 'nada'}", flush=True)
        for r in pend:
            _set_run(r[0], worker=me)
            _run_one(graphs, r, resume=True)
        while True:
            with _db() as c:
                r = c.execute("update runs set status='rodando', worker=%s, atualizado=now() where id = ("
                              "select id from runs where status='pendente' order by id limit 1 for update skip locked) "
                              "returning id, slug, card, tentativa, tipo", (me,)).fetchone()
            if r:
                print(f"pegou {r[1]}/{r[2]} ({r[4]}, tentativa {r[3]})", flush=True)
                _run_one(graphs, r, resume=False)
                print(f"terminou {r[1]}/{r[2]}", flush=True)
            else:
                time.sleep(poll)


def _fake_openhands(agent, repo, task, log):
    """Simula o OpenHands (LEONA_FAKE_OPENHANDS=segundos): espera e escreve um arquivo. Só para testes do worker."""
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text('{"summary": "simulado", "action": {"kind": "FileEditorAction"}}\n')
    time.sleep(float(os.environ.get("LEONA_FAKE_OPENHANDS") or 5))
    (repo / f"simulado-{int(time.time())}.txt").write_text("feito pelo OpenHands simulado\n")
    return True, "fiz (simulado)"
