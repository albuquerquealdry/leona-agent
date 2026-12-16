"""Grafo de desenvolvimento montado a partir de um fluxo (flows/*.yaml).

Tipos: plan, code, tests (pytest de verdade, sem modelo), review e o genérico `agent`.
Travas: iterações do `code`, custo da rodada e total de passos, para nenhum laço rodar para sempre.
"""
import hashlib
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from dataclasses import replace

from . import toolkit
from .agents import effective_grants, load_agent
from .toolruntime import Runtime
from .flow import Flow, load_flow
from . import harness as harness_mod
from .keys import spend_of
from .llm import Reply, ask, ask_tools
from .workspace import TOOLS, Workspace


def _merge(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class DevState(TypedDict):
    run_id: str
    task: str
    plan: str
    tests_ok: bool
    test_output: str
    review: str
    approved: bool
    iteration: int
    steps: int
    max_iterations: int
    max_cost_usd: float
    cost_usd: float
    cost_by_agent: dict[str, float]
    notes: Annotated[dict, _merge]
    paused_at: str          # passo em que o fluxo parou esperando aprovação ('' = não pausou)
    gates_passed: list      # passos cuja aprovação já foi dada (cada pausa vale uma vez)
    sandbox_ok: bool
    sandbox_log: str
    sandbox_url: str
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


def _verdict(text: str) -> bool:
    first = text.strip().splitlines()[0].upper() if text.strip() else ""
    return "VEREDITO: APROVADO" in first


def _tools_for(agent, default_all: bool):
    """Ferramentas que o modelo enxerga = permissões do agente (negadas não aparecem). Sem nenhuma permissão e com default_all,
    o agente recebe as ferramentas locais (comportamento antigo do passo `code`). Devolve (schemas, nomes, agente efetivo)."""
    if not effective_grants(agent) and default_all:
        agent = replace(agent, tools=list(toolkit.WORKSPACE_TOOLS))
    grants = [g for g in effective_grants(agent) if g["policy"] != "deny" and g["tool"] in toolkit.CATALOG]
    return [toolkit.openai_schema(toolkit.CATALOG[g["tool"]]) for g in grants], {g["tool"] for g in grants}, agent


def review_msg(state) -> str:
    """Devolutiva que o coder recebe: parecer do reviewer, ou o pedido de ajuste do próprio dono."""
    if not state.get("review") or state.get("approved"):
        return ""
    rv = state["review"]
    if rv.startswith("Pedido do dono"):
        return f"\n\nO DONO pediu este ajuste (atenda e mantenha o que já estava certo):\n{rv}"
    return f"\n\nO Reviewer REPROVOU. Parecer:\n{rv}"


def sandbox_msg(state) -> str:
    if state.get("sandbox_log") and not state.get("sandbox_ok", True):
        return f"\n\nO SANDBOX (Docker) falhou na última tentativa. Log:\n{state['sandbox_log']}"
    return ""


def gate_steps(flow: Flow, gates: dict[str, bool]) -> dict[str, str]:
    """Quais passos precisam de aprovação ANTES de rodar, e de qual etapa (plan/sandbox) cada um vem."""
    out: dict[str, str] = {}
    if gates.get("plan"):   # depois que o plano existe, antes de gastar com código
        for st in flow.steps.values():
            if st["type"] == "plan" and st.get("next") not in (None, "end"):
                out[st["next"]] = "plan"
    if gates.get("sandbox"):
        for name, st in flow.steps.items():
            if st["type"] == "sandbox":
                out[name] = "sandbox"
    return out


def build_dev_graph(ws: Workspace, flow: Flow | None = None, *, start: str | None = None, pause_before=(), sandbox_up=None):
    flow = flow or load_flow("dev")

    def can_continue(state: DevState) -> bool:
        return (state["iteration"] < state["max_iterations"] and state["cost_usd"] < state["max_cost_usd"]
                and state.get("steps", 0) < flow.max_steps)

    def counted(fn):
        def wrapped(state: DevState) -> dict:
            out = fn(state)
            out["steps"] = state.get("steps", 0) + 1
            return out
        return wrapped

    def spent(state, agent):
        return state["cost_by_agent"].get(agent.name, 0.0)

    def make_plan(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            msg = f"Tarefa:\n{state['task']}\n\nArquivos do projeto:\n{ws.list_files(ws.workdir)}"
            reply = ask(agent, msg, run_id=state["run_id"], step=0, spent_by_agent=spent(state, agent))
            return {"plan": reply.text, **_record(state, agent.name, reply, 0)}
        return node

    def make_code(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            it = state["iteration"] + 1
            msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
            if not state["tests_ok"] and state["test_output"]:
                msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
            msg += review_msg(state) + sandbox_msg(state)
            tools, allowed, agent = _tools_for(agent, default_all=True)
            rt = Runtime(ws, state["run_id"])
            reply = ask_tools(agent, msg, run_id=state["run_id"], step=it, tools=tools, call_tool=lambda n, a: rt.call(agent, n, a),
                              spent_by_agent=spent(state, agent))
            return {"iteration": it, "review": "", **_record(state, agent.name, reply, it)}
        return node

    def make_tests(name, st):
        def node(state):
            ok, out = ws.run_tests()
            line = out.strip().splitlines()[-1] if out.strip() else ""
            return {"tests_ok": ok, "test_output": out, "transcript": [
                {"step": state["iteration"], "agent": "tester", "text": ("PASSARAM: " if ok else "FALHARAM: ") + line,
                 "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    def make_review(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            diff = ws.diff()
            msg = (f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\n"
                   f"Resultado dos testes (passando):\n{state['test_output']}\n\nDiff COMPLETO do trabalho (tudo que este job mudou):\n```diff\n{diff}\n```")
            pedido = (state.get("notes") or {}).get("pedido_do_dono")
            if pedido:
                msg += f"\n\nNesta rodada o dono pediu este ajuste. Confira se foi atendido, considerando também o que já estava feito e aprovado:\n{pedido}"
            reply = ask(agent, msg, run_id=state["run_id"], step=state["iteration"], spent_by_agent=spent(state, agent))
            approved = _verdict(reply.text)
            h = hashlib.sha1(diff.encode()).hexdigest()
            stuck = (not approved) and (state.get("notes") or {}).get("diff_hash") == h   # reprovou de novo e o código não mudou
            return {"review": reply.text, "approved": approved, "notes": {"diff_hash": h, "estagnado": "1" if stuck else ""},
                    **_record(state, agent.name, reply, state["iteration"])}
        return node

    def make_agent(name, st):
        """Passo genérico: monta o contexto pelo `include`, chama o agente (com ferramentas se ele tiver) e guarda a saída."""
        def node(state):
            agent = load_agent(st["agent"])
            parts = [f"Tarefa:\n{state['task']}"]
            for item in st.get("include") or []:
                if item == "plan":
                    parts.append(f"Plano:\n{state['plan']}")
                elif item == "test_output":
                    parts.append(f"Saída dos testes:\n{state['test_output']}")
                elif item == "review":
                    parts.append(f"Parecer anterior:\n{state['review']}")
                elif item == "diff":
                    parts.append(f"Diff:\n```diff\n{ws.diff()}\n```")
                elif str(item).startswith("notes."):
                    key = item.split(".", 1)[1]
                    parts.append(f"{key}:\n{state.get('notes', {}).get(key, '(ainda não existe)')}")
            if st.get("instruction"):
                parts.append(st["instruction"])
            parts.append(f"Pasta do projeto: {ws.workdir}")
            msg = "\n\n".join(parts)
            step_no = state["iteration"]
            tools, allowed, agent = _tools_for(agent, default_all=False)
            if tools:
                rt = Runtime(ws, state["run_id"])
                reply = ask_tools(agent, msg, run_id=state["run_id"], step=step_no, tools=tools, call_tool=lambda n, a: rt.call(agent, n, a),
                                  spent_by_agent=spent(state, agent))
            else:
                reply = ask(agent, msg, run_id=state["run_id"], step=step_no, spent_by_agent=spent(state, agent))
            out = {"notes": {st.get("output", name): reply.text}, **_record(state, agent.name, reply, step_no)}
            if st.get("verdict"):
                out.update({"review": reply.text, "approved": _verdict(reply.text)})
            return out
        return node

    def make_harness(name, st):
        """Passo com harness externo: ele altera o worktree sozinho; o custo vem da diferença de gasto da chave do agente."""
        def node(state):
            agent = load_agent(st["agent"])
            it = state["iteration"] + 1
            msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
            if not state["tests_ok"] and state["test_output"]:
                msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
            msg += review_msg(state) + sandbox_msg(state)
            before = spend_of(agent.name)
            try:
                spec = harness_mod.resolve(st["harness"], agent, msg)
                code, out = harness_mod.run(spec, ws.root)
                text = f"[{st['harness']} saiu com código {code}]\n{out}"
            except harness_mod.HarnessUnavailable as e:
                text = f"ERRO: {e}"
            cost = max(0.0, spend_of(agent.name) - before)
            return {"iteration": it, "review": "", **_record(state, agent.name, Reply(text, cost, 0, 0), it)}
        return node

    def make_sandbox(name, st):
        def node(state):
            if sandbox_up is None:
                ok, log, url = False, "Este fluxo tem um passo de sandbox, mas a tarefa não pertence a um projeto com ambiente.", None
            else:
                ok, log, url = sandbox_up(ws.root)
            return {"sandbox_ok": ok, "sandbox_log": log, "sandbox_url": url or "", "transcript": [
                {"step": state["iteration"], "agent": "sandbox", "text": ("NO AR: " if ok else "FALHOU: ") + log[-700:],
                 "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    makers = {"sandbox": make_sandbox, "plan": make_plan, "code": make_code, "harness": make_harness, "tests": make_tests, "review": make_review, "agent": make_agent}
    pause = set(pause_before)

    def tgt(t: str) -> str:
        if t == "end":
            return END
        return f"__gate__{t}" if t in pause else t

    g = StateGraph(DevState)
    for name, st in flow.steps.items():
        g.add_node(name, counted(makers[st["type"]](name, st)))
    for t in pause:   # nó de aprovação: pausa uma vez; depois de aprovado deixa passar
        def gate(state, t=t):
            return {"paused_at": "" if t in (state.get("gates_passed") or []) else t}
        g.add_node(f"__gate__{t}", gate)
        g.add_conditional_edges(f"__gate__{t}", lambda s, t=t: t if t in (s.get("gates_passed") or []) else END, {t: t, END: END})
    g.add_edge(START, start or flow.start)
    for name, st in flow.steps.items():
        kind = st["type"]
        if kind in ("plan", "code", "harness") or (kind == "agent" and not st.get("verdict")):
            g.add_edge(name, tgt(st["next"]))
        elif kind in ("tests", "sandbox"):
            ok, bad = tgt(st["on_pass"]), tgt(st["on_fail"])
            flag = "tests_ok" if kind == "tests" else "sandbox_ok"
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad, flag=flag: ok if s.get(flag) else (bad if can_continue(s) else END),
                                    {t: t for t in {ok, bad, END}})
        else:  # review ou agent com verdict
            ok, bad = tgt(st["on_approve"]), tgt(st["on_reject"])
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad: ok if s["approved"] else (bad if can_continue(s) and not (s.get("notes") or {}).get("estagnado") else END),
                                    {t: t for t in {ok, bad, END}})
    return g.compile()
