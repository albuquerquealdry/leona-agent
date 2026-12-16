"""Grafo de desenvolvimento montado a partir de um fluxo (flows/*.yaml).

Tipos: plan, code, tests (pytest de verdade, sem modelo), review e o genérico `agent`.
Travas: iterações do `code`, custo da rodada e total de passos, para nenhum laço rodar para sempre.
"""
import hashlib
import json
import operator
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from dataclasses import replace

from . import board, guidelines, toolkit
from .agents import effective_grants, load_agent
from .toolruntime import Runtime
from .flow import Flow, load_flow
from . import harness as harness_mod
from . import team as team_mod
from .keys import spend_of
from .llm import Reply, ask, ask_tools, system_prompt
from .workspace import TOOLS, Workspace


def _merge(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class DevState(TypedDict):
    run_id: str
    task: str
    plan: str
    tests_ok: bool
    test_output: str
    review: str
    approved: bool
    iteration: int
    steps: int
    max_iterations: int
    max_cost_usd: float
    cost_usd: float
    cost_by_agent: dict[str, float]
    notes: Annotated[dict, _merge]
    paused_at: str          # passo em que o fluxo parou esperando aprovação ('' = não pausou)
    gates_passed: list      # passos cuja aprovação já foi dada (cada pausa vale uma vez)
    sandbox_ok: bool
    sandbox_log: str
    sandbox_url: str
    guard_ok: bool
    guard_report: str
    transcript: Annotated[list[dict], operator.add]


def _record(state: DevState, name: str, reply, step: int) -> dict:
    by_agent = dict(state["cost_by_agent"])
    by_agent[name] = by_agent.get(name, 0.0) + reply.cost_usd
    return {
        "cost_usd": state["cost_usd"] + reply.cost_usd,
        "cost_by_agent": by_agent,
        "transcript": [{"step": step, "agent": name, "text": reply.text, "cost_usd": reply.cost_usd,
                        "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}],
    }


def _verdict(text: str) -> bool:
    first = text.strip().splitlines()[0].upper() if text.strip() else ""
    return "VEREDITO: APROVADO" in first


def _tools_for(agent, default_all: bool):
    """Ferramentas que o modelo enxerga = permissões do agente (negadas não aparecem). Sem nenhuma permissão e com default_all,
    o agente recebe as ferramentas locais (comportamento antigo do passo `code`). Devolve (schemas, nomes, agente efetivo)."""
    if not effective_grants(agent) and default_all:
        agent = replace(agent, tools=list(toolkit.WORKSPACE_TOOLS))
    grants = [g for g in effective_grants(agent) if g["policy"] != "deny" and g["tool"] in toolkit.CATALOG]
    return [toolkit.openai_schema(toolkit.CATALOG[g["tool"]]) for g in grants], {g["tool"] for g in grants}, agent


OWNER_NOTES = "notas-do-dono.jsonl"
LIVE = "ao-vivo.jsonl"   # falas gravadas na hora (o transcript só é gravado quando o passo inteiro termina)


def live(ws, entry: dict) -> None:
    """Grava uma fala ao vivo para o escritório mostrar enquanto o passo ainda roda. Falha aqui nunca derruba o job."""
    try:
        with (Path(ws.root).parent / LIVE).open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except (OSError, TypeError, ValueError):
        pass


def owner_notes(ws) -> str:
    """O que o dono falou na sala enquanto a reunião rolava (runs/<id>/notas-do-dono.jsonl). Entra em toda mensagem seguinte."""
    try:
        path = Path(ws.root).parent / OWNER_NOTES
        lines = [json.loads(l)["text"] for l in path.read_text().splitlines() if l.strip()]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if not lines:
        return ""
    return "\n\nO DONO falou na sala (leve em conta agora):\n" + "\n".join(f"- {t}" for t in lines[-10:])


def review_msg(state) -> str:
    """Devolutiva que o coder recebe: parecer do reviewer, ou o pedido de ajuste do próprio dono."""
    if not state.get("review") or state.get("approved"):
        return ""
    rv = state["review"]
    if rv.startswith("Pedido do dono"):
        return f"\n\nO DONO pediu este ajuste (atenda e mantenha o que já estava certo):\n{rv}"
    return f"\n\nO Reviewer REPROVOU. Parecer:\n{rv}"


def guard_msg(state) -> str:
    if state.get("guard_report") and not state.get("guard_ok", True):
        return f"\n\nO GUARDIÃO devolveu o trabalho: falta cumprir a definição de pronto das diretrizes.\n{state['guard_report']}\nCorrija os itens com ✗."
    return ""


def sandbox_msg(state) -> str:
    if state.get("sandbox_log") and not state.get("sandbox_ok", True):
        return f"\n\nO SANDBOX (Docker) falhou na última tentativa. Log:\n{state['sandbox_log']}"
    return ""


def gate_steps(flow: Flow, gates: dict[str, bool]) -> dict[str, str]:
    """Quais passos precisam de aprovação ANTES de rodar, e de qual etapa (plan/sandbox) cada um vem."""
    out: dict[str, str] = {}
    if gates.get("plan"):   # depois que o plano existe, antes de gastar com código
        for st in flow.steps.values():
            if st["type"] == "plan" and st.get("next") not in (None, "end"):
                out[st["next"]] = "plan"
    if gates.get("sandbox"):
        for name, st in flow.steps.items():
            if st["type"] == "sandbox":
                out[name] = "sandbox"
    return out


def build_dev_graph(ws: Workspace, flow: Flow | None = None, *, start: str | None = None, pause_before=(), sandbox_up=None, team=None):
    flow = flow or load_flow("dev")

    def can_continue(state: DevState) -> bool:
        return (state["iteration"] < state["max_iterations"] and state["cost_usd"] < state["max_cost_usd"]
                and state.get("steps", 0) < flow.max_steps)

    def counted(fn):
        def wrapped(state: DevState) -> dict:
            out = fn(state)
            out["steps"] = state.get("steps", 0) + 1
            return out
        return wrapped

    def spent(state, agent):
        return state["cost_by_agent"].get(agent.name, 0.0)

    def make_plan(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            msg = f"Tarefa:\n{state['task']}\n\nArquivos do projeto:\n{ws.list_files(ws.workdir)}" + owner_notes(ws)
            reply = ask(agent, msg, run_id=state["run_id"], step=0, spent_by_agent=spent(state, agent))
            return {"plan": reply.text, **_record(state, agent.name, reply, 0)}
        return node

    def make_code(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            it = state["iteration"] + 1
            msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
            if not state["tests_ok"] and state["test_output"]:
                msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
            msg += review_msg(state) + sandbox_msg(state) + guard_msg(state) + owner_notes(ws)
            tools, allowed, agent = _tools_for(agent, default_all=True)
            rt = Runtime(ws, state["run_id"])
            reply = ask_tools(agent, msg, run_id=state["run_id"], step=it, tools=tools, call_tool=lambda n, a: rt.call(agent, n, a),
                              spent_by_agent=spent(state, agent))
            return {"iteration": it, "review": "", **_record(state, agent.name, reply, it)}
        return node

    def make_tests(name, st):
        def node(state):
            ok, out = ws.run_tests()
            line = out.strip().splitlines()[-1] if out.strip() else ""
            return {"tests_ok": ok, "test_output": out, "transcript": [
                {"step": state["iteration"], "agent": "tester", "text": ("PASSARAM: " if ok else "FALHARAM: ") + line,
                 "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    def make_review(name, st):
        def node(state):
            agent = load_agent(st["agent"])
            diff = ws.diff()
            msg = (f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\n"
                   f"Resultado dos testes (passando):\n{state['test_output']}\n\nDiff COMPLETO do trabalho (tudo que este job mudou):\n```diff\n{diff}\n```")
            pedido = (state.get("notes") or {}).get("pedido_do_dono")
            if pedido:
                msg += f"\n\nNesta rodada o dono pediu este ajuste. Confira se foi atendido, considerando também o que já estava feito e aprovado:\n{pedido}"
            reply = ask(agent, msg, run_id=state["run_id"], step=state["iteration"], spent_by_agent=spent(state, agent))
            approved = _verdict(reply.text)
            h = hashlib.sha1(diff.encode()).hexdigest()
            stuck = (not approved) and (state.get("notes") or {}).get("diff_hash") == h   # reprovou de novo e o código não mudou
            return {"review": reply.text, "approved": approved, "notes": {"diff_hash": h, "estagnado": "1" if stuck else ""},
                    **_record(state, agent.name, reply, state["iteration"])}
        return node

    def make_agent(name, st):
        """Passo genérico: monta o contexto pelo `include`, chama o agente (com ferramentas se ele tiver) e guarda a saída."""
        def node(state):
            agent = load_agent(st["agent"])
            parts = [f"Tarefa:\n{state['task']}"]
            for item in st.get("include") or []:
                if item == "plan":
                    parts.append(f"Plano:\n{state['plan']}")
                elif item == "test_output":
                    parts.append(f"Saída dos testes:\n{state['test_output']}")
                elif item == "review":
                    parts.append(f"Parecer anterior:\n{state['review']}")
                elif item == "diff":
                    parts.append(f"Diff:\n```diff\n{ws.diff()}\n```")
                elif str(item).startswith("notes."):
                    key = item.split(".", 1)[1]
                    parts.append(f"{key}:\n{state.get('notes', {}).get(key, '(ainda não existe)')}")
            if st.get("instruction"):
                parts.append(st["instruction"])
            parts.append(f"Pasta do projeto: {ws.workdir}")
            msg = "\n\n".join(parts)
            step_no = state["iteration"]
            tools, allowed, agent = _tools_for(agent, default_all=False)
            if tools:
                rt = Runtime(ws, state["run_id"])
                reply = ask_tools(agent, msg, run_id=state["run_id"], step=step_no, tools=tools, call_tool=lambda n, a: rt.call(agent, n, a),
                                  spent_by_agent=spent(state, agent))
            else:
                reply = ask(agent, msg, run_id=state["run_id"], step=step_no, spent_by_agent=spent(state, agent))
            out = {"notes": {st.get("output", name): reply.text}, **_record(state, agent.name, reply, step_no)}
            if st.get("verdict"):
                out.update({"review": reply.text, "approved": _verdict(reply.text)})
            return out
        return node

    def make_harness(name, st):
        """Passo com harness externo: ele altera o worktree sozinho; o custo vem da diferença de gasto da chave do agente."""
        def node(state):
            agent = load_agent(st["agent"])
            it = state["iteration"] + 1
            msg = f"Tarefa:\n{state['task']}\n\nPlano:\n{state['plan']}\n\nPasta do projeto: {ws.workdir}"
            if not state["tests_ok"] and state["test_output"]:
                msg += f"\n\nOs testes FALHARAM na última tentativa. Saída:\n{state['test_output']}"
            msg += review_msg(state) + sandbox_msg(state) + guard_msg(state) + owner_notes(ws)
            before = spend_of(agent.name)
            try:
                spec = harness_mod.resolve(st["harness"], agent, msg)
                code, out = harness_mod.run(spec, ws.root, log_path=ws.root.parent / f"harness-{name}-{it}.log")
                text = f"[{st['harness']} saiu com código {code}]\n{out}"
            except harness_mod.HarnessUnavailable as e:
                text = f"ERRO: {e}"
            cost = max(0.0, spend_of(agent.name) - before)
            return {"iteration": it, "review": "", **_record(state, agent.name, Reply(text, cost, 0, 0), it)}
        return node

    def make_sandbox(name, st):
        def node(state):
            if sandbox_up is None:
                ok, log, url = False, "Este fluxo tem um passo de sandbox, mas a tarefa não pertence a um projeto com ambiente.", None
            else:
                ok, log, url = sandbox_up(ws.root)
            return {"sandbox_ok": ok, "sandbox_log": log, "sandbox_url": url or "", "transcript": [
                {"step": state["iteration"], "agent": "sandbox", "text": ("NO AR: " if ok else "FALHOU: ") + log[-700:],
                 "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    def run_member_harness(member, msg, log_path):
        """Membro com motor OpenHands: roda no container isolado; custo = quanto a chave do gatinho gastou.
        O OpenHands não usa o nosso prompt de sistema: quem ele é (prompt, jeito, memória) vai junto da tarefa."""
        msg = f"# Quem você é\n{system_prompt(member)}\n\n# Tarefa\n{msg}"
        before = spend_of(member.name)
        try:
            spec = harness_mod.resolve(team_mod.HARNESS_FOR["openhands"], member, msg)
            code, out = harness_mod.run(spec, ws.root, log_path=log_path)
            text = f"[OpenHands saiu com código {code}] {harness_mod.summary(out)}"
        except harness_mod.HarnessUnavailable as e:
            text = f"ERRO: {e}"
        return Reply(text, max(0.0, spend_of(member.name) - before), 0, 0)

    def make_manager(name, st):
        """Gerente: organiza o time num quadro de tarefas. Rodadas: gerente decide -> time executa o que está pronto -> gerente revisa."""
        proj_team = st["team"] == "projeto"
        specs = {m["agente"]: m for m in (team or [])} if proj_team else \
            {n: {"papel": n, "agente": n, "area": [], "motor": "nativo"} for n in st["team"]}
        team_names = list(specs)
        tools = [
            {"type": "function", "function": {"name": "create_task", "description": "Cria uma tarefa no quadro para um membro do time.", "parameters": {
                "type": "object", "properties": {"title": {"type": "string", "description": "título curto"},
                                                 "description": {"type": "string", "description": "o que fazer e o que trazer de volta"},
                                                 "assignee": {"type": "string", "enum": team_names or ["ninguem"], "description": "quem faz"},
                                                 "depends_on": {"type": "array", "items": {"type": "integer"}, "description": "números das tarefas de que esta depende"}},
                "required": ["title", "description", "assignee"]}}},
            {"type": "function", "function": {"name": "review_task", "description": "Revisa uma tarefa em review: aceitar ou mandar refazer.", "parameters": {
                "type": "object", "properties": {"num": {"type": "integer", "description": "número da tarefa"},
                                                 "decision": {"type": "string", "enum": ["accept", "redo"]},
                                                 "feedback": {"type": "string", "description": "o que falta, se for refazer"}},
                "required": ["num", "decision"]}}},
            {"type": "function", "function": {"name": "finish", "description": "Encerra: o pedido foi atendido.", "parameters": {
                "type": "object", "properties": {"summary": {"type": "string", "description": "resumo para o dono"}}, "required": ["summary"]}}},
        ]

        def node(state):
            mgr, run_id = load_agent(st["agent"]), state["run_id"]
            max_rounds, max_tasks = int(st.get("max_rounds", 4)), int(st.get("max_tasks", 8))
            if not specs:
                msg = "Este fluxo usa o time do projeto, mas o projeto não tem time. Cadastre os gatinhos em Projetos > Time."
                return {"iteration": state["iteration"] + 1, "notes": {st.get("output", name): msg, "gerente_finalizou": ""},
                        "transcript": [{"step": state["iteration"] + 1, "agent": st["agent"], "text": "ERRO: " + msg, "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
            members = {n: load_agent(n) for n in team_names}

            def roster_of(n, a):
                m = specs[n]
                if proj_team:
                    return team_mod.roster_line(m, a.role)
                return (f"- {n}: {a.role or 'sem descrição'} (ferramentas: "
                        f"{', '.join(g['tool'] for g in effective_grants(a) if g['policy'] != 'deny') or 'só conversa'})")
            roster = "\n".join(roster_of(n, a) for n, a in members.items())
            if proj_team:
                roster += ("\n\nCada membro SÓ consegue alterar arquivos da própria área (o que sair dela é desfeito). "
                           "Distribua pelo papel e pela área; se algo cruza áreas, quebre em uma tarefa para cada membro e use depends_on.")
            by_agent, cost, trans, it = dict(state["cost_by_agent"]), state["cost_usd"], [], state["iteration"] + 1
            done = {"summary": None}

            def record(agent_name, reply):
                nonlocal cost
                by_agent[agent_name] = by_agent.get(agent_name, 0.0) + reply.cost_usd
                cost += reply.cost_usd
                entry = {"step": it, "agent": agent_name, "text": reply.text, "cost_usd": reply.cost_usd, "tokens_in": reply.tokens_in,
                         "tokens_out": reply.tokens_out, "seq": f"{run_id}:{it}:{len(trans)}"}
                trans.append(entry)
                live(ws, entry)

            def mgr_tool(n, a):
                if n == "create_task":
                    if len(board.tasks(run_id)) >= max_tasks:
                        return f"ERRO: o quadro já tem {max_tasks} tarefas (limite). Revise as que voltaram ou finalize."
                    if a.get("assignee") not in members:
                        return f"ERRO: '{a.get('assignee')}' não está no time. Time: {', '.join(team_names)}."
                    if not str(a.get("title", "")).strip():
                        return "ERRO: a tarefa precisa de título."
                    t = board.add(run_id, str(a["title"]), str(a.get("description", "")), a["assignee"], a.get("depends_on") or [])
                    acts.append(f"#{t['num']} para {nick_of(t['assignee'])}: {t['title']}" + (f" (depois da #{', #'.join(map(str, t['depends_on']))})" if t["depends_on"] else ""))
                    return f"tarefa #{t['num']} criada para {t['assignee']}"
                if n == "review_task":
                    try:
                        num = int(a.get("num"))
                    except (TypeError, ValueError):
                        return "ERRO: informe o número da tarefa."
                    t = board.get(run_id, num)
                    if not t:
                        return f"ERRO: a tarefa #{num} não existe."
                    if t["status"] != "review":
                        return f"ERRO: a tarefa #{num} não está em revisão (está '{t['status']}')."
                    if a.get("decision") == "accept":
                        board.update(run_id, num, status="done")
                        acts.append(f"Aceitei a #{num} de {nick_of(t['assignee'])}.")
                        return f"tarefa #{num} aceita"
                    tries = t["attempts"] + 1
                    if tries >= board.MAX_ATTEMPTS:
                        board.update(run_id, num, status="blocked", feedback=str(a.get("feedback", "")), attempts=tries)
                        return f"tarefa #{num} bloqueada depois de {tries} tentativas; resolva de outro jeito ou finalize explicando"
                    board.update(run_id, num, status="todo", feedback=str(a.get("feedback", "")), attempts=tries)
                    acts.append(f"{nick_of(t['assignee'])}, refaz a #{num}: {str(a.get('feedback', '')).strip() or 'sem detalhe'}")
                    return f"tarefa #{num} voltou para {t['assignee']} refazer"
                if n == "finish":
                    done["summary"] = str(a.get("summary", "")).strip() or "(sem resumo)"
                    acts.append(f"Encerrando: {done['summary']}")
                    return "encerrado"
                return f"ERRO: ferramenta desconhecida {n}"

            rt = Runtime(ws, run_id)
            acts: list[str] = []

            def nick_of(n):
                a = members.get(n)
                return (a.nick or n) if a else n
            for rnd in range(max_rounds):
                if cost >= state["max_cost_usd"]:
                    break
                ctx = (f"Pedido do dono:\n{state['task']}\n\nSeu time:\n{roster}\n\nQuadro de tarefas:\n{board.text(run_id)}")
                if state.get("plan"):
                    ctx += f"\n\nPlano aprovado (siga-o ao criar as tarefas):\n{state['plan']}"
                if state.get("review") and not state.get("approved"):
                    ctx += f"\n\nO REVISOR rejeitou a entrega anterior:\n{state['review'][-2000:]}\nCrie tarefas para resolver o que ele apontou."
                ctx += sandbox_msg(state) + owner_notes(ws)
                if state.get("guard_report") and not state.get("guard_ok", True):
                    ctx += f"\n\nO GUARDIÃO devolveu o trabalho do time (definição de pronto):\n{state['guard_report']}\nCrie tarefas para corrigir."
                if not state["tests_ok"] and state["test_output"]:
                    ctx += f"\n\nOs TESTES do projeto falharam depois do trabalho do time. Saída:\n{state['test_output'][-1500:]}\nCrie tarefas para corrigir."
                ctx += f"\n\nRodada {rnd + 1} de {max_rounds}. Crie tarefas, revise as que estão em review, ou finalize."
                acts.clear()
                mreply = ask_tools(mgr, ctx, run_id=run_id, step=it, tools=tools, call_tool=mgr_tool,
                                   spent_by_agent=by_agent.get(mgr.name, 0.0), max_turns=8)
                created = [x for x in acts if x.startswith("#")]
                said = ([f"Tarefas: " + "; ".join(created)] if created else []) + [x for x in acts if not x.startswith("#")]
                # na reunião aparece o que o gerente FEZ (distribuiu, aceitou, pediu refação), não o "ok" do modelo
                record(mgr.name, Reply("\n".join(said) or mreply.text, mreply.cost_usd, mreply.tokens_in, mreply.tokens_out))
                if done["summary"] is not None:
                    break
                for t in board.ready(run_id):   # o time trabalha nas tarefas prontas
                    if cost >= state["max_cost_usd"]:
                        break
                    board.update(run_id, t["num"], status="doing")
                    member = members[t["assignee"]]
                    live(ws, {"step": it, "agent": member.name, "text": f"Peguei a #{t['num']}: {t['title']}", "cost_usd": 0.0, "kind": "start", "transient": True})
                    deps = [board.get(run_id, d) for d in t["depends_on"]]
                    msg = (f"Pedido geral do dono:\n{state['task']}\n\nSua tarefa (#{t['num']}), dada pelo gerente: {t['title']}\n{t['description']}")
                    if t["feedback"]:
                        msg += f"\n\nO gerente pediu para REFAZER: {t['feedback']}\nSeu resultado anterior:\n{t['result'][:1500]}"
                    for d in deps:
                        if d:
                            msg += f"\n\nResultado da tarefa #{d['num']} ({d['assignee']}): {d['result'][:1500]}"
                    spec = specs[t["assignee"]]
                    area = spec["area"]
                    if area:
                        msg += (f"\n\nSeu papel: {spec['papel']}. Sua ÁREA: {', '.join(area)}. Só altere arquivos dentro dela: "
                                "o que você mexer fora será desfeito automaticamente.")
                    msg += owner_notes(ws) + f"\n\nPasta do projeto: {ws.workdir}\nAo terminar, responda com o resultado: o que você fez ou o que trouxe."
                    before = team_mod.snapshot(ws.root) if area else None
                    if spec["motor"] == "openhands":
                        reply = run_member_harness(member, msg, ws.root.parent / f"harness-t{t['num']}-{t['attempts'] + 1}.log")
                    else:
                        # no time do projeto, quem é nativo e não tem permissão nenhuma ganha as ferramentas locais (é um programador)
                        m_tools, _, m_eff = _tools_for(member, default_all=proj_team)
                        if m_tools:
                            def guarded(n, a, m=m_eff, area=area):
                                if area and n == "write_file" and not team_mod.in_area(str(a.get("path", "")), area):
                                    return f"ERRO: {a.get('path')} está fora da sua área ({', '.join(area)}). Peça ao gerente para outro membro fazer."
                                return rt.call(m, n, a)
                            reply = ask_tools(m_eff, msg, run_id=run_id, step=it, tools=m_tools, call_tool=guarded,
                                              spent_by_agent=by_agent.get(member.name, 0.0))
                        else:
                            reply = ask(member, msg, run_id=run_id, step=it, spent_by_agent=by_agent.get(member.name, 0.0))
                    if area:
                        inside, reverted = team_mod.enforce(ws.root, before, area)
                        if reverted:
                            reply = Reply(reply.text + f"\n\n[leona] DESFEITO por estar fora da área de {member.name} ({', '.join(area)}): "
                                          + ", ".join(reverted[:20]), reply.cost_usd, reply.tokens_in, reply.tokens_out)
                    board.update(run_id, t["num"], status="review", result=reply.text[:6000])
                    record(member.name, reply)
            finished = done["summary"] is not None
            summary = done["summary"] or "O gerente não finalizou dentro do limite de rodadas."
            return {"iteration": it, "cost_usd": cost, "cost_by_agent": by_agent, "transcript": trans,
                    "notes": {st.get("output", name): summary, "gerente_finalizou": "1" if finished else ""}}
        return node

    has_tests = any(st["type"] == "tests" for st in flow.steps.values())

    def make_guardian(name, st):
        """Confere sozinho a definição de pronto (diretrizes da casa + do projeto). Sem modelo: é trava, não opinião."""
        def node(state):
            res = guidelines.check(ws.root, ws.diff(), state["tests_ok"] if has_tests else None)
            ok = all(r["ok"] for r in res)
            text = guidelines.report(res)
            return {"guard_ok": ok, "guard_report": text, "notes": {"dod": json.dumps(res, ensure_ascii=False)}, "transcript": [
                {"step": state["iteration"], "agent": "guardiao", "text": ("PRONTO\n" if ok else "DEVOLVIDO\n") + text, "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}]}
        return node

    makers = {"guardian": make_guardian, "manager": make_manager, "sandbox": make_sandbox, "plan": make_plan, "code": make_code, "harness": make_harness, "tests": make_tests, "review": make_review, "agent": make_agent}
    pause = set(pause_before)

    def tgt(t: str) -> str:
        if t == "end":
            return END
        return f"__gate__{t}" if t in pause else t

    g = StateGraph(DevState)
    for name, st in flow.steps.items():
        g.add_node(name, counted(makers[st["type"]](name, st)))
    for t in pause:   # nó de aprovação: pausa uma vez; depois de aprovado deixa passar
        def gate(state, t=t):
            return {"paused_at": "" if t in (state.get("gates_passed") or []) else t}
        g.add_node(f"__gate__{t}", gate)
        g.add_conditional_edges(f"__gate__{t}", lambda s, t=t: t if t in (s.get("gates_passed") or []) else END, {t: t, END: END})
    g.add_edge(START, start or flow.start)
    for name, st in flow.steps.items():
        kind = st["type"]
        if kind in ("plan", "code", "harness", "manager") or (kind == "agent" and not st.get("verdict")):
            g.add_edge(name, tgt(st["next"]))
        elif kind in ("tests", "sandbox", "guardian"):
            ok, bad = tgt(st["on_pass"]), tgt(st["on_fail"])
            flag = {"tests": "tests_ok", "sandbox": "sandbox_ok", "guardian": "guard_ok"}[kind]
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad, flag=flag: ok if s.get(flag) else (bad if can_continue(s) else END),
                                    {t: t for t in {ok, bad, END}})
        else:  # review ou agent com verdict
            ok, bad = tgt(st["on_approve"]), tgt(st["on_reject"])
            g.add_conditional_edges(name, lambda s, ok=ok, bad=bad: ok if s["approved"] else (bad if can_continue(s) and not (s.get("notes") or {}).get("estagnado") else END),
                                    {t: t for t in {ok, bad, END}})
    return g.compile()
