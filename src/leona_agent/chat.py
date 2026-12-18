"""O chat do projeto com o time inteiro: o líder planeja, e cada gato do time fala do próprio trabalho.

- Quando um gato pega ou termina um card, ele avisa no chat (e, ao terminar, oferece rodar local para o dono validar).
- `@pipoca como está?` fala direto com aquele gato: ele responde com base no que o OpenHands está fazendo de verdade.
- Mensagem sem @ logo depois de uma pergunta de um gato vai para esse gato ("sim" = pode rodar); senão vai para o líder.
- Pelo chat o dono também aprova ou pede ajuste. Aprovar só acontece com pedido explícito do dono na mensagem.

As falas do time ficam em dados/projetos/<slug>.chat.jsonl (só acrescenta linha), separadas da conversa do líder,
para os dois não sobrescreverem um ao outro.
"""
import json
import re
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

from . import apps, execucao, llm, openhands, planner, projetos
from .agents import Agent, list_agents
from .config import DATA_DIR

_lock = threading.Lock()
APPROVE = re.compile(r"aprov|junt[ae]|merge|manda ver|pode subir|pode mandar|pode integrar", re.I)
# só confirmação, sem dizer o que mudar: não serve para descartar o trabalho de um card
BARE = re.compile(r"^\W*(sim|s|ok|okay|pode|pode sim|beleza|blz|isso|claro|bora|vai|manda|show|top|uhum|aham|yes)\W*$", re.I)
HISTORY = 16


def _now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _path(slug: str) -> Path:
    return DATA_DIR / "projetos" / f"{slug}.chat.jsonl"


def messages(slug: str) -> list[dict]:
    path = _path(slug)
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def post(slug: str, quem: str, texto: str, **extra) -> dict:
    msg = {"quem": quem, "texto": texto.strip()[:4000], "em": _now(), **{k: v for k, v in extra.items() if v not in (None, "", [])}}
    with _lock:
        path = _path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
    return msg


def timeline(p: dict) -> list[dict]:
    """Conversa do líder + falas do time, em ordem de tempo."""
    lead = [{**m, "quem": "lider" if m["quem"] == "lider" else m["quem"]} for m in p.get("conversa", [])]
    team = messages(p["slug"])
    both = [(m.get("em", ""), 0, i, m) for i, m in enumerate(lead)] + [(m.get("em", ""), 1, i, m) for i, m in enumerate(team)]
    return [m for *_, m in sorted(both, key=lambda x: (x[0], x[1], x[2]))]


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def mentions(text: str, agents: list[Agent]) -> list[str]:
    """Nomes técnicos dos gatos citados com @ (pelo apelido ou pelo nome, sem ligar para acento/maiúscula)."""
    words = {_norm(w) for w in re.findall(r"@([\wÀ-ÿ-]+)", text)}
    return [a.name for a in agents if _norm(a.name) in words or _norm(a.nick or "") in words]


def pending_cat(p: dict) -> str | None:
    """Se a última fala do chat for uma pergunta de um gato do time, é com ele que a próxima resposta sem @ conversa."""
    tl = timeline(p)
    if not tl:
        return None
    last = tl[-1]
    if last["quem"] in ("voce", "lider"):
        return None
    return last["quem"] if last.get("pergunta") or last["texto"].rstrip().endswith("?") else None


def route(slug: str, text: str, *, chat=None, background: bool = False) -> dict:
    """Para onde vai a mensagem do dono: um gato citado, o gato que acabou de perguntar, ou o líder."""
    p = projetos.load(slug)
    agents = list_agents()
    cited = mentions(text, agents)
    lider = p["lider"]
    team_cited = [n for n in cited if n != lider]
    kw = {"chat": chat} if chat else {}
    if team_cited:
        return cat_turn(slug, team_cited[0], text, background=background, **kw)
    who = None if lider in cited else pending_cat(p)
    if who:
        return cat_turn(slug, who, text, background=background, **kw)
    return planner.turn(slug, text, **kw)


# ---------- um gato do time respondendo ----------

def _clean(text: str, n: int = 380) -> str:
    t = re.sub(r"[*_`#]+", "", text or "").strip()
    t = re.sub(r"\n{2,}", "\n", t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def situation(p: dict, agent: Agent) -> str:
    """O que o gato sabe de si mesmo agora: os cards dele, o que o computador dele está fazendo e se há app rodando."""
    st = execucao.state(p["slug"])
    lines = []
    for c in p["cards"]:
        if c["responsavel"] != agent.name:
            continue
        s = st.get(c["id"], {})
        status = execucao.status_of(p, st, c)
        line = f"- {c['id']} \"{c['titulo']}\": {status}\n  o que o card pede: {c['descricao'][:500]}"
        if c["criterios"]:
            line += "\n  critérios de aceite: " + "; ".join(c["criterios"])
        if s.get("tentativa"):
            line += f" (tentativa {s['tentativa']})"
        if status in ("revisar", "falhou", "feito") and s.get("resultado"):
            line += f"\n  o que eu disse ao terminar: {_clean(s['resultado'], 500)}"
        if s.get("arquivos"):
            line += "\n  arquivos: " + ", ".join(f["arquivo"] for f in s["arquivos"][:12])
        if status == "fazendo":
            log = Path(s.get("log", ""))
            steps = openhands.timeline(log) if s.get("log") and log.exists() else []
            if s.get("inicio"):
                secs = int((datetime.now() - datetime.fromisoformat(s["inicio"])).total_seconds())
                line += f"\n  trabalhando há {secs // 60} min {secs % 60} s"
            if steps:
                line += "\n  últimos passos no meu computador (do mais antigo ao mais novo):\n" + "\n".join(
                    f"    {i + 1}. [{x['tipo']}] {x['titulo']}" + (f" ($ {x['comando'][:80]})" if x.get("comando") else "")
                    + (" (deu erro)" if x.get("erro") else "") for i, x in enumerate(steps[-8:]))
            else:
                line += "\n  meu computador ainda está ligando (o OpenHands leva uns 45 s)"
        lines.append(line)
    app = apps.status(p["slug"])
    out = "Meus cards:\n" + ("\n".join(lines) or "(nenhum card meu neste projeto)")
    out += f"\n\nApp rodando local agora: {app['url']} (versão do {app['card']})" if app and app.get("url") else "\n\nNenhum app rodando local agora."
    r = p.get("resumo", {})
    out += f"\n\nProjeto: {r.get('objetivo') or '-'}" + (f"\nNotas do projeto: {r['notas']}" if r.get("notas") else "")
    recent = [m for m in timeline(p)[-12:]]
    if recent:
        names = {a.name: a.display for a in list_agents()}
        out += "\n\nConversa recente no chat do projeto (inclui o que o líder combinou com o dono):\n" + "\n".join(
            f"- {('Dono' if m['quem'] == 'voce' else 'Líder' if m['quem'] == 'lider' else names.get(m['quem'], m['quem']))}: {_clean(m['texto'], 300)}"
            for m in recent)
    nxt = execucao.next_card(p, st) if p["etapa"] == "pronto" else None
    if nxt:
        out += f"\nPróximo card pronto para começar no projeto: {nxt['id']} \"{nxt['titulo']}\" (de {nxt['responsavel']})."
    return out


def system_for(p: dict, agent: Agent) -> str:
    out = (f"Você é {agent.display}, um gato do time de desenvolvimento do dono. {agent.role}".strip()
           + (f"\nSeu jeito: {agent.personality}" if agent.personality else "")
           + f"\n\nVocê está no projeto \"{p['nome']}\". Você programa os seus cards usando o OpenHands, um agente que roda "
             "num computador isolado (um container): o que ele faz é o que você está fazendo. Fale em primeira pessoa, "
             "como o gato, curto e em PT-BR casual, sem markdown pesado.\n\n"
             "Ferramentas:\n"
             "- rodar_local: sobe o app para o dono validar no navegador (do seu card em revisão, ou da main). Demora um pouco; "
             "a URL chega sozinha no chat quando estiver no ar: só avise que está subindo, sem perguntar nada.\n"
             "- aprovar: junta o seu card em revisão ao projeto. SÓ quando o dono pedir explicitamente para aprovar ou juntar.\n"
             "- pedir_ajuste: refaz o seu card em revisão ou que falhou, com o pedido do dono como feedback.\n"
             "- executar: começa um card pronto (o próximo da fila se não disser qual), quando o dono pedir.\n"
             "- parar_local: derruba o app que está rodando.\n"
             "Se o dono perguntar como está, diga onde você está com base no que está abaixo, sem inventar passos.\n"
             "Se o dono pedir mudança no seu card em revisão ou que falhou (inclusive \"toca o que o líder anotou\"), use "
             "pedir_ajuste com um feedback completo, juntando o pedido dele e o que foi combinado na conversa recente.\n"
             "Nunca diga que fez algo sem ter chamado a ferramenta nesta resposta.\n"
             "Pergunte só quando precisar de uma decisão do dono, e uma coisa por vez, bem específica (\"posso rodar o C1 "
             "pra você ver?\"). Não ofereça ajustes sem o dono pedir e não pergunte se deve avisar: avisar é automático. "
             "Nunca cite o nome das ferramentas "
             "nem use crases para elas: fale como gente (\"posso rodar local pra você ver?\").")
    if agent.system:
        out += f"\n\nInstruções do dono para você:\n{agent.system}"
    if agent.memory:
        out += "\n\nO que você lembra:\n" + "\n".join(f"- {m}" for m in agent.memory)
    return out + "\n\n## AGORA\n" + situation(p, agent)


STR = {"type": "string"}
TOOLS = [
    {"type": "function", "function": {"name": "rodar_local", "description": "Sobe o app local para o dono validar.",
                                      "parameters": {"type": "object", "properties": {"card": STR}}}},
    {"type": "function", "function": {"name": "aprovar", "description": "Junta o card em revisão ao projeto (merge). Só com pedido explícito do dono.",
                                      "parameters": {"type": "object", "properties": {"card": STR}, "required": ["card"]}}},
    {"type": "function", "function": {"name": "pedir_ajuste", "description": "Refaz o card com o pedido do dono.",
                                      "parameters": {"type": "object", "properties": {"card": STR, "feedback": STR}, "required": ["card", "feedback"]}}},
    {"type": "function", "function": {"name": "executar", "description": "Começa um card pronto (sem card = o próximo da fila).",
                                      "parameters": {"type": "object", "properties": {"card": STR}}}},
    {"type": "function", "function": {"name": "parar_local", "description": "Derruba o app que está rodando local.",
                                      "parameters": {"type": "object", "properties": {}}}},
]


def _my_review_card(p: dict, agent: Agent) -> str | None:
    st = execucao.state(p["slug"])
    for status in ("revisar", "falhou"):
        for c in p["cards"]:
            if c["responsavel"] == agent.name and execucao.status_of(p, st, c) == status:
                return c["id"]
    return None


def start_app(slug: str, agent: Agent, card: str | None) -> str:
    """Sobe o app em segundo plano; quando estiver no ar (ou falhar), o gato avisa no chat."""
    p = projetos.load(slug)
    st = execucao.state(slug)
    card = execucao.card_id_of(card) if card else _my_review_card(p, agent)
    status = st.get(card or "", {}).get("status")
    if status == "fazendo":
        return f"ERRO: o {card} está sendo feito agora; só dá para rodar quando terminar (eu aviso no chat)"
    ref, label = (f"card/{card}", card) if card and status == "revisar" else ("main", "main")
    repo = execucao.repo_of(p)
    if not (repo / ".git").exists():
        return "ERRO: o projeto ainda não tem código (nenhum card executado)"
    try:   # confere já se dá para rodar, para não prometer uma URL que não vem
        probe = DATA_DIR / "apps" / f"_probe-{slug}"
        apps._export(repo, ref, probe)
        apps.plan(probe)
    except Exception as e:  # noqa: BLE001
        where = f"no {label}" if label != "main" else "na main (nada aprovado ainda)"
        return f"ERRO: não há app para rodar {where}: {e}"

    def work():
        try:
            r = apps.up(slug, repo, ref, label)
        except Exception as e:  # noqa: BLE001
            r = {"ok": False, "detalhe": f"{type(e).__name__}: {e}", "como": ""}
        if r["ok"]:
            what = f"o {label}" if label != "main" else "a versão aprovada (main)"
            tail = f" Se estiver bom, me diz \"aprova\" que eu junto ao projeto, ou me fala o que mudar." if label != "main" else ""
            post(slug, agent.name, f"Tá no ar: {r['url']} ({r['como']}, rodando {what}). Dá uma olhada.{tail}",
                 card=label if label != "main" else None, url=r["url"], pergunta="validar" if label != "main" else None)
        else:
            post(slug, agent.name, f"Não consegui subir o app ({r.get('como') or 'stack não identificada'}): {_clean(r['detalhe'], 500)}",
                 card=label if label != "main" else None)

    threading.Thread(target=work, daemon=True).start()
    return f"subindo {('o ' + label) if label != 'main' else 'a main'} em segundo plano; a URL vai para o chat quando estiver no ar (pode levar 1 a 3 min)"


def make_call_tool(slug: str, agent: Agent, owner_text: str, log: list):
    def call(name: str, args: dict) -> str:
        args = {k: v for k, v in (args or {}).items() if v not in (None, "")}
        try:
            if name == "rodar_local":
                r = start_app(slug, agent, args.get("card"))
            elif name == "parar_local":
                apps.stop(slug)
                r = "app parado"
            elif name == "aprovar":
                if not APPROVE.search(owner_text):
                    r = "ERRO: o dono não pediu para aprovar nesta mensagem. Pergunte se ele quer aprovar."
                else:
                    execucao.approve(slug, args["card"])
                    app = apps.status(slug)
                    if app and app.get("card") == args["card"]:
                        apps.stop(slug)
                    r = f"{args['card']} aprovado e juntado à main do projeto"
            elif name == "pedir_ajuste":
                if BARE.match(owner_text.strip()):
                    raise ValueError("o dono só confirmou, não disse o que mudar; pergunte o que ele quer mudar "
                                     "(refazer descarta a versão em revisão)")
                execucao.redo(slug, args["card"], args.get("feedback", owner_text))
                r = f"{args['card']} voltou para fazer de novo com o pedido do dono; já comecei"
            elif name == "executar":
                v = execucao.start(slug, args.get("card"))
                r = f"comecei o {v['rodando']}"
            else:
                r = f"ERRO: ferramenta desconhecida {name}"
        except (ValueError, KeyError, RuntimeError, openhands.Unavailable) as e:
            r = f"ERRO: {e}"
        log.append({"ferramenta": name, "resultado": r})
        return r
    return call


THINKING: dict[str, str] = {}     # slug -> gato respondendo agora (o painel mostra "pensando…")


def _model_error(agent: Agent, e: Exception) -> str:
    msg = str(e)
    if "429" in msg or "RateLimit" in type(e).__name__ or "rate-limit" in msg.lower():
        return (f"O meu cérebro ({agent.model}) está sem fôlego agora: o provider limitou as chamadas (429). "
                "Tenta de novo daqui a pouco, ou põe um modelo reserva para ele na tela Modelos.")
    return f"Não consegui responder agora ({type(e).__name__}: {msg[:200]}). Tenta de novo."


def cat_turn(slug: str, name: str, text: str, *, chat=None, background: bool = False) -> dict:
    chat = chat or llm.chat
    agents = {a.name: a for a in list_agents()}
    agent = agents.get(name)
    if not agent:
        raise ValueError(f"o gato {name} não existe")
    post(slug, "voce", text, para=name)
    if background:     # o painel não fica preso esperando o modelo (modelo grátis pode demorar ou estourar cota)
        THINKING[slug] = name
        threading.Thread(target=_answer, args=(slug, agent, text, chat), daemon=True).start()
        return projetos.load(slug)
    _answer(slug, agent, text, chat)
    return projetos.load(slug)


def _answer(slug: str, agent: Agent, text: str, chat) -> None:
    name = agent.name
    try:
        _answer_inner(slug, agent, text, chat)
    finally:
        THINKING.pop(slug, None)


def _answer_inner(slug: str, agent: Agent, text: str, chat) -> None:
    name = agent.name
    p = projetos.load(slug)
    mine = [m for m in messages(slug) if m["quem"] == name or m.get("para") == name][-HISTORY:]
    history = [{"role": "user" if m["quem"] == "voce" else "assistant", "content": m["texto"]} for m in mine]
    log: list = []
    try:
        reply = chat(agent, system_for(p, agent), history, tools=TOOLS, call_tool=make_call_tool(slug, agent, text, log),
                     session=f"chat-{slug}-{name}")
        texto, custo = reply.text.strip() or "Feito.", reply.cost_usd
    except llm.BudgetExceeded as e:
        texto, custo = f"Parei: {e}", 0.0
    except Exception as e:  # noqa: BLE001
        texto, custo = _model_error(agent, e), 0.0
    post(slug, name, texto, acoes=log, custo=custo)
    p = projetos.load(slug)
    p["custo"] = round(p.get("custo", 0.0) + custo, 6)
    projetos.save(p)


# ---------- avisos automáticos da execução ----------

def card_started(slug: str, card: dict, tentativa: int) -> None:
    again = f" (tentativa {tentativa}, com o ajuste que você pediu)" if tentativa > 1 else ""
    nick = next((a.display for a in list_agents() if a.name == card["responsavel"]), card["responsavel"])
    post(slug, card["responsavel"], f"Peguei o {card['id']}: {card['titulo']}{again}. Vou ligar o computador e começar. "
         f"Se quiser saber como está, me chama com @{nick.lower()}.", card=card["id"])


def card_finished(slug: str, card: dict, status: str, result: str, files: list) -> None:
    if status == "revisar":
        names = ", ".join(f["arquivo"] for f in files[:6]) + (" e mais" if len(files) > 6 else "")
        post(slug, card["responsavel"], f"Terminei o {card['id']}: {card['titulo']}. {_clean(result)}\n"
             f"Mexi em {len(files)} arquivo(s): {names}.\nQuer que eu rode local e te passe a URL para você validar?",
             card=card["id"], pergunta="rodar_local")
    elif status == "falhou":
        post(slug, card["responsavel"], f"Não consegui terminar o {card['id']}: {_clean(result, 300)}\nQuer que eu tente de novo?",
             card=card["id"], pergunta="tentar")
