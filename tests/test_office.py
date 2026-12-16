"""Escritório: traduz jobs e transcrições em salas, reunião e entrega; delegar e falar com a sala."""
import json

from leona_agent import office


def test_falas_viram_mensagens_legiveis():
    m = office.message_of({"agent": "tester", "text": "== 5 passed in 0.3s ==", "cost_usd": 0})
    assert m["kind"] == "action" and "5 passed" in m["text"]
    g = office.message_of({"agent": "guardiao", "text": "DEVOLVIDO\n- README presente: falta README.md"})
    assert g["kind"] == "block" and "README" in g["text"]
    c = office.message_of({"agent": "gato-back", "text": "## Resumo\n**API** pronta em `app/main.py`"})
    assert c["kind"] == "say" and "**" not in c["text"] and "`" not in c["text"] and "API pronta" in c["text"]
    d = office.message_of({"agent": "gato-back", "text": "feito\n\n[leona] DESFEITO por estar fora da área de gato-back (app/**): README.md"})
    assert d["kind"] == "block" and "fora da área" in d["text"]


def test_reuniao_junta_ao_vivo_sem_repetir_e_notas_do_dono(tmp_path, monkeypatch):
    monkeypatch.setattr(office, "RUNS_DIR", tmp_path)
    run = tmp_path / "r1"; run.mkdir()
    (run / "transcript.json").write_text(json.dumps([{"agent": "planner", "text": "plano", "seq": None}, {"agent": "gerente", "text": "Tarefas: #1", "seq": "r1:1:0"}]))
    (run / "ao-vivo.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"agent": "gerente", "text": "Tarefas: #1", "seq": "r1:1:0"},            # já está no transcript: não repete
        {"agent": "gato-back", "text": "API feita", "seq": "r1:1:1"},           # ainda não: aparece
        {"agent": "gato-front", "text": "Peguei a #2: página", "kind": "start", "transient": True}]) + "\n")
    (run / "notas-do-dono.jsonl").write_text(json.dumps({"text": "usa fundo escuro", "after": 1}) + "\n")
    job = {"run_id": "r1", "status": "running"}
    msgs = office.meeting(job)
    assert [m["who"] for m in msgs] == ["planner", "voce", "gerente", "gato-back", "gato-front"]
    assert msgs[-1]["kind"] == "start"
    msgs_done = office.meeting({"run_id": "r1", "status": "failed"})
    assert "gato-front" not in [m["who"] for m in msgs_done], "aviso de 'peguei a tarefa' some quando a reunião acaba"


def test_participantes_do_projeto_com_time(monkeypatch):
    class P:
        team = [{"agente": "gato-front"}, {"agente": "gato-back"}]
    monkeypatch.setattr(office.projects, "load_project", lambda n: P())
    who = office.participants({"flow": "projeto-time", "project": "x"})
    assert who[:4] == ["planner", "gerente", "gato-front", "gato-back"] and "guardiao" in who and "dev-reviewer" in who


def test_slug_e_titulo():
    assert office.slug("Criar um app de lista de compras") == "lista-compras"
    assert office.title_of("Faça X.\n\n## Projeto y") == "Faça X"


def test_ficha_de_sistema_e_de_agente():
    assert office.cat_card("guardiao")["system"] and office.cat_card("guardiao")["nick"] == "Guardião"
    b = office.cat_card("gato-back")
    assert b["nick"] == "Biscoito" and b["memory"] and not b["system"]
