"""Cliente das ferramentas de operações (MCP). Painel, chat dos gatos e worker chamam por aqui, nunca ops/iac direto.

Produção: HTTP para o `leona mcp-ops` (LEONA_MCP_URL, padrão http://127.0.0.1:8765/mcp) com o token de runs/ops/mcp.token.
Testes: `use_inprocess()` fala com o mesmo servidor em memória (mesmo código de ferramenta, sem rede).
"""
import json
import os

import anyio

_inprocess = False


def use_inprocess() -> None:
    global _inprocess
    _inprocess = True


class Indisponivel(RuntimeError):
    pass


def _url() -> str:
    return os.environ.get("LEONA_MCP_URL", f"http://127.0.0.1:{os.environ.get('LEONA_MCP_PORT', '8765')}/mcp")


async def _call(name: str, args: dict):
    from mcp.client.client import Client
    from . import mcp_ops
    if _inprocess:
        target = mcp_ops.server
    else:
        import httpx2
        from mcp.client.client import streamable_http_client
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {mcp_ops.token()}"}, timeout=httpx2.Timeout(1200.0, connect=5.0))
        target = streamable_http_client(_url(), http_client=http)
    async with Client(target, read_timeout_seconds=1200) as c:
        return await c.call_tool(name, args)


def call(name: str, **args):
    """Chama a ferramenta e devolve o resultado (dict ou texto). Erro da ferramenta vira RuntimeError com a mensagem."""
    try:
        res = anyio.run(_call, name, args)
    except Exception as e:  # noqa: BLE001
        text = f"{type(e).__name__}: {e}"
        if any(k in text for k in ("ConnectError", "Connection refused", "connect", "401")):
            raise Indisponivel("o serviço de ferramentas (leona mcp-ops) não respondeu; ele precisa estar rodando") from None
        raise RuntimeError(text) from None
    text = "\n".join(getattr(b, "text", "") for b in (res.content or []))
    if res.is_error:
        import re
        msg = re.sub(r"^Error executing tool \w+: ", "", text) or "erro na ferramenta"
        raise RuntimeError(msg)
    if res.structured_content is not None:
        sc = res.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return text
