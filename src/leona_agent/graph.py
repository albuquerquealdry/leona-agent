"""Grafo Coder <-> Reviewer: o Coder escreve, o Reviewer julga, e voltam até aprovar ou estourar o limite."""
import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .agents import load_agent
from .llm import ask


class State(TypedDict):
    run_id: str
    task: str
    code: str
    review: str
    approved: bool
    iteration: int
    max_iterations: int
    max_cost_usd: float
    cost_usd: float
    cost_by_agent: dict[str, float]
    transcript: Annotated[list[dict], operator.add]


def _extract_code(text: str) -> str:
    match = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    return (match.group(1) if match else text).strip()


def _record(state: State, agent_name: str, reply, step: int) -> dict:
    by_agent = dict(state["cost_by_agent"])
    by_agent[agent_name] = by_agent.get(agent_name, 0.0) + reply.cost_usd
    return {
        "cost_usd": state["cost_usd"] + reply.cost_usd,
        "cost_by_agent": by_agent,
        "transcript": [{
            "step": step, "agent": agent_name, "text": reply.text,
            "cost_usd": reply.cost_usd, "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out,
        }],
    }


def coder_node(state: State) -> dict:
    agent = load_agent("coder")
    iteration = state["iteration"] + 1
    if state["code"]:
        message = (f"Tarefa:\n{state['task']}\n\nSua versão anterior:\n```python\n{state['code']}\n```\n\n"
                   f"Parecer do Reviewer:\n{state['review']}\n\nCorrija os pontos apontados.")
    else:
        message = f"Tarefa:\n{state['task']}"
    reply = ask(agent, message, run_id=state["run_id"], step=iteration,
                spent_by_agent=state["cost_by_agent"].get("coder", 0.0))
    return {"code": _extract_code(reply.text), "iteration": iteration, **_record(state, "coder", reply, iteration)}


def reviewer_node(state: State) -> dict:
    agent = load_agent("reviewer")
    message = f"Tarefa original:\n{state['task']}\n\nCódigo entregue:\n```python\n{state['code']}\n```"
    reply = ask(agent, message, run_id=state["run_id"], step=state["iteration"],
                spent_by_agent=state["cost_by_agent"].get("reviewer", 0.0))
    first_line = reply.text.strip().splitlines()[0].upper() if reply.text.strip() else ""
    approved = "VEREDITO: APROVADO" in first_line
    return {"review": reply.text, "approved": approved, **_record(state, "reviewer", reply, state["iteration"])}


def route_after_review(state: State) -> str:
    if state["approved"]:
        return END
    if state["iteration"] >= state["max_iterations"]:
        return END
    if state["cost_usd"] >= state["max_cost_usd"]:
        return END
    return "coder"


def build_graph():
    g = StateGraph(State)
    g.add_node("coder", coder_node)
    g.add_node("reviewer", reviewer_node)
    g.add_edge(START, "coder")
    g.add_edge("coder", "reviewer")
    g.add_conditional_edges("reviewer", route_after_review, {"coder": "coder", END: END})
    return g.compile()
