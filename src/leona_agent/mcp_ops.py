"""SERVIDOR DE FERRAMENTAS de operações (fase 12, etapa 3): MCP (spec 2026-07-28, SDK mcp 2.3.0).

É aqui, e só aqui, que ficam as ferramentas perigosas e os segredos que elas usam: comandos nas máquinas (com a
política de ops.classify), deploy, teste de alvos, plano e apply do OpenTofu (chave SSH do leona, cofre de tokens,
state). O painel, o chat dos gatos e o worker só CHAMAM estas ferramentas (ferramentas.py); nenhum deles precisa ler
segredo. Hoje é um processo separado (`leona mcp-ops`, 127.0.0.1:8765, token em runs/ops/mcp.token); na etapa de
containers vira um container próprio, o único com o cofre montado.

O que o dono autorizou (dono_ok) é decidido pelo painel a partir da mensagem dele; a aprovação em si fica registrada
em aprovacoes, pelo servidor, junto do efeito.
"""
import os
import secrets
from pathlib import Path

import functools

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import alvos, iac, ops
from .config import RUNS_DIR

TOKEN_FILE = RUNS_DIR / "ops" / "mcp.token"
PORT = int(os.environ.get("LEONA_MCP_PORT", "8765"))

server = MCPServer(name="leona-ops", version="1", instructions="Ferramentas de operações do leona: máquinas, deploy e IaC.")


def _expected(fn):
    """Erro esperado (máquina desconhecida, sem chave, plano velho...) volta como mensagem clara para quem chamou."""
    @functools.wraps(fn)
    def wrap(*a, **k):
        try:
            return fn(*a, **k)
        except (ValueError, FileNotFoundError, KeyError, RuntimeError) as e:
            raise ToolError(str(e)) from None
    return wrap


@server.tool(description="Roda um comando shell numa máquina do projeto, com a política de comandos do leona.")
@_expected
def rodar_comando(projeto: str, gato: str, maquina: str, comando: str, dono_ok: bool = False) -> str:
    return ops.execute(projeto, gato, maquina, comando, owner_ok=dono_ok)


@server.tool(description="Confere se dá para entrar numa máquina do projeto por SSH.")
@_expected
def testar_conexao(projeto: str, maquina: str) -> dict:
    return ops.test_host(projeto, maquina)


@server.tool(description="Confere o acesso a um alvo de IaC (ex: Proxmox): versão, templates e IDs em uso.")
@_expected
def testar_alvo(projeto: str, alvo: str) -> dict:
    return alvos.test(projeto, alvo)


@server.tool(description="Implanta a main aprovada do projeto numa máquina (docker compose up). Precisa do OK do dono.")
@_expected
def implantar(projeto: str, gato: str, maquina: str, dono_ok: bool = False) -> str:
    return ops.deploy(projeto, gato, maquina, owner_ok=dono_ok)


@server.tool(description="Roda o plano do OpenTofu do card (infra/ da branch) e confere contra os alvos.")
@_expected
def iac_plano(projeto: str, card: str, ref: str) -> dict:
    from . import execucao
    return iac.plan(projeto, execucao.repo_of({"slug": projeto}), ref, card)


@server.tool(description="Aplica o plano salvo do card. Só é chamado depois da aprovação registrada do dono.")
@_expected
def iac_aplicar(projeto: str, card: str) -> dict:
    return iac.apply(projeto, card)


@server.tool(description="O que existe num alvo agora: storages, arquivos, redes, máquinas (id, nome, IP) e regras da API.")
@_expected
def inventario_alvo(projeto: str, alvo: str) -> dict:
    return alvos.inventory(projeto, alvo)


@server.tool(description="O que a infraestrutura do projeto já tem (recursos do state do OpenTofu, sem segredo).")
@_expected
def iac_estado(projeto: str) -> dict:
    return iac.state_summary(projeto)


def token() -> str:
    if not TOKEN_FILE.exists():
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(secrets.token_urlsafe(32))
        os.chmod(TOKEN_FILE, 0o600)
    return TOKEN_FILE.read_text().strip()


class _Bearer:
    """Só quem tem o token (painel e worker do leona) chama as ferramentas."""

    def __init__(self, app, expected: str):
        self.app, self.expected = app, expected

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            auth = dict(scope.get("headers") or {}).get(b"authorization", b"").decode()
            if not secrets.compare_digest(auth, f"Bearer {self.expected}"):
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"token invalido"})
                return
        await self.app(scope, receive, send)


def serve() -> None:
    import uvicorn
    app = server.streamable_http_app(stateless_http=True, json_response=True, host="127.0.0.1")
    print(f"leona-ops (MCP) em http://127.0.0.1:{PORT}/mcp", flush=True)
    uvicorn.run(_Bearer(app, token()), host="127.0.0.1", port=PORT, log_level="warning")
