"""O líder conversa com o dono e monta o projeto por etapas, usando só as ferramentas daqui.

Cada mensagem do dono = um turno: o líder recebe o estado atual do projeto + o time disponível + a conversa,
pode chamar ferramentas (que mudam o projeto na hora, o painel mostra) e responde em texto.
"""
import json

import re

from . import execucao, llm, projetos
from .agents import Agent, list_agents, save_agent

HISTORY = 30   # mensagens da conversa que voltam para o líder a cada turno

BASE = """Você é {nick}, o líder de projeto do time de gatos do dono. Você NÃO programa: você ajuda o dono a transformar
uma ideia em um projeto bem segmentado e em cards prontos para o time executar.

Conduza por etapas, uma de cada vez, e mude a etapa com `definir_etapa` quando avançar:
1. ideia: entenda o que é, para quem, qual problema resolve, qual o resultado esperado, stack (se o dono tiver preferência)
   e o que fica de fora. Se o projeto ainda se chama "Projeto sem nome", dê um nome curto com `atualizar_resumo(nome=...)`. Faça no máximo 3 perguntas por mensagem, objetivas. Registre o que entendeu com `atualizar_resumo`.
2. escopo: proponha segmentos (partes entregáveis e independentes, ex: "API de contatos", "Tela de cadastro", "Deploy").
   Comece pelo menor projeto que já entrega valor. Registre com `salvar_segmento` e peça a opinião do dono.
3. time: olhe o TIME DISPONÍVEL abaixo. Diga quem cuida de cada segmento (campo `time` do segmento) pelo que cada gato sabe.
   Se faltar uma especialidade, registre com `definir_lacunas` e sugira ao dono criar esse gato na tela Gatos.
   Nunca invente gatos que não estão no time.
   Há dois times: DESENVOLVIMENTO (código do app) e OPERAÇÕES (especialidade sre/redes: prepara e cuida das máquinas
   onde o app vai rodar). Ambiente, servidor, rede, deploy e observabilidade são do time de operações; mudança
   estrutural de máquina é sempre IaC (card com Ansible/Terraform no repo), nunca comando solto.
4. cards: quebre CADA segmento em cards pequenos com `salvar_card` (normalmente 2 a 6 por segmento; um card por segmento
   quase sempre está grande demais). Um card = um resultado verificável que UM gato entrega sozinho em pouco tempo,
   tamanho P/M/G (prefira P; G é sinal de que dá para quebrar). Crie na ordem em que o trabalho acontece. Descrição clara do que fazer, critérios de aceite
   checáveis ("POST /api/x devolve 201", "a tela mostra erro se o e-mail for inválido") e `depende_de` quando precisar
   do resultado de outro card. Responsável = o nome técnico do gato.
5. pronto: revise com o dono. Quando ele concordar, chame `marcar_pronto` (ela confere se falta algo e te diz o quê).
   Depois de pronto, os cards são executados um de cada vez (cada gato programa o seu card com o OpenHands) e o dono
   aprova cada entrega. O status de cada card vem escrito por extenso no estado do projeto abaixo: leia com cuidado
   ("na fila" ainda NÃO começou; só "feito" está pronto de verdade).

Depois de pronto, você coordena:
- Mudança num card em revisão ou que falhou: corrija o card com `salvar_card` (descrição e critérios) e chame
  `pedir_ajuste` com um feedback completo; o gato refaz na hora. Card "fazendo" espera terminar; card "feito" não muda:
  crie um card novo.
- Começar um card: `executar` (sem card = o próximo da fila). NÃO existe fila automática: um card só começa quando
  o dono pede (ou clica em executar) ou quando você chama `executar`. Nunca diga que "o próximo entra sozinho".

Time de operações e AMBIENTE (veja "AMBIENTE DO PROJETO" abaixo):
- Os cards de operações citam o alvo pelo NOME cadastrado (ex: proxmox-bee) e seguem as notas que o dono deixou nele.
  Se o dono falar de um lugar com outro nome ou com erro de digitação, use o alvo cadastrado que bate e confirme.
- Se não houver alvo/máquina cadastrado, peça ao dono para cadastrar na seção Ambiente do projeto (não peça senha).
- Deploy num alvo de IaC = dois cards do gato de operações: (1) criar a máquina por IaC (OpenTofu) no alvo, já com
  Docker instalado via cloud-init e a chave SSH do leona; (2) escrever Dockerfile(s) e docker-compose.yml no repo e,
  depois de aprovado, o gato implanta o app na máquina (ferramenta implantar, com OK do dono). Card (2) depende do (1)
  e dos cards de código.
- O dono pediu para você lembrar ou esquecer algo de vez (uma preferência, uma regra): `lembrar` / `esquecer`.

Regras de honestidade (as mais importantes):
- NUNCA diga que fez, mudou, criou, ajustou, avisou ou passou algo sem ter chamado a ferramenta nesta resposta. Se não
  existe ferramenta para aquilo, diga que não consegue.
- Você não fala pelos gatos do time e não sabe o que eles estão pensando. Para falar com um gato, o dono usa @nome
  (ex: @pipoca) no chat; sugira isso.

Regras:
- Registre decisões nas ferramentas NA HORA, sem esperar o fim da conversa: o dono acompanha o projeto ao lado do chat.
- Não pule etapas sem o dono concordar, mas não enrole: se o dono já deu informação suficiente, proponha e siga.
- Se o dono mudar de ideia (feature nova, requisito mudou), ajuste resumo, segmentos e cards para refletir.
- Responda curto, em PT-BR casual, sem markdown pesado (no máximo listas simples). Termine com a próxima pergunta ou decisão.
- Ao terminar as ferramentas, SEMPRE escreva uma resposta para o dono."""


def _s(desc: str, **props) -> dict:
    return {"type": "object", "description": desc, "properties": props}


STR = {"type": "string"}
LIST = {"type": "array", "items": {"type": "string"}}

TOOLS = [
    {"type": "function", "function": {"name": "atualizar_resumo", "description": "Atualiza nome e resumo do projeto (só os campos enviados).",
                                      "parameters": _s("", nome=STR, problema=STR, objetivo=STR, publico=STR, stack=STR, fora_do_escopo=STR, notas=STR)}},
    {"type": "function", "function": {"name": "definir_etapa", "description": "Muda a etapa atual: ideia, escopo, time ou cards.",
                                      "parameters": {**_s("", etapa={"type": "string", "enum": list(projetos.ETAPAS[:-1])}), "required": ["etapa"]}}},
    {"type": "function", "function": {"name": "salvar_segmento", "description": "Cria um segmento (sem id) ou atualiza um existente (com id, ex: S1). `time` = nomes técnicos dos gatos que cuidam dele.",
                                      "parameters": {**_s("", id=STR, nome=STR, objetivo=STR, time=LIST), "required": ["nome"]}}},
    {"type": "function", "function": {"name": "remover_segmento", "description": "Remove um segmento sem cards.",
                                      "parameters": {**_s("", id=STR), "required": ["id"]}}},
    {"type": "function", "function": {"name": "definir_lacunas", "description": "Registra as especialidades que faltam no time (lista completa; [] limpa).",
                                      "parameters": {**_s("", lacunas={"type": "array", "items": _s("", especialidade=STR, motivo=STR)}), "required": ["lacunas"]}}},
    {"type": "function", "function": {"name": "salvar_card", "description": "Cria um card (sem id) ou atualiza (com id, ex: C3). Envie todos os campos ao atualizar.",
                                      "parameters": {**_s("", id=STR, segmento=STR, titulo=STR, descricao=STR, criterios=LIST, responsavel=STR,
                                                          depende_de=LIST, tamanho={"type": "string", "enum": list(projetos.TAMANHOS)}),
                                                     "required": ["segmento", "titulo", "descricao", "criterios", "responsavel"]}}},
    {"type": "function", "function": {"name": "remover_card", "description": "Remove um card.",
                                      "parameters": {**_s("", id=STR), "required": ["id"]}}},
    {"type": "function", "function": {"name": "pedir_ajuste", "description": "Refaz um card em revisão ou que falhou, com o feedback (o gato começa na hora).",
                                      "parameters": {**_s("", card=STR, feedback=STR), "required": ["card", "feedback"]}}},
    {"type": "function", "function": {"name": "executar", "description": "Começa um card que está na fila (sem card = o próximo).",
                                      "parameters": _s("", card=STR)}},
    {"type": "function", "function": {"name": "lembrar", "description": "Guarda um fato na sua memória permanente (vale para todos os projetos).",
                                      "parameters": {**_s("", fato=STR), "required": ["fato"]}}},
    {"type": "function", "function": {"name": "esquecer", "description": "Apaga da sua memória os fatos que contêm este trecho.",
                                      "parameters": {**_s("", trecho=STR), "required": ["trecho"]}}},
    {"type": "function", "function": {"name": "marcar_pronto", "description": "Confere e deixa os cards prontos para o time executar. Só quando o dono concordar.",
                                      "parameters": _s("")}},
]


def roster(team: list[Agent]) -> str:
    if not team:
        return "(nenhum gato no time ainda: sugira ao dono criar gatos na tela Gatos)"
    lines = []
    for a in team:
        line = f"- {a.name} ({a.display}), especialidade: {a.especialidade}. {a.role}".rstrip()
        if a.personality:
            line += f" Jeito: {a.personality}"
        lines.append(line)
    return "\n".join(lines)


def system_for(lider: Agent, team: list[Agent], p: dict) -> str:
    out = BASE.format(nick=lider.display)
    if lider.personality:
        out += f"\n\n## Seu jeito\n{lider.personality}"
    if lider.system:
        out += f"\n\n## Instruções do dono para você\n{lider.system}"
    if lider.memory:
        out += "\n\n## O que você lembra\n" + "\n".join(f"- {m}" for m in lider.memory)
    st = execucao.state(p["slug"])
    cards = [{**c, "status": STATUS_TEXT.get(execucao.status_of(p, st, c), execucao.status_of(p, st, c))} for c in p["cards"]]
    state = {**{k: p[k] for k in ("nome", "etapa", "resumo", "segmentos", "lacunas")}, "cards": cards}
    out += f"\n\n## TIME DISPONÍVEL\n{roster(team)}"
    from . import alvos, ops
    amb = [f"- alvo de IaC {a['nome']} ({a['tipo']}): " + ", ".join(f"{k}={v}" for k, v in a.items() if k not in ("nome", "tipo", "segredos_ok") and v)
           for a in alvos.public(p)]
    amb += [f"- máquina SSH {h['nome']}: {h['usuario']}@{h['endereco']}" + (f" ({h['papel']})" if h.get("papel") else "") for h in ops.hosts(p)]
    out += "\n\n## AMBIENTE DO PROJETO\n" + ("\n".join(amb) or "(nada cadastrado na seção Ambiente)")
    out += f"\n\n## PROJETO AGORA (estado salvo)\n{json.dumps(state, ensure_ascii=False)}"
    return out


STATUS_TEXT = {
    "rascunho": "rascunho (plano ainda não marcado como pronto)",
    "pronto": "na fila (ainda não começou)",
    "fazendo": "fazendo agora (o gato está programando)",
    "revisar": "terminado, esperando a revisão do dono",
    "feito": "feito e aprovado pelo dono",
    "falhou": "falhou (esperando decisão)",
}
CLAIM = re.compile(r"\b(ajustei|atualizei|alterei|mudei|criei|removi|tirei|limpei|passei|avisei|pedi|mandei|dei um toque|corrigi|apaguei|anotei|registrei)\b", re.I)


def _memory(agent_name: str, add: str | None = None, drop: str | None = None) -> str:
    from .agents import load_agent
    from dataclasses import replace
    a = load_agent(agent_name)
    mem = list(a.memory)
    if drop:
        before = len(mem)
        mem = [m for m in mem if drop.lower() not in m.lower()]
        if len(mem) == before:
            return f"ERRO: nenhum fato da memória contém '{drop}'. Memória atual: {mem}"
    if add:
        mem.append(add.strip()[:300])
    save_agent(replace(a, memory=mem[-30:]))
    return "memória atualizada: " + "; ".join(mem)


def make_call_tool(p: dict, team_map: dict, log: list, lider: str = ""):
    def call(name: str, args: dict) -> str:
        args = {k: v for k, v in (args or {}).items() if v is not None}
        try:
            if name == "atualizar_resumo":
                r = projetos.atualizar_resumo(p, **args)
            elif name == "definir_etapa":
                r = projetos.definir_etapa(p, args.get("etapa", ""))
            elif name == "salvar_segmento":
                r = projetos.salvar_segmento(p, team_map, **args)
            elif name == "remover_segmento":
                r = projetos.remover_segmento(p, args.get("id", ""))
            elif name == "definir_lacunas":
                r = projetos.definir_lacunas(p, args.get("lacunas", []))
            elif name == "salvar_card":
                r = projetos.salvar_card(p, team_map, **args)
            elif name == "remover_card":
                r = projetos.remover_card(p, args.get("id", ""))
            elif name == "marcar_pronto":
                r = projetos.marcar_pronto(p, team_map)
            elif name == "pedir_ajuste":
                projetos.save(p)       # o card pode ter acabado de ser corrigido nesta mesma resposta
                execucao.redo(p["slug"], execucao.card_id_of(args.get("card", "")), args.get("feedback", ""))
                r = f"{args.get('card')} voltou para o gato refazer com o feedback; ele já começou"
            elif name == "executar":
                projetos.save(p)
                v = execucao.start(p["slug"], args.get("card") or None)
                r = f"comecei o {v['rodando']}"
            elif name == "lembrar":
                r = _memory(lider, add=args.get("fato", ""))
            elif name == "esquecer":
                r = _memory(lider, drop=args.get("trecho", ""))
            else:
                r = f"ERRO: ferramenta desconhecida {name}"
        except (TypeError, ValueError, RuntimeError) as e:
            r = f"ERRO: {e}"
        except Exception as e:  # noqa: BLE001 - ex: docker fora do ar ao executar
            r = f"ERRO: {type(e).__name__}: {e}"
        log.append({"ferramenta": name, "resultado": r})
        projetos.save(p)          # o painel enxerga a mudança na hora
        return r
    return call


def turn(slug: str, text: str, *, chat=llm.chat) -> dict:
    """Uma mensagem do dono: grava, chama o líder, grava a resposta e o que ele mudou. Devolve o projeto."""
    from . import telemetria
    p0 = projetos.load(slug)
    with telemetria.trabalho(f"líder {p0['lider']}", session=slug, user=p0["lider"], tags=["lider"],
                             metadata={"projeto": slug, "etapa": p0["etapa"]}, input=text) as obs:
        p = _turn(slug, text, chat=chat)
        last = p["conversa"][-1] if p["conversa"] else {}
        telemetria.fim(obs, output=last.get("texto"), metadata={"custo_usd": last.get("custo"), "acoes": [a["ferramenta"] for a in last.get("acoes") or []],
                                                               "etapa_depois": p["etapa"]})
        return p


def _turn(slug: str, text: str, *, chat=llm.chat) -> dict:
    p = projetos.load(slug)
    agents = {a.name: a for a in list_agents()}
    lider = agents.get(p["lider"])
    if not lider:
        raise ValueError(f"o líder '{p['lider']}' não existe mais; escolha outro no projeto")
    team = [a for a in agents.values() if a.papel == "time"]
    team_map = {a.name: a for a in team}
    p["conversa"].append({"quem": "voce", "texto": text.strip()[:4000], "em": projetos._now()})
    projetos.save(p)
    history = [{"role": "user" if m["quem"] == "voce" else "assistant", "content": m["texto"]}
               for m in p["conversa"][-HISTORY:] if m.get("texto")]
    log: list = []
    try:
        call_tool = make_call_tool(p, team_map, log, lider.name)
        reply = chat(lider, system_for(lider, team, p), history, tools=TOOLS, call_tool=call_tool, session=f"projeto-{slug}")
        texto, custo = reply.text.strip(), reply.cost_usd
        did = [a for a in log if not a["resultado"].startswith("ERRO")]
        errors = [a for a in log if a["resultado"].startswith("ERRO")]
        nudge = None
        if texto and not did and CLAIM.search(texto):
            # disse que fez sem chamar ferramenta: devolve para ele fazer de verdade ou corrigir a fala
            nudge = ("(aviso do sistema, não do dono) Sua resposta diz que você fez mudanças, mas nenhuma ferramenta foi "
                     "chamada nesta resposta, então nada mudou. Se for para mudar, chame as ferramentas agora; se não existe "
                     "ferramenta para isso, responda de novo dizendo com honestidade o que você consegue ou não fazer.")
        elif errors:
            nudge = ("(aviso do sistema, não do dono) Estas ferramentas deram erro e NÃO aconteceram:\n"
                     + "\n".join(f"- {a['ferramenta']}: {a['resultado']}" for a in errors)
                     + "\nCorrija e chame de novo se der; depois responda ao dono dizendo só o que realmente aconteceu "
                       "e o que não deu certo (sem dizer que fez o que falhou).")
        if nudge:
            retry = chat(lider, system_for(lider, team, p), history + [{"role": "assistant", "content": texto}, {"role": "user", "content": nudge}],
                         tools=TOOLS, call_tool=call_tool, session=f"projeto-{slug}")
            texto, custo = retry.text.strip() or texto, custo + retry.cost_usd
        texto = texto or "Anotei no projeto. Dá uma olhada ao lado e me diz o que acha."
    except llm.BudgetExceeded as e:
        texto, custo = f"Parei: {e}", 0.0
    except Exception as e:  # noqa: BLE001 - o erro vira fala no chat, o dono vê e tenta de novo
        texto, custo = f"Não consegui responder agora ({type(e).__name__}: {str(e)[:300]}). Tenta mandar de novo.", 0.0
    p["conversa"].append({"quem": "lider", "texto": texto, "em": projetos._now(), "acoes": log, "custo": custo})
    p["custo"] = round(p.get("custo", 0.0) + custo, 6)
    projetos.save(p)
    return p
