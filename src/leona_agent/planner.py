"""O líder conversa com o dono e monta o projeto por etapas, usando só as ferramentas daqui.

Cada mensagem do dono = um turno: o líder recebe o estado atual do projeto + o time disponível + a conversa,
pode chamar ferramentas (que mudam o projeto na hora, o painel mostra) e responde em texto.
"""
import json

from . import execucao, llm, projetos
from .agents import Agent, list_agents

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
4. cards: quebre CADA segmento em cards pequenos com `salvar_card` (normalmente 2 a 6 por segmento; um card por segmento
   quase sempre está grande demais). Um card = um resultado verificável que UM gato entrega sozinho em pouco tempo,
   tamanho P/M/G (prefira P; G é sinal de que dá para quebrar). Crie na ordem em que o trabalho acontece. Descrição clara do que fazer, critérios de aceite
   checáveis ("POST /api/x devolve 201", "a tela mostra erro se o e-mail for inválido") e `depende_de` quando precisar
   do resultado de outro card. Responsável = o nome técnico do gato.
5. pronto: revise com o dono. Quando ele concordar, chame `marcar_pronto` (ela confere se falta algo e te diz o quê).
   Depois de pronto, o dono executa os cards um de cada vez no painel (cada gato programa o seu card com o OpenHands)
   e aprova cada entrega. Status de execução dos cards: fazendo, revisar (esperando o dono), feito, falhou.
   Card fazendo/revisar/feito não pode ser editado: se algo mudou, crie um card novo (e marque pronto de novo).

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
    cards = [{**c, "status": execucao.status_of(p, st, c)} for c in p["cards"]]
    state = {**{k: p[k] for k in ("nome", "etapa", "resumo", "segmentos", "lacunas")}, "cards": cards}
    out += f"\n\n## TIME DISPONÍVEL\n{roster(team)}"
    out += f"\n\n## PROJETO AGORA (estado salvo)\n{json.dumps(state, ensure_ascii=False)}"
    return out


def make_call_tool(p: dict, team_map: dict, log: list):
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
            else:
                r = f"ERRO: ferramenta desconhecida {name}"
        except (TypeError, ValueError) as e:
            r = f"ERRO: {e}"
        log.append({"ferramenta": name, "resultado": r})
        projetos.save(p)          # o painel enxerga a mudança na hora
        return r
    return call


def turn(slug: str, text: str, *, chat=llm.chat) -> dict:
    """Uma mensagem do dono: grava, chama o líder, grava a resposta e o que ele mudou. Devolve o projeto."""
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
        reply = chat(lider, system_for(lider, team, p), history, tools=TOOLS,
                     call_tool=make_call_tool(p, team_map, log), session=f"projeto-{slug}")
        texto, custo = reply.text.strip() or "Anotei no projeto. Dá uma olhada ao lado e me diz o que acha.", reply.cost_usd
    except llm.BudgetExceeded as e:
        texto, custo = f"Parei: {e}", 0.0
    except Exception as e:  # noqa: BLE001 - o erro vira fala no chat, o dono vê e tenta de novo
        texto, custo = f"Não consegui responder agora ({type(e).__name__}: {str(e)[:300]}). Tenta mandar de novo.", 0.0
    p["conversa"].append({"quem": "lider", "texto": texto, "em": projetos._now(), "acoes": log, "custo": custo})
    p["custo"] = round(p.get("custo", 0.0) + custo, 6)
    projetos.save(p)
    return p
