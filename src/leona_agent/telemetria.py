"""INSTRUMENTAÇÃO (Langfuse v4, OpenTelemetry): o leona cria os traces; o LiteLLM aninha as chamadas de modelo dentro.

- Um trace por unidade de trabalho: turno de chat, execução de card, apply. `session_id` = projeto, `user_id` = gato,
  tags e metadados (card, tentativa, capacidades). Os nós do grafo e cada ferramenta viram observações filhas.
- As chamadas ao LiteLLM levam o cabeçalho W3C `traceparent` do passo atual: a geração aparece DENTRO do trace
  (testado contra o langfuse_otel do LiteLLM).
- O OpenHands não manda traceparent; as chamadas dele são identificadas pela chave virtual do run (alias do card).
- Resultados (aprovado de primeira, tentativas, apply ok, revisão barrou...) entram como scores no trace do card.

Desligado nos testes e quando não há chaves (LEONA_TELEMETRIA=0 desliga de propósito). Nada aqui pode derrubar o leona.
"""
import os
from contextlib import contextmanager, nullcontext

_lf = None
_off = False


def enabled() -> bool:
    return not _off and os.environ.get("LEONA_TELEMETRIA", "1") != "0" and bool(os.environ.get("LANGFUSE_PUBLIC_KEY"))


def disable() -> None:
    global _off
    _off = True


def client():
    global _lf
    if not enabled():
        return None
    if _lf is None:
        try:
            from langfuse import Langfuse
            from .config import LANGFUSE_URL
            _lf = Langfuse(public_key=os.environ["LANGFUSE_PUBLIC_KEY"], secret_key=os.environ["LANGFUSE_SECRET_KEY"],
                           base_url=LANGFUSE_URL, environment=os.environ.get("LEONA_AMBIENTE", "leona"))
        except Exception:  # noqa: BLE001
            disable()
            return None
    return _lf


def _clip(v, n: int = 4000):
    if isinstance(v, str):
        return v if len(v) <= n else v[:n] + f"... (+{len(v) - n})"
    if isinstance(v, dict):
        return {k: _clip(x, n) for k, x in v.items() if not str(k).startswith("_")}
    if isinstance(v, list):
        return [_clip(x, n) for x in v[:50]]
    return v


@contextmanager
def trabalho(nome: str, *, tipo: str = "agent", session: str | None = None, user: str | None = None,
             tags: list | None = None, metadata: dict | None = None, input=None):
    """Abre o trace de uma unidade de trabalho (raiz). Devolve a observação (ou None, se desligado)."""
    lf = client()
    if lf is None:
        yield None
        return
    try:
        from langfuse import propagate_attributes
        obs_cm = lf.start_as_current_observation(name=nome, as_type=tipo, input=_clip(input), metadata=_clip(metadata or {}))
        attrs = propagate_attributes(session_id=session, user_id=user, tags=tags, trace_name=nome,
                                     metadata={k: str(v)[:200] for k, v in (metadata or {}).items()})
    except Exception:  # noqa: BLE001
        yield None
        return
    with obs_cm as obs, attrs:
        yield obs


@contextmanager
def passo(nome: str, *, tipo: str = "span", input=None, metadata: dict | None = None):
    """Observação filha do trace atual (nó do grafo, ferramenta). Sem trace aberto, não faz nada."""
    lf = client()
    if lf is None:
        yield None
        return
    try:
        cm = lf.start_as_current_observation(name=nome, as_type=tipo, input=_clip(input), metadata=_clip(metadata or {}))
    except Exception:  # noqa: BLE001
        yield None
        return
    with cm as obs:
        yield obs


def fim(obs, *, output=None, level: str | None = None, status: str | None = None, metadata: dict | None = None) -> None:
    if obs is None:
        return
    try:
        kw = {"output": _clip(output)} if output is not None else {}
        if level:
            kw["level"] = level
        if status:
            kw["status_message"] = status[:500]
        if metadata:
            kw["metadata"] = _clip(metadata)
        obs.update(**kw)
    except Exception:  # noqa: BLE001
        pass


def trace_id() -> str | None:
    lf = client()
    try:
        return lf.get_current_trace_id() if lf else None
    except Exception:  # noqa: BLE001
        return None


def traceparent() -> dict:
    """Cabeçalho W3C do passo atual, para o LiteLLM aninhar a geração no nosso trace."""
    if client() is None:
        return {}
    try:
        from opentelemetry import trace as ot
        ctx = ot.get_current_span().get_span_context()
        if not ctx.is_valid:
            return {}
        return {"traceparent": f"00-{ctx.trace_id:032x}-{ctx.span_id:016x}-01"}
    except Exception:  # noqa: BLE001
        return {}


def pontuar(trace: str | None, nome: str, valor, *, comentario: str | None = None, session: str | None = None) -> None:
    """Score de resultado (vai para o trace do card/turno; também por sessão quando não há trace)."""
    lf = client()
    if lf is None or (not trace and not session):
        return
    try:
        if isinstance(valor, bool):
            dt, v = "BOOLEAN", 1.0 if valor else 0.0
        elif isinstance(valor, (int, float)):
            dt, v = "NUMERIC", float(valor)
        else:
            dt, v = "CATEGORICAL", str(valor)
        lf.create_score(name=nome, value=v, data_type=dt, trace_id=trace, session_id=None if trace else session,
                        comment=(comentario or None) and comentario[:500])
    except Exception:  # noqa: BLE001
        pass


def flush() -> None:
    lf = client()
    if lf is not None:
        try:
            lf.flush()
        except Exception:  # noqa: BLE001
            pass


def nada():
    return nullcontext()
