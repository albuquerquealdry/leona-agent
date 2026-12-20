"""Card de IaC em LangGraph, com checkpoint no Postgres e um worker que retoma o que morreu no meio.

Uso:
  python lg_card.py iniciar C7     começa o card (roda até pausar na aprovação, ou até ser morto)
  python lg_card.py worker         ao subir: retoma todo card que estava 'rodando' (o que o LangGraph não faz sozinho)
  python lg_card.py aprovar C7     responde a aprovação e o card segue até o fim
  python lg_card.py estado C7      mostra onde o card está
"""
import sys
from typing import TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import passos

M = "langgraph"


class Card(TypedDict, total=False):
    card: str
    codigo: str
    erro: str
    correcoes: int
    plano: dict
    aprovado: bool
    resultado: str


def escrever(s: Card) -> Card:
    return {"codigo": passos.escrever(M, s["card"], s.get("erro", ""))}


def planejar(s: Card) -> Card:
    p = passos.planejar(M, s["card"], s["codigo"])
    if p["ok"]:
        return {"plano": p, "erro": ""}
    return {"erro": p["erro"], "correcoes": s.get("correcoes", 0) + 1}


def aprovar(s: Card) -> Card:
    resposta = interrupt({"pergunta": "aplicar este plano?", "plano": s["plano"]})   # pausa: estado salvo, processo livre
    return {"aprovado": bool(resposta.get("ok"))}


def aplicar(s: Card) -> Card:
    return {"resultado": passos.aplicar(M, s["card"], s["plano"], chave=f"lg-{s['card']}")}


def depois_do_plano(s: Card) -> str:
    if s.get("erro"):
        return "escrever" if s.get("correcoes", 0) <= 1 else END     # corrige uma vez, depois desiste
    return "aprovar"


g = StateGraph(Card)
g.add_node("escrever", escrever)
g.add_node("planejar", planejar)
g.add_node("aprovar", aprovar)
g.add_node("aplicar", aplicar)
g.add_edge(START, "escrever")
g.add_edge("escrever", "planejar")
g.add_conditional_edges("planejar", depois_do_plano, ["escrever", "aprovar", END])
g.add_conditional_edges("aprovar", lambda s: "aplicar" if s.get("aprovado") else END, ["aplicar", END])
g.add_edge("aplicar", END)


def _runs(conn, sql: str, *args):
    conn.execute("create table if not exists lg_runs (thread_id text primary key, status text not null)")
    return conn.execute(sql, args)


def _rodar(grafo, conn, card: str, entrada) -> None:
    cfg = {"configurable": {"thread_id": card}}
    _runs(conn, "insert into lg_runs values (%s,'rodando') on conflict (thread_id) do update set status='rodando'", card)
    grafo.invoke(entrada, cfg, durability="sync")        # cada passo gravado antes do próximo começar
    st = grafo.get_state(cfg)
    status = "esperando" if st.interrupts else ("fim" if not st.next else "rodando")
    _runs(conn, "update lg_runs set status=%s where thread_id=%s", status, card)
    print(f"[{M}] {card}: {status}" + (f" -> {st.interrupts[0].value['pergunta']}" if st.interrupts else ""))


def main() -> None:
    cmd, card = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
    with PostgresSaver.from_conn_string(passos.db_url()) as cp, psycopg.connect(passos.db_url(), autocommit=True) as conn:
        cp.setup()
        grafo = g.compile(checkpointer=cp)
        if cmd == "iniciar":
            _rodar(grafo, conn, card, {"card": card, "correcoes": 0})
        elif cmd == "worker":
            pendentes = [r[0] for r in _runs(conn, "select thread_id from lg_runs where status='rodando'").fetchall()]
            print(f"[{M}] worker subiu; retomando: {pendentes or 'nada'}")
            for t in pendentes:
                _rodar(grafo, conn, t, None)              # None = continua do último checkpoint da thread
        elif cmd == "aprovar":
            _rodar(grafo, conn, card, Command(resume={"ok": True}))
        elif cmd == "estado":
            st = grafo.get_state({"configurable": {"thread_id": card}})
            print({"proximo": st.next, "esperando": bool(st.interrupts), "valores": {k: v for k, v in st.values.items() if k != "plano"}})


if __name__ == "__main__":
    main()
