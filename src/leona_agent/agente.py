"""O GATO COMO GRAFO (fase 12, parte B): o laço de conversa dos gatos e do líder em LangGraph.

    modelo ──(pediu ferramenta)──► ferramentas ──(uma por vez)──► ferramentas ... ──► modelo ──(texto)──► fim
                                        │
                                        └─ ferramenta pede o OK do dono (comando perigoso, deploy):
                                           interrupt() → o grafo PAUSA com checkpoint; quando o dono responde no chat,
                                           `resume()` continua do mesmo ponto, mesmo com o painel reiniciado no meio.

Fora do LangGraph fica só o OpenHands (o braço que escreve código dentro do card).

`run()` tem a mesma assinatura do laço antigo (llm.chat): (agent, system, messages, tools, call_tool, session) -> Reply.
Cada turno é uma thread própria (o histórico do chat continua vindo do projeto); o checkpoint protege o turno e a pausa.
"""
import json
import operator
import threading
import uuid
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import llm, telemetria
from .agents import Agent

PEDE_OK = "PRECISA DO OK DO DONO"
_cp = None
_cp_lock = threading.Lock()


def checkpointer():
    """Postgres (mesmo banco do worker) quando dá; senão memória do processo (testes, ou banco fora do ar)."""
    global _cp
    with _cp_lock:
        if _cp is None:
            try:
                from langgraph.checkpoint.postgres import PostgresSaver
                from psycopg_pool import ConnectionPool
                from . import runtime
                runtime.ensure_db()
                pool = ConnectionPool(runtime.db_url(), min_size=1, max_size=4, kwargs={"autocommit": True, "prepare_threshold": 0}, open=True)
                saver = PostgresSaver(pool)
                saver.setup()
                _cp = saver
            except Exception:  # noqa: BLE001
                from langgraph.checkpoint.memory import InMemorySaver
                _cp = InMemorySaver()
        return _cp


def use_memory() -> None:
    """Testes: checkpoint em memória."""
    global _cp
    from langgraph.checkpoint.memory import InMemorySaver
    _cp = InMemorySaver()


class Turno(TypedDict, total=False):
    messages: list            # conversa do turno inteira (system + histórico + o que o modelo e as ferramentas disseram)
    pendentes: list           # chamadas de ferramenta que o modelo pediu e ainda não rodaram (uma por vez)
    custo: Annotated[float, operator.add]
    tin: Annotated[int, operator.add]
    tout: Annotated[int, operator.add]
    rodadas: int


def _build(agent: Agent, tools: list, call_tool, session: str, max_turns: int):
    def modelo(s: Turno) -> Turno:
        if s.get("rodadas", 0) >= max_turns:
            msg = {"role": "assistant", "content": "(parei: muitas ações seguidas nesta mensagem; me diga como seguir)"}
            return {"messages": s["messages"] + [msg], "pendentes": []}
        if s.get("custo", 0.0) >= agent.budget_usd:
            raise llm.BudgetExceeded(f"{agent.display} passou do teto desta mensagem (US$ {s.get('custo', 0.0):.4f} / {agent.budget_usd})")
        raw = llm._create(agent, model=agent.model, temperature=agent.temperature, max_tokens=agent.max_tokens,
                          messages=s["messages"], tools=tools or None,
                          extra_body={"metadata": {"generation_name": f"{agent.name}#{s.get('rodadas', 0)}",
                                                   "tags": [f"agent:{agent.name}"]}})   # o trace (nome, sessão) é o do leona
        completion = raw.parse()
        msg = completion.choices[0].message.model_dump(exclude_none=True)
        u = completion.usage
        calls = [{"id": tc["id"], "name": tc["function"]["name"], "args": tc["function"].get("arguments") or "{}"}
                 for tc in msg.get("tool_calls") or []]
        return {"messages": s["messages"] + [msg], "pendentes": calls, "rodadas": s.get("rodadas", 0) + 1,
                "custo": float(raw.headers.get("x-litellm-response-cost") or 0.0),
                "tin": u.prompt_tokens if u else 0, "tout": u.completion_tokens if u else 0}

    def ferramentas(s: Turno) -> Turno:
        tc = s["pendentes"][0]
        try:
            args = json.loads(tc["args"]) if isinstance(tc["args"], str) else dict(tc["args"])
        except json.JSONDecodeError:
            args = {}
        with telemetria.passo(f"ferramenta: {tc['name']}", tipo="tool", input=args) as obs:
            result = call_tool(tc["name"], dict(args))
            pede = isinstance(result, str) and result.startswith(PEDE_OK)
            telemetria.fim(obs, output=result, level="ERROR" if str(result).startswith("ERRO") else ("WARNING" if pede else None),
                           metadata={"pediu_ok_do_dono": pede})
        if isinstance(result, str) and result.startswith(PEDE_OK):
            # pausa de verdade: o estado está salvo; ao retomar, este nó roda de novo e o interrupt devolve a resposta
            decisao = interrupt({"ferramenta": tc["name"], "args": args, "motivo": result})
            ok = bool((decisao or {}).get("ok"))
            with telemetria.passo(f"ferramenta: {tc['name']} (depois do OK)", tipo="tool", input=args,
                                  metadata={"dono_autorizou": ok}) as obs:
                result = call_tool(tc["name"], {**args, "_dono_ok": ok}) if ok else \
                    "O dono NÃO autorizou. Não rode isso; diga a ele que não rodou e pergunte se quer outra coisa."
                telemetria.fim(obs, output=result)
        msg = {"role": "tool", "tool_call_id": tc["id"], "content": str(result)}
        return {"messages": s["messages"] + [msg], "pendentes": s["pendentes"][1:]}

    g = StateGraph(Turno)
    g.add_node("modelo", modelo)
    g.add_node("ferramentas", ferramentas)
    g.add_edge(START, "modelo")
    g.add_conditional_edges("modelo", lambda s: "ferramentas" if s.get("pendentes") else END, ["ferramentas", END])
    g.add_conditional_edges("ferramentas", lambda s: "ferramentas" if s.get("pendentes") else "modelo", ["ferramentas", "modelo"])
    return g


def _reply(graph, cfg) -> llm.Reply:
    st = graph.get_state(cfg)
    v = st.values
    if st.interrupts:
        r = llm.Reply("", v.get("custo", 0.0), v.get("tin", 0), v.get("tout", 0))
        r.pendente = {"thread": cfg["configurable"]["thread_id"], **st.interrupts[0].value}
        return r
    last = next((m for m in reversed(v.get("messages", [])) if m.get("role") == "assistant"), {})
    return llm.Reply(last.get("content") or "", v.get("custo", 0.0), v.get("tin", 0), v.get("tout", 0))


def run(agent: Agent, system: str, messages: list[dict], *, tools: list, call_tool, session: str,
        max_turns: int = 12, thread: str | None = None) -> llm.Reply:
    graph = _build(agent, tools, call_tool, session, max_turns).compile(checkpointer=checkpointer())
    cfg = {"configurable": {"thread_id": thread or f"{session}:{agent.name}:{uuid.uuid4().hex[:10]}"}}
    graph.invoke({"messages": [{"role": "system", "content": system}, *messages], "pendentes": [], "rodadas": 0}, cfg)
    return _reply(graph, cfg)


def resume(agent: Agent, thread: str, ok: bool, *, tools: list, call_tool, session: str, max_turns: int = 12) -> llm.Reply:
    """Continua um turno pausado esperando o OK do dono (o painel pode ter reiniciado no meio)."""
    graph = _build(agent, tools, call_tool, session, max_turns).compile(checkpointer=checkpointer())
    cfg = {"configurable": {"thread_id": thread}}
    if not graph.get_state(cfg).interrupts:
        raise ValueError("esse pedido de OK não está mais esperando resposta")
    graph.invoke(Command(resume={"ok": ok}), cfg)
    return _reply(graph, cfg)
