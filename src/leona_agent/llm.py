"""Toda chamada de modelo passa pelo gateway LiteLLM (nunca direto no provider)."""
import json
import os
import time
from dataclasses import dataclass

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from .agents import Agent
from .config import GATEWAY_KEY, GATEWAY_URL
from .keys import key_for

# Teto de cada chamada. O padrão da biblioteca é 600 s x 3 tentativas internas (até 30 min pendurado);
# aqui é uma tentativa de até LEONA_LLM_TIMEOUT e quem repete é o _create, com espera.
LLM_TIMEOUT = float(os.environ.get("LEONA_LLM_TIMEOUT", "240"))
RETRY_WAITS = tuple(float(x) for x in os.environ.get("LEONA_RETRY_WAITS", "4,12,30").split(","))
TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504}
_clients: dict[str, OpenAI] = {}


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Reply:
    text: str
    cost_usd: float
    tokens_in: int
    tokens_out: int
    pendente: dict | None = None      # turno pausado esperando o OK do dono (thread + o que foi pedido)


def _client_for(agent: Agent) -> OpenAI:
    """Cada agente usa a própria chave virtual (budget diário no gateway); sem chave, cai na do gateway."""
    key = key_for(agent.name) or GATEWAY_KEY or "sem-chave"
    if key not in _clients:
        _clients[key] = OpenAI(base_url=GATEWAY_URL, api_key=key, timeout=LLM_TIMEOUT, max_retries=0)
    return _clients[key]


def _is_budget(e: Exception) -> bool:
    return "budget_exceeded" in str(e) or "Budget has been exceeded" in str(e)


def _transient(e: Exception) -> bool:
    if isinstance(e, (APITimeoutError, APIConnectionError)):
        return True
    return isinstance(e, APIStatusError) and e.status_code in TRANSIENT_STATUS and not _is_budget(e)


def _stale_key(e: Exception) -> bool:
    """A chave virtual do gato não libera o modelo dele (trocou de modelo e a chave não acompanhou)."""
    return isinstance(e, APIStatusError) and e.status_code in (401, 403) and "not available for this API key" in str(e)


def _create(agent: Agent, **kwargs):
    """Chama o gateway; em erro passageiro (503, 429, timeout) espera e tenta de novo."""
    from . import telemetria
    tp = telemetria.traceparent()            # a geração aparece dentro do trace aberto (turno, card, apply)
    if tp:
        kwargs["extra_headers"] = {**(kwargs.get("extra_headers") or {}), **tp}
    resynced = False
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            return _client_for(agent).chat.completions.with_raw_response.create(**kwargs)
        except (APIStatusError, APIConnectionError, APITimeoutError) as e:
            if _stale_key(e) and not resynced:   # acerta a chave com o modelo atual e tenta mais uma vez
                from . import keys
                k = keys.load_keys()
                keys.sync_agent(agent, k)
                keys._save(k)
                resynced = True
                continue
            if _is_budget(e):
                raise BudgetExceeded(f"{agent.display}: orçamento diário do gateway esgotado") from e
            if not _transient(e) or attempt == len(RETRY_WAITS):
                raise
            time.sleep(RETRY_WAITS[attempt])


def chat(agent: Agent, system: str, messages: list[dict], *, tools: list, call_tool, session: str,
         max_turns: int = 12) -> Reply:
    """O laço de ferramentas agora é um grafo LangGraph (agente.py); este nome continua para quem já chamava."""
    from . import agente
    return agente.run(agent, system, messages, tools=tools, call_tool=call_tool, session=session, max_turns=max_turns)
