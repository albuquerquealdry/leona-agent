"""Painel local (stdlib): gatos (criar/configurar) e projetos (planejar com o líder até os cards ficarem prontos).

Segurança: só escuta em 127.0.0.1; confere o cabeçalho Host (contra DNS rebinding) e exige JSON nos POSTs
(um site qualquer não consegue disparar POST JSON para o painel sem preflight de CORS).
"""
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

from . import agents, alvos, ambiente, aprovacoes, apps, capacidades, catalogo, ferramentas, chat, execucao, keys, ops, planner, projetos, provedores, skills
from .config import GATEWAY_KEY, GATEWAY_URL, ROOT

WEB = ROOT / "web" / "out"   # gerado por `npm run build` em web/ (Next.js, export estático)
_GW = GATEWAY_URL.rsplit("/v1", 1)[0]
GATEWAY_DOWN = "O gateway (LiteLLM, porta 4000) não respondeu. Confira se o Docker está aberto e rode docker compose up -d na pasta infra/."


def models() -> list[str]:
    r = requests.get(f"{_GW}/v1/models", headers={"Authorization": f"Bearer {GATEWAY_KEY}"}, timeout=10)
    r.raise_for_status()
    return [m["id"] for m in r.json()["data"] if m["id"] != "mock"]


def meta() -> dict:
    return {"papeis": list(agents.PAPEIS), "especialidades": list(agents.ESPECIALIDADES), "etapas": list(projetos.ETAPAS),
            "capacidades": capacidades.view(),
            "cat": {"shapes": list(agents.CAT_SHAPES), "patterns": list(agents.CAT_PATTERNS), "accessories": list(agents.CAT_ACCESSORIES)}}


def save_agent(body: dict) -> dict:
    a = agents.validate(body)
    exists = (agents.AGENTS_DIR / f"{a.name}.md").exists()
    if body.get("novo") and exists:
        raise ValueError(f"já existe um gato chamado {a.name}")
    agents.save_agent(a)
    note = ""
    try:   # chave virtual própria no gateway (orçamento diário); se o gateway estiver fora, salva mesmo assim
        k = keys.load_keys()
        keys.sync_agent(a, k)
        keys._save(k)
    except Exception:  # noqa: BLE001
        note = "Gato salvo, mas o gateway não respondeu para criar a chave dele (ele usa a chave geral por enquanto)."
    return {"ok": True, "agente": agents.to_dict(a), "aviso": note}


def live_now() -> str:
    """Mudou o catálogo: já põe no ar (recria o gateway), a não ser que tenha card rodando."""
    if execucao.busy():
        return "Salvo no arquivo. Tem card rodando, então o gateway não foi reiniciado: clique em Aplicar quando ele terminar."
    provedores.apply(False)
    return "Salvo e no ar: já dá para escolher na tela Gatos."


def env_view() -> dict:
    g = ambiente.geral()
    return {"slug": ambiente.GERAL, "ambiente": {"hosts": ambiente.own(g, "hosts")}, "alvos": alvos.public(g)}


def project_view(p: dict) -> dict:
    team = {a.name: a for a in agents.team()}
    try:
        app = apps.status(p["slug"])
    except Exception:  # noqa: BLE001 - docker fora do ar não pode derrubar a tela
        app = None
    return {**p, "problemas": projetos.problemas(p, team), "ordem": projetos.ordem(p), "execucao": execucao.view(p),
            "chat": chat.timeline(p), "app": app, "pensando": chat.THINKING.get(p["slug"]), "alvos": alvos.public(p),
            "aprovacoes": aprovacoes.historico(p["slug"], 30)}


def make_handler(port: int):
    allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, default=str, ensure_ascii=False)).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _static(self, route: str):
            """Serve web/out: /gatos/ -> gatos/index.html. Nunca sai da pasta (resolve + relative_to)."""
            if not WEB.exists():
                return self._send(503, "Front não gerado. Rode: scripts/build-web.sh", "text/plain")
            rel = route.lstrip("/")
            target = (WEB / rel).resolve()
            try:
                target.relative_to(WEB.resolve())
            except ValueError:
                return self._send(404, {"erro": "não encontrado"})
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file() and (WEB / (rel + ".html")).is_file():
                target = WEB / (rel + ".html")
            if not target.is_file():
                return self._send(404, (WEB / "404.html").read_bytes() if (WEB / "404.html").exists() else "não encontrado", "text/html")
            return self._send(200, target.read_bytes(), mimetypes.guess_type(str(target))[0] or "application/octet-stream")

        def _guard(self) -> bool:
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"erro": "host não permitido"})
                return False
            return True

        def _run(self, fn):
            try:
                self._send(200, fn())
            except FileNotFoundError as e:
                self._send(404, {"erro": str(e)})
            except (ValueError, KeyError) as e:
                self._send(400, {"erro": str(e)})
            except execucao.openhands.Unavailable as e:
                self._send(503, {"erro": str(e)})
            except requests.RequestException:
                self._send(502, {"erro": GATEWAY_DOWN})
            except ferramentas.Indisponivel as e:
                self._send(503, {"erro": str(e)})
            except RuntimeError as e:      # erro devolvido por uma ferramenta (mensagem já é para gente)
                self._send(400, {"erro": str(e)})
            except Exception as e:  # noqa: BLE001
                self._send(500, {"erro": f"{type(e).__name__}: {e}"})

        def do_GET(self):  # noqa: N802
            if not self._guard():
                return
            route = self.path.split("?", 1)[0]
            if not route.startswith("/api/"):
                return self._static(route)
            if route == "/api/meta":
                return self._run(meta)
            if route == "/api/modelos":
                return self._run(models)
            if route == "/api/provedores":
                return self._run(provedores.view)
            if route == "/api/ops/chave":
                return self._run(lambda: {"chave": ops.public_key()})
            if route == "/api/gatos/catalogo":
                return self._run(catalogo.load)
            if route == "/api/ambiente":
                return self._run(env_view)
            if route == "/api/ambiente/ops":
                return self._run(lambda: {"historico": ops.history(ambiente.GERAL)})
            if route == "/api/alvos/tipos":
                return self._run(alvos.tipos_view)
            if route == "/api/skills":
                return self._run(skills.list_with_users)
            if route == "/api/avaliacoes":
                from . import avaliacao
                return self._run(avaliacao.view)
            if m := re.fullmatch(r"/api/avaliacoes/([a-z0-9-]+)", route):
                from . import avaliacao
                return self._run(lambda: avaliacao.detalhe(m[1]))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/ops", route):
                return self._run(lambda: {"historico": ops.history(m[1])})
            if m := re.fullmatch(r"/api/provedores/([a-z0-9-]+)/catalogo", route):
                return self._run(lambda: provedores.catalog(m[1], "todos" not in self.path))
            if route == "/api/agentes":
                return self._run(lambda: [{**agents.to_dict(a), "capacidades_efetivas": capacidades.of(a)} for a in agents.list_agents()])
            if m := re.fullmatch(r"/api/agentes/([a-z0-9-]+)", route):
                return self._run(lambda: (lambda a: {**agents.to_dict(a), "capacidades_efetivas": capacidades.of(a)})(agents.load_agent(m[1])))
            if route == "/api/projetos":
                return self._run(projetos.list_all)
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)", route):
                return self._run(lambda: project_view(projetos.load(m[1])))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/cards/(C\d+)/atividade", route):
                from urllib.parse import parse_qs
                t = parse_qs(self.path.partition("?")[2]).get("t", [""])[0]
                return self._run(lambda: execucao.activity(m[1], m[2], int(t) if t.isdigit() else None))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/cards/(C\d+)/(diff|log)", route):
                def text():
                    fn = execucao.diff if m[3] == "diff" else execucao.log_tail
                    return {"texto": fn(m[1], m[2])}
                return self._run(text)
            self._send(404, {"erro": "não encontrado"})

        def do_POST(self):  # noqa: N802
            if not self._guard():
                return
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._send(415, {"erro": "use application/json"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
            except json.JSONDecodeError:
                return self._send(400, {"erro": "JSON inválido"})
            route = self.path
            if route == "/api/agentes":
                return self._run(lambda: save_agent(body))
            if route == "/api/ops/chave":
                return self._run(lambda: {"chave": ops.ensure_key()})
            if route == "/api/skills":
                return self._run(lambda: skills.save(body))
            if route == "/api/avaliacoes/rodar":
                from . import avaliacao
                return self._run(lambda: avaliacao.iniciar(str(body.get("dataset", "")), body.get("vezes", 3), str(body.get("nota") or "")))
            if m := re.fullmatch(r"/api/skills/([a-z0-9-]+)/gatos", route):
                return self._run(lambda: skills.set_cats(m[1], body.get("gatos") or []))
            if m := re.fullmatch(r"/api/skills/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (skills.delete(m[1]), {"ok": True})[1])
            if route == "/api/ambiente/alvos":
                return self._run(lambda: (alvos.save(ambiente.GERAL, body), env_view())[1])
            if m := re.fullmatch(r"/api/ambiente/alvos/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (alvos.remove(ambiente.GERAL, m[1]), env_view())[1])
            if m := re.fullmatch(r"/api/ambiente/alvos/([a-z0-9-]+)/testar", route):
                return self._run(lambda: ferramentas.call("testar_alvo", projeto=ambiente.GERAL, alvo=m[1]))
            if route == "/api/ambiente/hosts":
                return self._run(lambda: (ops.save_host(ambiente.GERAL, body), env_view())[1])
            if m := re.fullmatch(r"/api/ambiente/hosts/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (ops.remove_host(ambiente.GERAL, m[1]), env_view())[1])
            if m := re.fullmatch(r"/api/ambiente/hosts/([a-z0-9-]+)/testar", route):
                return self._run(lambda: ferramentas.call("testar_conexao", projeto=ambiente.GERAL, maquina=m[1]))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/alvos", route):
                return self._run(lambda: (alvos.save(m[1], body), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/alvos/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (alvos.remove(m[1], m[2]), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/alvos/([a-z0-9-]+)/testar", route):
                return self._run(lambda: ferramentas.call("testar_alvo", projeto=m[1], alvo=m[2]))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/hosts", route):
                return self._run(lambda: (ops.save_host(m[1], body), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/hosts/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (ops.remove_host(m[1], m[2]), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/hosts/([a-z0-9-]+)/testar", route):
                return self._run(lambda: ferramentas.call("testar_conexao", projeto=m[1], maquina=m[2]))
            if route == "/api/provedores/modelos":
                def add():
                    r = provedores.add(body)
                    return {**provedores.view(), "aviso": r["aviso"] or live_now(), "novo": r["nome"]}
                return self._run(add)
            if m := re.fullmatch(r"/api/provedores/modelos/([a-z0-9.-]+)/reserva", route):
                def reserve():
                    provedores.set_reserve(m[1], str(body.get("reserva") or "") or None)
                    try:   # a chave virtual de cada gato precisa liberar a reserva, senão o gateway recusa o desvio
                        keys.sync_all()
                    except Exception:  # noqa: BLE001
                        pass
                    return {**provedores.view(), "aviso": live_now()}
                return self._run(reserve)
            if m := re.fullmatch(r"/api/provedores/modelos/([a-z0-9.-]+)/apagar", route):
                def rm():
                    provedores.remove(m[1])
                    return {**provedores.view(), "aviso": live_now()}
                return self._run(rm)
            if m := re.fullmatch(r"/api/provedores/([a-z0-9-]+)/chave", route):
                def key():
                    r = provedores.set_key(m[1], str(body.get("chave", "")), execucao.busy())
                    return {**provedores.view(), "aviso": r["aviso"]}
                return self._run(key)
            if route == "/api/provedores/aplicar":
                return self._run(lambda: (provedores.apply(execucao.busy()), provedores.view())[1])
            if m := re.fullmatch(r"/api/agentes/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (agents.delete_agent(m[1]), {"ok": True})[1])
            if route == "/api/projetos":
                def create():
                    lider = str(body.get("lider", ""))
                    if agents.load_agent(lider).papel != "lider":
                        raise ValueError(f"{lider} não é líder; escolha um gato com papel líder")
                    return projetos.new(str(body.get("nome", "")), lider)
                return self._run(create)
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/mensagem", route):
                def talk():
                    text = str(body.get("texto", "")).strip()
                    if not text:
                        raise ValueError("escreva alguma coisa")
                    return project_view(chat.route(m[1], text, background=True))
                return self._run(talk)
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/pronto", route):
                def ready():
                    p = projetos.load(m[1])
                    projetos.marcar_pronto(p, {a.name: a for a in agents.team()})
                    projetos.save(p)
                    return project_view(p)
                return self._run(ready)
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/executar", route):
                return self._run(lambda: execucao.start(m[1], body.get("card") or None))
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/cards/(C\d+)/replanejar", route):
                return self._run(lambda: (execucao.replan(m[1], m[2], background=True), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/cards/(C\d+)/(aprovar|ajustar|fila)", route):
                def act():
                    if m[3] == "aprovar":
                        return execucao.approve(m[1], m[2], background=True)
                    if m[3] == "ajustar":
                        return execucao.redo(m[1], m[2], str(body.get("feedback", "")))
                    return execucao.back_to_queue(m[1], m[2])
                return self._run(act)
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/app/parar", route):
                return self._run(lambda: (apps.stop(m[1]), project_view(projetos.load(m[1])))[1])
            if m := re.fullmatch(r"/api/projetos/([a-z0-9-]+)/apagar", route):
                return self._run(lambda: (projetos.delete(m[1]), {"ok": True})[1])
            self._send(404, {"erro": "não encontrado"})

    return H


def serve_panel(port: int = 8088) -> None:
    # Primeiro pega a porta: se já houver um painel rodando, este morre aqui, ANTES do recover() derrubar os cards
    # que o outro painel está executando (aconteceu: um segundo painel subido por engano matou um card no meio).
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(port))
    execucao.recover()
    try:
        ambiente.ensure_avulso()      # projeto fixo para pedidos fora de projeto
    except Exception:  # noqa: BLE001
        pass
    print(f"painel em http://localhost:{port}  (Ctrl+C para sair)", flush=True)
    srv.serve_forever()
