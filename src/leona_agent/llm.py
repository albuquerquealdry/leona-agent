"""Toda chamada de modelo passa pelo gateway LiteLLM (nunca direto no provider)."""
from dataclasses import dataclass

from openai import APIStatusError, OpenAI

from .agents import Agent
from .config import GATEWAY_KEY, GATEWAY_URL
from .keys import key_for

_clients: dict[str, OpenAI] = {}


def _client_for(agent: Agent) -> OpenAI:
    """Cada agente usa a própria chave virtual (budget diário no gateway); sem chave, cai na do gateway."""
    from . import agents as _agents
    # com modelo forçado (avaliação) a chave do agente não vale: ela só libera o modelo original
    key = (GATEWAY_KEY if _agents.MODEL_OVERRIDE else key_for(agent.name)) or GATEWAY_KEY or "sem-chave"
    if key not in _clients:
        _clients[key] = OpenAI(base_url=GATEWAY_URL, api_key=key)
    return _clients[key]


def _create(agent: Agent, **kwargs):
    try:
        return _client_for(agent).chat.completions.with_raw_response.create(**kwargs)
    except APIStatusError as e:
        if "budget_exceeded" in str(e) or "Budget has been exceeded" in str(e):
            raise BudgetExceeded(f"{agent.name}: orçamento diário do gateway esgotado") from e
        raise


@dataclass
class Reply:
    text: str
    cost_usd: float
    tokens_in: int
    tokens_out: int


class BudgetExceeded(RuntimeError):
    pass


def ask(agent: Agent, user_message: str, *, run_id: str, step: int, spent_by_agent: float = 0.0) -> Reply:
    """Chama o modelo do agente. Marca a chamada com run/agente/etapa para o Langfuse e o custo por tag."""
    if spent_by_agent >= agent.budget_usd:
        raise BudgetExceeded(f"{agent.name} passou do orçamento (US$ {spent_by_agent:.4f} / {agent.budget_usd})")
    raw = _create(
        agent, model=agent.model,
        temperature=agent.temperature,
        max_tokens=agent.max_tokens,
        messages=[
            {"role": "system", "content": agent.system},
            {"role": "user", "content": user_message},
        ],
        extra_body={
            "metadata": {
                "session_id": run_id,
                "trace_name": f"leona-run {run_id}",
                "generation_name": f"{agent.name}#{step}",
                "tags": [f"agent:{agent.name}", f"run:{run_id}"],
            }
        },
    )
    completion = raw.parse()
    cost = float(raw.headers.get("x-litellm-response-cost") or 0.0)
    usage = completion.usage
    return Reply(
        text=completion.choices[0].message.content or "",
        cost_usd=cost,
        tokens_in=usage.prompt_tokens if usage else 0,
        tokens_out=usage.completion_tokens if usage else 0,
    )


def ask_tools(agent: Agent, user_message: str, *, run_id: str, step: int, tools: list, call_tool,
              spent_by_agent: float = 0.0, max_turns: int = 14) -> Reply:
    """Laço de ferramentas: o modelo pede ferramentas, `call_tool(nome, args)` executa, repete até ele concluir."""
    import json

    messages = [{"role": "system", "content": agent.system}, {"role": "user", "content": user_message}]
    total_cost, tin, tout, calls = 0.0, 0, 0, 0
    for _ in range(max_turns):
        if spent_by_agent + total_cost >= agent.budget_usd:
            raise BudgetExceeded(f"{agent.name} passou do orçamento (US$ {spent_by_agent + total_cost:.4f} / {agent.budget_usd})")
        raw = _create(
            agent, model=agent.model, temperature=agent.temperature, max_tokens=agent.max_tokens,
            messages=messages, tools=tools,
            extra_body={"metadata": {
                "session_id": run_id, "trace_name": f"leona-run {run_id}",
                "generation_name": f"{agent.name}#{step}.{calls}",
                "tags": [f"agent:{agent.name}", f"run:{run_id}"],
            }},
        )
        completion = raw.parse()
        total_cost += float(raw.headers.get("x-litellm-response-cost") or 0.0)
        if completion.usage:
            tin += completion.usage.prompt_tokens
            tout += completion.usage.completion_tokens
        calls += 1
        msg = completion.choices[0].message
        if not msg.tool_calls:
            return Reply(msg.content or "", total_cost, tin, tout)
        messages.append(msg.model_dump(exclude_none=True))
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": call_tool(tc.function.name, args)})
    return Reply("(Coder atingiu o limite de turnos de ferramenta)", total_cost, tin, tout)
