"""Grafo de desenvolvimento: Planner -> Coder (ferramentas) -> Tester (testes de verdade) -> Reviewer.

O Tester não é um modelo: é o pytest rodando no worktree. O Reviewer só entra quando os testes passam.
"""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .agents import load_agent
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


def build_dev_graph(ws: Workspace):
    def planner(state: DevState) -> dict:
        agent = load_agent("planner")
        msg = f"Tarefa:\n{state['task']}\n\nArquivos do projeto:\n{ws.list_files(ws.workdir)}"
        reply = ask(agent, msg, run_id=state["run_id"], step=0)
        return {"plan": reply.text, **_record(state, "planner", reply, 0)}

    def coder(state: DevState) -> dict:
        agent = load_agent("dev-coder")
        it = state["iteration"] + 1
        msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
        if not state["tests_ok"] and state["test_output"]:
            msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
        if state["review"] and not state["approved"]:
            msg += f"\n\nO Reviewer REPROVOU. Parecer:\n{state['review']}"
        reply = ask_tools(agent, msg, run_id=state["run_id"], step=it, tools=TOOLS, call_tool=ws.call,
                          spent_by_agent=state["cost_by_agent"].get("dev-coder", 0.0))
        return {"iteration": it, "review": "", **_record(state, "dev-coder", reply, it)}

    def tester(state: DevState) -> dict:
        ok, out = ws.run_tests()
        line = out.strip().splitlines()[-1] if out.strip() else ""
        return {"tests_ok": ok, "test_output": out, "transcript": [
            {"step": state["iteration"], "agent": "tester", "text": ("PASSARAM: " if ok else "FALHARAM: ") + line,
             "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}

    def reviewer(state: DevState) -> dict:
        agent = load_agent("dev-reviewer")
        msg = (f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\n"
               f"Resultado dos testes (passando):\n{state['test_output']}\n\nDiff:\n```diff\n{ws.diff()}\n```")
        reply = ask(agent, msg, run_id=state["run_id"], step=state["iteration"],
                    spent_by_agent=state["cost_by_agent"].get("dev-reviewer", 0.0))
        first = reply.text.strip().splitlines()[0].upper() if reply.text.strip() else ""
        return {"review": reply.text, "approved": "VEREDITO: APROVADO" in first,
                **_record(state, "dev-reviewer", reply, state["iteration"])}

    def after_tester(state: DevState) -> str:
        if state["tests_ok"]:
            return "reviewer"
        return "coder" if _can_continue(state) else END

    def after_reviewer(state: DevState) -> str:
        if state["approved"]:
            return END
        return "coder" if _can_continue(state) else END

    g = StateGraph(DevState)
    g.add_node("planner", planner)
    g.add_node("coder", coder)
    g.add_node("tester", tester)
    g.add_node("reviewer", reviewer)
    g.add_edge(START, "planner")
    g.add_edge("planner", "coder")
    g.add_edge("coder", "tester")
    g.add_conditional_edges("tester", after_tester, {"reviewer": "reviewer", "coder": "coder", END: END})
    g.add_conditional_edges("reviewer", after_reviewer, {"coder": "coder", END: END})
    return g.compile()


def _can_continue(state: DevState) -> bool:
    return state["iteration"] < state["max_iterations"] and state["cost_usd"] < state["max_cost_usd"]
