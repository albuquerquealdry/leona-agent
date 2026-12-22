"""O gato como grafo LangGraph: laço modelo <-> ferramentas, pausa para o OK do dono e capacidades."""
import json

import pytest

from leona_agent import agente, agents, chat, llm, ops, projetos


class _Msg:
    def __init__(self, content=None, tool_calls=None):
        self.content, self.tool_calls = content, tool_calls

    def model_dump(self, exclude_none=True):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [{"id": f"t{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                               for i, (n, a) in enumerate(self.tool_calls)]
        return {k: v for k, v in d.items() if v is not None}


class _Raw:
    headers = {"x-litellm-response-cost": "0.001"}

    def __init__(self, msg):
        self.msg = msg

    def parse(self):
        msg = self.msg
        return type("C", (), {"choices": [type("Ch", (), {"message": msg})()], "usage": None})()


def script(monkeypatch, steps):
    """O 'modelo' responde na ordem: cada passo é ("tool", nome, args) ou ("text", texto)."""
    it = iter(steps)

    def create(agent, **kw):
        kind, *rest = next(it)
        return _Raw(_Msg(tool_calls=[(rest[0], rest[1])]) if kind == "tool" else _Msg(content=rest[0]))
    monkeypatch.setattr(llm, "_create", create)


def test_graph_loops_tools_and_answers(monkeypatch):
    a = agents.validate(dict(name="x", model="m"))
    calls = []
    script(monkeypatch, [("tool", "somar", {"a": 1}), ("text", "deu 2")])
    r = agente.run(a, "sys", [{"role": "user", "content": "soma"}], tools=[{"type": "function", "function": {"name": "somar"}}],
                   call_tool=lambda n, args: calls.append((n, args)) or "2", session="t")
    assert r.text == "deu 2" and calls == [("somar", {"a": 1})] and r.pendente is None and r.cost_usd == pytest.approx(0.002)


def test_dangerous_tool_pauses_and_resumes_after_restart(monkeypatch):
    a = agents.validate(dict(name="x", model="m"))
    seen = []

    def tool(n, args):
        seen.append(dict(args))
        return "rodei: reboot ok" if args.get("_dono_ok") else "PRECISA DO OK DO DONO: esse comando é perigoso (desligar)"
    script(monkeypatch, [("tool", "rodar_comando", {"maquina": "vm", "comando": "sudo reboot"}), ("text", "reiniciei a vm")])
    r = agente.run(a, "sys", [{"role": "user", "content": "reinicia"}], tools=[], call_tool=tool, session="t")
    assert r.text == "" and r.pendente["ferramenta"] == "rodar_comando" and r.pendente["args"]["comando"] == "sudo reboot"
    # "painel reiniciou": o grafo é montado de novo do zero e continua do checkpoint
    r2 = agente.resume(a, r.pendente["thread"], True, tools=[], call_tool=tool, session="t")
    assert r2.text == "reiniciei a vm" and seen[-1].get("_dono_ok") is True
    with pytest.raises(ValueError):
        agente.resume(a, r.pendente["thread"], True, tools=[], call_tool=tool, session="t")   # o OK vale uma vez


def test_owner_says_no(monkeypatch):
    a = agents.validate(dict(name="x", model="m"))
    script(monkeypatch, [("tool", "implantar", {"maquina": "vm"}), ("text", "ok, não implantei")])
    ran = []
    r = agente.run(a, "sys", [], tools=[], call_tool=lambda n, args: ran.append(args) or "PRECISA DO OK DO DONO: implantar", session="t")
    r2 = agente.resume(a, r.pendente["thread"], False, tools=[], call_tool=lambda n, args: ran.append(args) or "x", session="t")
    assert r2.text == "ok, não implantei" and not any(x.get("_dono_ok") for x in ran)


def test_chat_turn_end_to_end_with_pause(team, monkeypatch):
    p = projetos.new("Ops", "mapa")
    agents.save_agent(agents.validate(dict(name="jujuba", nick="Jujuba", especialidade="sre", model="m")))
    ops.save_host(p["slug"], {"nome": "vm-web", "endereco": "10.0.0.20", "usuario": "leona-ops"})
    ops.ensure_key()
    ran = []
    monkeypatch.setattr(ops, "run", lambda h, cmd, timeout=60: ran.append(cmd) or {"codigo": 0, "saida": "ok", "segundos": 0.1})
    script(monkeypatch, [("tool", "rodar_comando", {"maquina": "vm-web", "comando": "sudo reboot"}), ("text", "Reiniciei a vm-web.")])
    chat.route(p["slug"], "@jujuba reinicia a vm-web", chat=llm.chat)
    last = chat.messages(p["slug"])[-1]
    assert last["pergunta"] == "ok_dono" and "sudo reboot" in last["texto"] and last.get("thread") and ran == []
    chat.route(p["slug"], "sim, pode", chat=llm.chat)          # sem @: vai para quem perguntou, e retoma o turno pausado
    assert ran == ["sudo reboot"] and chat.messages(p["slug"])[-1]["texto"] == "Reiniciei a vm-web."


def test_capabilities_gate_tools(team):
    a = agents.validate(dict(name="pipoca", especialidade="front", model="m"))
    assert "rodar_comando" not in [t["function"]["name"] for t in chat.tools_for(a)]
    b = agents.validate(dict(name="pipoca", especialidade="front", model="m", capacidades=["cards", "deploy"]))
    names = [t["function"]["name"] for t in chat.tools_for(b)]
    assert "implantar" in names and "rodar_local" not in names and "rodar_comando" not in names
    agents.save_agent(b)
    p = projetos.new("X", "mapa")
    call = chat.make_call_tool(p["slug"], b, "roda uptime", [])
    assert "não tem a capacidade" in call("rodar_comando", {"maquina": "m", "comando": "uptime"})
    with pytest.raises(ValueError):
        agents.validate(dict(name="y", model="m", capacidades=["voar"]))
