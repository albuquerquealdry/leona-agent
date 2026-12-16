"""Grafo de desenvolvimento: Planner -> Coder (ferramentas) -> Tester (testes de verdade) -> Reviewer.

O Tester não é um modelo: é o pytest rodando no worktree. O Reviewer só entra quando os testes passam.
"""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .agents import load_agent
from .flow import Flow, load_flow
from .llm import ask, ask_tools
from .workspace import TOOLS, Workspace


class DevState(TypedDict):
    run_id: str
    task: str
    plan: str
    tests_ok: bool
    test_output: str
    review: str
    approved: bool
    iteration: int
    max_iterations: int
    max_cost_usd: float
    cost_usd: float
    cost_by_agent: dict[str, float]
    transcript: Annotated[list[dict], operator.add]


def _record(state: DevState, name: str, reply, step: int) -> dict:
    by_agent = dict(state["cost_by_agent"])
    by_agent[name] = by_agent.get(name, 0.0) + reply.cost_usd
    return {
        "cost_usd": state["cost_usd"] + reply.cost_usd,
        "cost_by_agent": by_agent,
        "transcript": [{"step": step, "agent": name, "text": reply.text, "cost_usd": reply.cost_usd,
                        "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}],
    }


def build_dev_graph(ws: Workspace, flow: Flow | None = None):
    flow = flow or load_flow("dev")

    def make_plan(name, st):
        def node(state: DevState) -> dict:
            agent = load_agent(st["agent"])
            msg = f"Tarefa:\n{state['task']}\n\nArquivos do projeto:\n{ws.list_files(ws.workdir)}"
            reply = ask(agent, msg, run_id=state["run_id"], step=0, spent_by_agent=state["cost_by_agent"].get(agent.name, 0.0))
            return {"plan": reply.text, **_record(state, agent.name, reply, 0)}
        return node

    def make_code(name, st):
        def node(state: DevState) -> dict:
            agent = load_agent(st["agent"])
            it = state["iteration"] + 1
            msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
            if not state["tests_ok"] and state["test_output"]:
                msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
            if state["review"] and not state["approved"]:
                msg += f"\n\nO Reviewer REPROVOU. Parecer:\n{state['review']}"
            reply = ask_tools(agent, msg, run_id=state["run_id"], step=it, tools=TOOLS, call_tool=ws.call,
                              spent_by_agent=state["cost_by_agent"].get(agent.name, 0.0))
            return {"iteration": it, "review": "", **_record(state, agent.name, reply, it)}
        return node

    def make_tests(name, st):
        def node(state: DevState) -> dict:
            ok, out = ws.run_tests()
            line = out.strip().splitlines()[-1] if out.strip() else ""
            return {"tests_ok": ok, "test_output": out, "transcript": [
                {"step": state["iteration"], "agent": "tester", "text": ("PASSARAM: " if ok else "FALHARAM: ") + line,
                 "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    def make_review(name, st):
        def node(state: DevState) -> dict:
            agent = load_agent(st["agent"])
            msg = (f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\n"
                   f"Resultado dos testes (passando):\n{state['test_output']}\n\nDiff:\n```diff\n{ws.diff()}\n```")
            reply = ask(agent, msg, run_id=state["run_id"], step=state["iteration"],
                        spent_by_agent=state["cost_by_agent"].get(agent.name, 0.0))
            first = reply.text.strip().splitlines()[0].upper() if reply.text.strip() else ""
            return {"review": reply.text, "approved": "VEREDITO: APROVADO" in first,
                    **_record(state, agent.name, reply, state["iteration"])}
        return node

    makers = {"plan": make_plan, "code": make_code, "tests": make_tests, "review": make_review}
    end = lambda t: END if t == "end" else t  # noqa: E731

    g = StateGraph(DevState)
    for name, st in flow.steps.items():
        g.add_node(name, makers[st["type"]](name, st))
    g.add_edge(START, flow.start)
    for name, st in flow.steps.items():
        kind = st["type"]
        if kind in ("plan", "code"):
            g.add_edge(name, end(st["next"]))
        elif kind == "tests":
            ok, bad = end(st["on_pass"]), end(st["on_fail"])
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad: ok if s["tests_ok"] else (bad if _can_continue(s) else END),
                                    {t: t for t in {ok, bad, END}})
        else:
            ok, bad = end(st["on_approve"]), end(st["on_reject"])
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad: ok if s["approved"] else (bad if _can_continue(s) else END),
                                    {t: t for t in {ok, bad, END}})
    return g.compile()


def _can_continue(state: DevState) -> bool:
    return state["iteration"] < state["max_iterations"] and state["cost_usd"] < state["max_cost_usd"]
