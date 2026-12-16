"""Toda chamada de modelo passa pelo gateway LiteLLM (nunca direto no provider)."""
from dataclasses import dataclass

from openai import OpenAI

from .agents import Agent
from .config import GATEWAY_KEY, GATEWAY_URL

_client = OpenAI(base_url=GATEWAY_URL, api_key=GATEWAY_KEY or "sem-chave")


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
    raw = _client.chat.completions.with_raw_response.create(
        model=agent.model,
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
