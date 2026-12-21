import subprocess

import pytest

from leona_agent import execucao as E
from leona_agent import openhands
from leona_agent import projetos as P


def _ready_project(team):
    p = P.new("Agenda", "mapa")
    P.atualizar_resumo(p, objetivo="contatos", stack="Python")
    P.salvar_segmento(p, team, nome="API", time=["biscoito"])
    P.salvar_card(p, team, segmento="S1", titulo="API", criterios=["GET /contatos 200"], responsavel="biscoito")
    P.salvar_card(p, team, segmento="S1", titulo="Tela", criterios=["lista"], responsavel="pipoca", depende_de=["C1"])
    P.marcar_pronto(p, team)
    P.save(p)
    return p


def fake_run(files, ok=True, msg="fiz"):
    calls = []

    def run(agent, repo, task, log):
        calls.append(task)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text('{"summary": "Create app.py", "action": {"kind": "FileEditorAction"}}\n')
        for name, content in files.items():
            (repo / name).write_text(content)
        return ok, msg
    run.calls = calls
    return run


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()


def test_card_cycle_with_approval(team, monkeypatch):
    p = _ready_project(team)
    run = fake_run({"app.py": "print('oi')\n"})
    monkeypatch.setattr(E, "run_card", run)
    with pytest.raises(ValueError, match="depende de C1"):
        E.start(p["slug"], "C2", background=False)
    v = E.start(p["slug"], background=False)
    assert v["cards"]["C1"]["status"] == "revisar" and v["cards"]["C1"]["arquivos"] == [{"status": "A", "arquivo": "app.py"}]
    assert "Critérios de aceite" in run.calls[0] and "GET /contatos 200" in run.calls[0] and "Biscoito" in run.calls[0]
    repo = E.repo_of(p)
    assert (repo / "AGENTS.md").exists() and git(repo, "branch", "--show-current") == "main"
    assert not (repo / "app.py").exists()                 # main só muda quando o dono aprova
    assert "+print('oi')" in E.diff(p["slug"], "C1")
    assert v["proximo"] is None                            # C2 espera C1 ser aprovado
    v = E.approve(p["slug"], "C1")
    assert v["cards"]["C1"]["status"] == "feito" and (repo / "app.py").exists() and v["proximo"] == "C2"
    assert "card/C1" not in git(repo, "branch")
    assert [x["slug"] for x in P.list_all()] == [p["slug"]]   # o .exec.json não aparece como projeto
    # o card seguinte recebe o que já foi feito
    E.start(p["slug"], background=False)
    assert "C1 API: fiz" in run.calls[1]


def test_redo_sends_feedback_and_discards_attempt(team, monkeypatch):
    p = _ready_project(team)
    run = fake_run({"app.py": "v1\n"})
    monkeypatch.setattr(E, "run_card", run)
    E.start(p["slug"], background=False)
    monkeypatch.setattr(E, "start", lambda slug, card=None, background=True, _s=E.start: _s(slug, card, background=False))
    v = E.redo(p["slug"], "C1", "use FastAPI")
    assert "AJUSTE pedido pelo dono (tentativa 2)" in run.calls[1] and "use FastAPI" in run.calls[1]
    assert v["cards"]["C1"]["status"] == "revisar" and v["cards"]["C1"]["tentativa"] == 2
    assert len(v["cards"]["C1"]["historico"]) == 2


def test_failure_and_no_changes(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"x.py": "1"}, ok=False, msg="limite de uso"))
    v = E.start(p["slug"], background=False)
    assert v["cards"]["C1"]["status"] == "falhou" and "limite" in v["cards"]["C1"]["resultado"]
    assert "card/C1" not in git(E.repo_of(p), "branch") and not (E.repo_of(p) / "x.py").exists()
    E.back_to_queue(p["slug"], "C1")
    monkeypatch.setattr(E, "run_card", fake_run({}))
    v = E.start(p["slug"], background=False)
    assert v["cards"]["C1"]["status"] == "falhou" and "não mudou nenhum arquivo" in v["cards"]["C1"]["resultado"]


def test_plan_locks_running_and_done_cards_but_not_review(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"a.py": "1"}))
    E.start(p["slug"], background=False)
    p = P.load(p["slug"])
    # em revisão pode corrigir o card (o próximo passo é pedir ajuste)
    P.salvar_card(p, team, id="C1", segmento="S1", titulo="API v2", criterios=["novo"], responsavel="biscoito")
    P.save(p)
    E.approve(p["slug"], "C1")
    p = P.load(p["slug"])
    with pytest.raises(ValueError, match="já está 'feito'"):
        P.salvar_card(p, team, id="C1", segmento="S1", titulo="outro", responsavel="biscoito")
    with pytest.raises(ValueError, match="não pode ser removido"):
        P.remover_card(p, "C1")


def test_requires_ready_project(team):
    p = P.new("x", "mapa")
    with pytest.raises(ValueError, match="não está pronto"):
        E.start(p["slug"], background=False)


def test_recover_marks_running_as_failed(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(openhands, "cleanup_orphans", lambda: 0)
    E._set(p["slug"], "C1", status="fazendo")
    E.recover()
    assert E.state(p["slug"])["C1"]["status"] == "falhou"


def test_openhands_parsing(tmp_path):
    log = tmp_path / "l.log"
    log.write_text("ruído\n" + "\n".join([
        '{"summary": "List files", "action": {"kind": "TerminalAction", "command": "ls"}}',
        '{"action": {"kind": "FinishAction", "message": "Pronto: API criada"}}']))
    ev = openhands.read_events(log)
    assert openhands.activity(log) == ["List files", "terminou"]
    assert openhands.finish_message(ev) == "Pronto: API criada"
    assert "limite de uso" in openhands.explain_error({"code": "LLMRateLimitError", "detail": "429"})


def test_docker_argv_never_carries_key_value(team, monkeypatch):
    from leona_agent import agents
    monkeypatch.setattr(openhands, "key_for", lambda n: "sk-segredo")
    a = agents.load_agent("biscoito")
    env = openhands.env_for(a)
    argv = openhands.argv(tmp := __import__("pathlib").Path("/tmp/x"), "n", a, env, "tarefa")
    assert "sk-segredo" not in " ".join(argv) and "LLM_API_KEY" in argv
    assert "--cap-drop" in argv and "leona-agentes" in argv and f"{tmp.resolve()}:/workspace" in argv


def test_timeline_pairs_actions_with_output(tmp_path):
    import json
    log = tmp_path / "l.log"
    ev = [
        {"id": "a1", "kind": "ActionEvent", "timestamp": "t1", "summary": "Run tests", "reasoning_content": "**Rodar** os testes",
         "action": {"kind": "TerminalAction", "command": "pytest -q"}},
        {"kind": "ObservationEvent", "action_id": "a1", "observation": {"content": [{"type": "text", "text": "\x1b[?2004l1 failed"}], "exit_code": 1}},
        {"id": "a2", "kind": "ActionEvent", "timestamp": "t2", "summary": "", "action": {"kind": "FileEditorAction", "command": "create", "path": "/workspace/app.py", "file_text": "x=1"}},
        {"kind": "ConversationErrorEvent", "timestamp": "t3", "code": "LLMRateLimitError", "detail": "429"},
    ]
    log.write_text("\n".join(json.dumps(e) for e in ev))
    t = openhands.timeline(log)
    assert t[0]["tipo"] == "terminal" and t[0]["saida"] == "1 failed" and t[0]["erro"] and t[0]["pensamento"] == "Rodar os testes"
    assert t[1] == {**t[1], "tipo": "criar", "caminho": "app.py", "codigo": "x=1", "titulo": "Criou app.py"}
    assert t[2]["tipo"] == "erro" and "limite de uso" in t[2]["titulo"]


def test_untracked_leftovers_on_main_are_cleaned_but_tracked_changes_block(team, monkeypatch):
    p = _ready_project(team)
    monkeypatch.setattr(E, "run_card", fake_run({"app.py": "1"}))
    repo = E.prepare_repo(p)
    (repo / "gerado").mkdir()
    (repo / "gerado" / "build.txt").write_text("lixo de build")
    E.start(p["slug"], background=False)          # não trava: o lixo some
    assert not (repo / "gerado").exists()
    E.back_to_queue(p["slug"], "C1")
    (repo / "AGENTS.md").write_text("mexido à mão")
    with pytest.raises(ValueError, match="versionados alterados"):
        E.start(p["slug"], background=False)


def test_redo_keeps_previous_attempt_and_build_output_stays_out(team, monkeypatch):
    p = _ready_project(team)

    def run(agent, repo_, task, log):
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("")
        (repo_ / "app.py").write_text("v")
        (repo_ / ".next").mkdir(exist_ok=True)
        (repo_ / ".next" / "cache.bin").write_text("lixo")
        return True, "fiz"
    monkeypatch.setattr(E, "run_card", run)
    E.start(p["slug"], background=False)
    repo = E.repo_of(P.load(p["slug"]))
    assert ".next" not in git(repo, "show", "--name-only", "--format=", "card/C1")
    E.back_to_queue(p["slug"], "C1")
    assert "tentativa/C1-1" in git(repo, "branch")


def test_card_runs_in_its_own_worktree_and_main_stays_clean(team, monkeypatch):
    p = _ready_project(team)
    seen = {}

    def run(agent, wt, task, log):
        repo = E.repo_of(p)
        seen["wt"] = wt
        (wt / "app.py").write_text("print('oi')\n")
        seen["main_branch"] = git(repo, "branch", "--show-current")
        seen["main_status"] = git(repo, "status", "--porcelain")      # a pasta principal não vê o trabalho do card
        E._clean_main(repo)                                           # aprovar/executar outro card no meio não quebra nada
        assert (wt / "app.py").exists()                               # e não descarta o que o OpenHands fez
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("")
        return True, "fiz"
    monkeypatch.setattr(E, "run_card", run)
    v = E.start(p["slug"], background=False)
    assert seen["wt"] == E.worktree_of(p["slug"], "C1") and seen["main_branch"] == "main" and seen["main_status"] == ""
    assert v["cards"]["C1"]["status"] == "revisar" and v["cards"]["C1"]["arquivos"] == [{"status": "A", "arquivo": "app.py"}]
    assert not E.worktree_of(p["slug"], "C1").exists()               # pasta do card some; a branch fica para revisão
    E.approve(p["slug"], "C1")
    assert (E.repo_of(p) / "app.py").exists()


def test_openhands_mounts_git_dir_for_worktree(team, tmp_path):
    from leona_agent import agents as A
    p = _ready_project(team)
    repo = E.prepare_repo(p)
    wt = E.new_worktree(repo, p["slug"], "C1")
    argv = openhands.argv(wt, "x", A.load_agent("biscoito"), {}, "t")
    common = str((repo / ".git").resolve())
    assert f"{common}:{common}" in argv and f"{wt.resolve()}:/workspace" in argv
    E._drop_branch(repo, "card/C1")
    assert not wt.exists() and "card/C1" not in git(repo, "branch")
