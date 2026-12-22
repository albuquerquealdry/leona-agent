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

from . import apps, capacidades, execucao, ferramentas, llm, openhands, ops, planner, projetos, skills, telemetria
from .agents import Agent, list_agents


def _is_ops(agent: Agent) -> bool:
    return any(capacidades.has(agent, c) for c in ("maquinas", "iac", "deploy"))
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
    if last.get("pergunta") or last["texto"].rstrip().endswith("?"):
        return last["quem"]
    prev = tl[-2] if len(tl) > 1 else {}
    if prev.get("quem") == "voce" and prev.get("para") == last["quem"]:   # o dono estava conversando com este gato
        return last["quem"]
    return None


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
    if _is_ops(agent):
        hs = ops.hosts(p)
        lines.append("\nMáquinas do projeto (só estas; o dono que ensinou):\n" + ("\n".join(
            f"- {h['nome']}: {h['usuario']}@{h['endereco']}:{h['porta']}" + (f" ({h['papel']})" if h.get("papel") else "")
            + (f"\n  notas do dono: {h['notas']}" if h.get("notas") else "") for h in hs) or
            "(nenhuma ainda: peça ao dono para cadastrar na seção Ambiente do projeto)"))
        from . import alvos as _alvos
        ats = _alvos.public(p)
        lines.append("Alvos de infraestrutura (onde você CRIA máquinas/containers por IaC, com criar_card_iac):\n" + ("\n".join(
            f"- {a['nome']} ({a['tipo']}): " + ", ".join(f"{k}={v}" for k, v in a.items() if k not in ("nome", "tipo", "segredos_ok", "notas") and v)
            + (f"\n  notas do dono: {a['notas']}" if a.get("notas") else "")
            + ("" if all(a["segredos_ok"].values()) else "\n  (falta o segredo do token: o dono precisa completar)") for a in ats)
            or "(nenhum: peça ao dono para cadastrar, ex: o Proxmox, na seção Ambiente)"))
        recent_ops = ops.history(p["slug"], 6)
        if recent_ops:
            lines.append("Últimos comandos nas máquinas: " + "; ".join(
                f"{e.get('quem')}@{e.get('host')}: {e.get('comando')}" + (" (recusado)" if e.get("recusado") else
                " (esperando OK)" if e.get("pendente") else f" -> {e.get('codigo')}") for e in recent_ops))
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
    team = "de operações (SRE/redes)" if _is_ops(agent) else "de desenvolvimento"
    out = (f"Você é {agent.display}, um gato do time {team} do dono. {agent.role}".strip()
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
             "Pedido direto do dono (cria, sobe, instala, roda, reinicia, executa) = faça NESTA resposta, chamando a ferramenta; "
             "não pergunte \"posso?\" para o que ele acabou de pedir. Pergunte só quando faltar uma decisão que é dele, uma coisa "
             "por vez, bem específica. Nunca escreva \"vou fazer\", \"já fiz\" ou \"abri\" sem chamar a ferramenta na mesma resposta. "
             "Não ofereça ajustes sem o dono pedir e não pergunte se deve avisar: avisar é automático. "
             "Nunca cite o nome das ferramentas "
             "nem use crases para elas: fale como gente (\"posso rodar local pra você ver?\").")
    if _is_ops(agent):
        out += ("\n\nVOCÊ É DO TIME DE OPERAÇÕES (SRE/redes): cuida das máquinas do projeto listadas no AGORA, por SSH.\n"
                "- rodar_comando(maquina, comando): roda um comando shell numa máquina. Use para diagnosticar (status, logs, "
                "disco, rede, processos) e para manutenção (reiniciar serviço, limpar log, recarregar config). Um comando por "
                "vez, curto, não interativo (nada de vim/top sem -b/less); prefira comandos com saída enxuta (| tail, | head).\n"
                "- testar_conexao(maquina): confere se consigo entrar numa máquina SSH.\n"
                "- consultar_alvo(alvo): o que existe no alvo AGORA (imagens e templates prontos, máquinas com IP, redes). Consulte "
                "antes de propor infraestrutura, para sugerir IP e id livres e reaproveitar template/imagem que já existe.\n"
                "- testar_alvo(alvo): confere o acesso a um alvo de IaC (ex: o Proxmox).\n"
                "- implantar(maquina): leva a versão aprovada (main) do projeto para a máquina e roda docker compose up. "
                "Precisa de docker-compose.yml na main e de uma máquina com Docker. O OK do dono é o leona que pede: quando ele pedir "
                "para implantar, chame direto (a ferramenta pausa e mostra a máquina para ele confirmar).\n"
                "Levar um projeto para o alvo: se não existe máquina, crie o card de IaC da máquina com Docker instalado; se o "
                "projeto não tem docker-compose.yml, diga ao dono que falta e que isso é um card do time de desenvolvimento. Só "
                "implante quando os dois existirem.\n"
                "Card de infraestrutura NÃO roda local (não é um app): nunca ofereça rodar local para ele; o que o dono "
                "revisa é o plano.\n"
                "Você NUNCA precisa de senha: o leona entra nas máquinas com a chave SSH dele e nos alvos com o token cadastrado. "
                "Máquina nova não se pede ao dono: você cria por IaC no alvo cadastrado, seguindo as notas dele. Antes de "
                "pedir qualquer coisa ao dono, confira o AGORA: talvez ele já tenha cadastrado.\n"
                "- criar_card_iac(titulo, descricao, criterios): mudança ESTRUTURAL (criar container/VM, instalar pacote, criar "
                "usuário, mexer em /etc, abrir porta, subir serviço novo) não se faz direto: vira um card de IaC seu. Se o dono "
                "pediu (ex: \"cria um container\"), crie o card com descrição completa (o que criar, tamanho, IP, template) e "
                "critérios checáveis, e já chame executar com o id. ANTES de criar, consulte o alvo (consultar_alvo) para escolher "
                "template/imagem, storage, id e IP livres que existem de verdade, e escreva isso na descrição. Você escreve o "
                "OpenTofu; o leona mostra o plano ao dono e só aplica quando ele aprovar: a segurança está nessa revisão, por "
                "isso criar o card não precisa de permissão. Só pergunte antes se faltar algo que o alvo não responde.\n"
                "Comando perigoso (reiniciar, desligar, apagar recursivo, mexer em firewall/SSH/disco) precisa do OK do dono, e "
                "quem pede é o leona: se o dono pediu, chame rodar_comando com o comando exato; a ferramenta pausa e mostra o "
                "comando e a máquina para ele confirmar. Diga o impacto na mesma resposta. Não pergunte antes de chamar.\n"
                "Responda com o que você VIU na saída dos comandos, nunca com suposição. Se não tiver máquina cadastrada, "
                "peça para o dono cadastrar na seção Ambiente do projeto.")
    taught = skills.prompt_for(agent)
    if taught:
        out += f"\n\nSKILLS que o dono te ensinou (siga à risca):\n{taught}"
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
OPS_TOOLS = [
    {"type": "function", "function": {"name": "rodar_comando", "description": "Roda um comando shell numa máquina do projeto, por SSH.",
                                      "parameters": {"type": "object", "properties": {"maquina": STR, "comando": STR}, "required": ["maquina", "comando"]}}},
    {"type": "function", "function": {"name": "testar_conexao", "description": "Confere se dá para entrar na máquina.",
                                      "parameters": {"type": "object", "properties": {"maquina": STR}, "required": ["maquina"]}}},
]
OPS_TOOLS.append({"type": "function", "function": {
    "name": "criar_card_iac",
    "description": "Cria um card de infraestrutura (IaC com OpenTofu) para você mesmo, ex: criar um container no Proxmox. Depois use executar com o id devolvido para começar.",
    "parameters": {"type": "object", "properties": {"titulo": STR, "descricao": STR, "criterios": {"type": "array", "items": STR}},
                   "required": ["titulo", "descricao", "criterios"]}}})


def create_iac_card(slug: str, agent: Agent, titulo: str, descricao: str, criterios: list) -> str:
    """O gato de ops transforma um pedido estrutural do dono num card de IaC dele (o apply continua esperando a aprovação)."""
    from . import alvos
    from .agents import team as team_of
    p = projetos.load(slug)
    if not alvos.alvos(p):
        raise ValueError("o projeto não tem alvo de infraestrutura: peça ao dono para cadastrar (ex: o Proxmox) na seção Ambiente")
    team = {a.name: a for a in team_of()}
    was_ready = p["etapa"] == "pronto"     # antes de criar segmento/card (os dois reabrem o plano)
    seg = next((x["id"] for x in p["segmentos"] if agent.name in x.get("time", []) and "infra" in x["nome"].lower()), None) \
        or next((x["id"] for x in p["segmentos"] if x["nome"].lower() == "infraestrutura"), None)
    if not seg:
        projetos.salvar_segmento(p, team, nome="Infraestrutura", objetivo="Ambientes e máquinas do projeto, por IaC", time=[agent.name])
        seg = p["segmentos"][-1]["id"]
    projetos.salvar_card(p, team, segmento=seg, titulo=titulo, descricao=descricao, criterios=[str(c) for c in criterios],
                         responsavel=agent.name, tamanho="P")
    cid = p["cards"][-1]["id"]
    if was_ready:
        projetos.marcar_pronto(p, team)
    projetos.save(p)
    return cid


OPS_TOOLS += [
    {"type": "function", "function": {"name": "consultar_alvo", "description": "Mostra o que existe num alvo agora (storages, imagens e templates, redes, máquinas com id/nome/IP). Use antes de propor ou criar infraestrutura.",
                                      "parameters": {"type": "object", "properties": {"alvo": STR}, "required": ["alvo"]}}},
    {"type": "function", "function": {"name": "testar_alvo", "description": "Confere o acesso a um alvo de IaC (ex: Proxmox).",
                                      "parameters": {"type": "object", "properties": {"alvo": STR}, "required": ["alvo"]}}},
    {"type": "function", "function": {"name": "implantar", "description": "Implanta a main do projeto numa máquina (docker compose up). Precisa do OK do dono.",
                                      "parameters": {"type": "object", "properties": {"maquina": STR}, "required": ["maquina"]}}},
]


OK = re.compile(r"\b(pode|roda|rode|manda|vai|sim|s|ok|autorizo|aprovo|confirmo|bora|segue)\b", re.I)


def tools_for(agent: Agent) -> list:
    """Só as ferramentas das capacidades do gato (marcadas na tela; sem marcação, o padrão da especialidade)."""
    allowed = capacidades.tools_allowed(agent)
    return [t for t in TOOLS + OPS_TOOLS if t["function"]["name"] in allowed]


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
        dono_ok = args.pop("_dono_ok", None)
        dono_ok = bool(OK.search(owner_text)) if dono_ok is None else bool(dono_ok)
        if name not in capacidades.tools_allowed(agent):
            r = f"ERRO: {agent.display} não tem a capacidade para '{name}' (o dono liga na tela do gato)"
            log.append({"ferramenta": name, "resultado": r})
            return r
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
                    execucao.approve(slug, args["card"], background=True)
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
            elif name == "rodar_comando":
                r = ferramentas.call("rodar_comando", projeto=slug, gato=agent.name, maquina=args["maquina"],
                                     comando=args["comando"], dono_ok=dono_ok)
            elif name == "criar_card_iac":
                cid = create_iac_card(slug, agent, args["titulo"], args.get("descricao", ""), args.get("criterios") or [])
                r = f"card {cid} criado para você (infraestrutura). Se o dono pediu para fazer, chame executar com card={cid}."
            elif name == "consultar_alvo":
                import json as _json
                inv = ferramentas.call("inventario_alvo", projeto=slug, alvo=args["alvo"])
                inv.pop("regras", None)
                r = _json.dumps(inv, ensure_ascii=False)[:6000]
            elif name == "testar_alvo":
                t = ferramentas.call("testar_alvo", projeto=slug, alvo=args["alvo"])
                r = f"conectei: {t.get('versao')}; templates: {', '.join(t.get('templates') or []) or 'nenhum'}; IDs em uso: {t.get('ids_em_uso')}" \
                    + (f"; AVISO: {t['aviso']}" if t.get("aviso") else "")
            elif name == "implantar":
                r = ferramentas.call("implantar", projeto=slug, gato=agent.name, maquina=args["maquina"], dono_ok=dono_ok)
            elif name == "testar_conexao":
                t = ferramentas.call("testar_conexao", projeto=slug, maquina=args["maquina"])
                r = (f"conectei: {t['saida'].strip()[:400]}" if t["ok"] else f"ERRO: não consegui entrar ({t['codigo']}): {t['saida'][-600:]}")
            elif name == "executar":
                v = execucao.start(slug, args.get("card"))
                r = f"comecei o {v['rodando']}"
            else:
                r = f"ERRO: ferramenta desconhecida {name}"
        except (ValueError, KeyError, RuntimeError, openhands.Unavailable) as e:
            r = f"ERRO: {e}"
        log.append({"ferramenta": name, "resultado": r[:1500]})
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
    with telemetria.trabalho(f"chat {agent.display}", session=slug, user=agent.name, tags=["chat", f"gato:{agent.name}"],
                             metadata={"projeto": slug, "capacidades": ",".join(capacidades.of(agent)), "modelo": agent.model},
                             input=text) as obs:
        _answer_turn(slug, agent, text, chat, obs)


def _answer_turn(slug: str, agent: Agent, text: str, chat, obs) -> None:
    name = agent.name
    p = projetos.load(slug)
    mine = [m for m in messages(slug) if m["quem"] == name or m.get("para") == name][-HISTORY:]
    history = [{"role": "user" if m["quem"] == "voce" else "assistant", "content": m["texto"]} for m in mine]
    log: list = []
    session = f"chat-{slug}-{name}"
    waiting = _waiting_ok(slug, name)
    try:
        call_tool = make_call_tool(slug, agent, text, log)
        if waiting:   # o dono está respondendo a um pedido de OK: o turno pausado continua do mesmo ponto
            from . import agente
            ok = bool(OK.search(text)) and not NEG.search(text)
            reply = agente.resume(agent, waiting, ok, tools=tools_for(agent), call_tool=call_tool, session=session)
        else:
            reply = chat(agent, system_for(p, agent), history, tools=tools_for(agent), call_tool=call_tool, session=session)
        if getattr(reply, "pendente", None):
            q = _ok_question(reply.pendente)
            post(slug, name, q, acoes=log, custo=reply.cost_usd, pergunta="ok_dono", thread=reply.pendente["thread"])
            telemetria.fim(obs, output=q, metadata={"pausou_para_ok": True, "custo_usd": reply.cost_usd})
            return
        texto, custo = reply.text.strip() or "Feito.", reply.cost_usd
    except llm.BudgetExceeded as e:
        texto, custo = f"Parei: {e}", 0.0
    except Exception as e:  # noqa: BLE001
        texto, custo = _model_error(agent, e), 0.0
    post(slug, name, texto, acoes=log, custo=custo)
    erros = sum(1 for a in log if str(a.get("resultado", "")).startswith("ERRO"))
    telemetria.fim(obs, output=texto, metadata={"custo_usd": custo, "ferramentas": [a["ferramenta"] for a in log], "ferramentas_com_erro": erros,
                                                "retomou_pedido_de_ok": bool(waiting)})
    p = projetos.load(slug)
    p["custo"] = round(p.get("custo", 0.0) + custo, 6)
    projetos.save(p)


NEG = re.compile(r"\b(n[aã]o|nunca|cancela|cancelar|para|pare|espera)\b", re.I)


def _waiting_ok(slug: str, cat: str) -> str | None:
    """Thread do turno pausado deste gato, se a última fala dele foi um pedido de OK ainda sem resposta."""
    msgs = messages(slug)
    for m in reversed(msgs[:-1]):          # a última é a mensagem do dono que acabou de chegar
        if m["quem"] == cat:
            return m.get("thread") if m.get("pergunta") == "ok_dono" else None
        if m["quem"] == "voce" and m.get("para") == cat:
            return None
    return None


def _ok_question(pend: dict) -> str:
    a = pend.get("args") or {}
    what = {"rodar_comando": f"rodar `{a.get('comando')}` em {a.get('maquina')}",
            "implantar": f"implantar a versão aprovada em {a.get('maquina')}"}.get(pend.get("ferramenta"), pend.get("ferramenta", "isso"))
    why = str(pend.get("motivo", "")).split("(", 1)[-1].split(")", 1)[0] if "(" in str(pend.get("motivo", "")) else ""
    return f"Preciso do seu OK para {what}" + (f" ({why})" if why else "") + ". Posso? (responda sim ou não)"


# ---------- avisos automáticos da execução ----------

def card_started(slug: str, card: dict, tentativa: int) -> None:
    again = f" (tentativa {tentativa}, com o ajuste que você pediu)" if tentativa > 1 else ""
    nick = next((a.display for a in list_agents() if a.name == card["responsavel"]), card["responsavel"])
    post(slug, card["responsavel"], f"Peguei o {card['id']}: {card['titulo']}{again}. Vou ligar o computador e começar. "
         f"Se quiser saber como está, me chama com @{nick.lower()}.", card=card["id"])


def card_finished(slug: str, card: dict, status: str, result: str, files: list) -> None:
    pl = execucao.state(slug).get(card["id"], {}).get("iac") if status == "revisar" else None
    if pl:   # card de infraestrutura: o que importa é o plano, não rodar local
        body = _clean(result.split("\n\nPlano da infraestrutura")[0].split("\n\nO plano da infraestrutura")[0], 300)
        if pl.get("ok") and pl.get("sem_mudanca"):
            post(slug, card["responsavel"], f"Terminei o {card['id']}: {card['titulo']}. {body}\nO plano diz que nada muda na "
                 "infraestrutura. Se estiver ok, me diz \"aprova\".", card=card["id"], pergunta="validar")
        elif pl.get("ok"):
            m = pl.get("mudancas") or {}
            what = "; ".join(f"{k}: {', '.join(v)}" for k, v in m.items() if v) or "mudanças"
            warn = " ATENÇÃO: este plano DESTRÓI recurso." if pl.get("destroi") else ""
            post(slug, card["responsavel"], f"Terminei o {card['id']}: {card['titulo']}. {body}\nPlano da infraestrutura: {what}.{warn}\n"
                 "Nada foi aplicado ainda. Confere o plano no card e, se estiver certo, me diz \"aprova\" que eu aplico.",
                 card=card["id"], pergunta="validar")
        elif __import__("leona_agent.runtime", fromlist=["x"]).alvo_inacessivel(pl.get("texto", "")):
            post(slug, card["responsavel"], f"Escrevi o {card['id']}, mas não consegui falar com a infraestrutura para rodar o plano "
                 f"(rede: {_clean(pl.get('texto', ''), 160)}). O código não foi testado. Quando a conexão voltar, me pede para "
                 "rodar de novo.", card=card["id"], pergunta="tentar")
        else:
            err = _clean(pl.get("texto", ""), 500)
            post(slug, card["responsavel"], f"Escrevi o {card['id']}, mas o plano da infraestrutura falhou mesmo depois de eu tentar "
                 f"corrigir: {err}\nQuer que eu refaça com isso em mente? (pode me dizer o que mudar)", card=card["id"], pergunta="tentar")
        return
    if status == "revisar":
        names = ", ".join(f["arquivo"] for f in files[:6]) + (" e mais" if len(files) > 6 else "")
        post(slug, card["responsavel"], f"Terminei o {card['id']}: {card['titulo']}. {_clean(result)}\n"
             f"Mexi em {len(files)} arquivo(s): {names}.\nQuer que eu rode local e te passe a URL para você validar?",
             card=card["id"], pergunta="rodar_local")
    elif status == "falhou":
        post(slug, card["responsavel"], f"Não consegui terminar o {card['id']}: {_clean(result, 300)}\nQuer que eu tente de novo?",
             card=card["id"], pergunta="tentar")


def apply_failed(slug: str, card: dict, output: str) -> None:
    """O apply da infraestrutura falhou: o gato conta o motivo no chat (antes isso só aparecia como erro na tela)."""
    lines = [ln for ln in output.splitlines() if ln.strip().startswith(("Error", "│ Error")) or "error" in ln.lower()]
    why = _clean(" / ".join(lines[:4]) or output[-400:], 500)
    post(slug, card["responsavel"], f"O apply do {card['id']} falhou e nada foi juntado ao projeto: {why}\n"
         "Pode ter ficado recurso pela metade no alvo (o próximo plano mostra o que ele vai recriar). "
         "Quer que eu refaça com isso em mente?", card=card["id"], pergunta="tentar")


def _card(slug: str, card_id: str) -> dict:
    return next(c for c in projetos.load(slug)["cards"] if c["id"] == card_id)


def apply_started(slug: str, card: dict) -> None:
    post(slug, card["responsavel"], f"Aprovado! Estou aplicando o plano do {card['id']} na infraestrutura. Te aviso quando terminar.",
         card=card["id"])


def apply_done(slug: str, card_id: str) -> None:
    from . import ops
    card = _card(slug, card_id)
    hosts = [h["nome"] for h in ops.hosts(projetos.load(slug)) if h.get("papel") == f"criada pelo {card_id}"]
    extra = f" Máquinas novas no inventário: {', '.join(hosts)}." if hosts else ""
    post(slug, card["responsavel"], f"Pronto: apliquei o {card_id} e juntei o código ao projeto.{extra}", card=card_id)


def apply_problem(slug: str, card_id: str, erro: str) -> None:
    card = _card(slug, card_id)
    if "apply falhou" in erro:      # apply_failed já contou no chat com o motivo
        return
    post(slug, card["responsavel"], f"Não apliquei o {card_id}: {_clean(erro, 400)}", card=card_id)
