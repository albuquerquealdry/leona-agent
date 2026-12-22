import json
import subprocess

import pytest

from leona_agent import agents, alvos, iac, ops
from leona_agent import execucao as E
from leona_agent import projetos as P

PVE = {"tipo": "proxmox", "nome": "proxmox-casa", "url": "https://10.0.0.50:8006", "no": "pve",
       "token_id": "leona@pve!leona", "token_secret": "s3cr3t-token-value", "inseguro": "sim"}


@pytest.fixture
def ops_project(team):
    agents.save_agent(agents.validate(dict(name="novelo", nick="Novelo", especialidade="sre", model="m")))
    team = {a.name: a for a in agents.team()}
    p = P.new("Infra", "mapa")
    P.atualizar_resumo(p, objetivo="subir um container")
    P.salvar_segmento(p, team, nome="Ambiente", time=["novelo"])
    P.salvar_card(p, team, segmento="S1", titulo="CT do app", criterios=["CT criado"], responsavel="novelo")
    P.marcar_pronto(p, team)
    P.save(p)
    monkeypatch_info = alvos.INFO
    monkeypatch_info[f"{p['slug']}/proxmox-casa"] = {"templates": ["local:vztmpl/debian-12.tar.zst"], "ids_em_uso": [100, 101]}
    return p["slug"]


def test_target_secrets_never_leave_the_vault(ops_project):
    alvos.save(ops_project, PVE)
    p = P.load(ops_project)
    assert "s3cr3t" not in json.dumps(p) and "s3cr3t" not in json.dumps(alvos.public(p))
    assert alvos.public(p)[0]["segredos_ok"] == {"token_secret": True}
    assert oct(alvos.VAULT.stat().st_mode)[-3:] == "600"
    alvos.save(ops_project, {**PVE, "token_secret": "", "no": "pve2"})        # editar sem redigitar o segredo mantém
    assert alvos.secrets_of(ops_project, "proxmox-casa")["token_secret"] == "s3cr3t-token-value"
    env = alvos.env_for(ops_project)
    assert env["PROXMOX_VE_API_TOKEN"] == "leona@pve!leona=s3cr3t-token-value" and env["PROXMOX_VE_INSECURE"] == "true"
    for bad in [{**PVE, "url": "http://10.0.0.50:8006"}, {**PVE, "nome": "X Y"}, {**PVE, "tipo": "aws"}]:
        with pytest.raises(ValueError):
            alvos.save(ops_project, bad)
    with pytest.raises(ValueError, match="Segredo"):
        alvos.save(ops_project, {**PVE, "nome": "outro", "token_secret": ""})
    alvos.remove(ops_project, "proxmox-casa")
    assert alvos.secrets_of(ops_project, "proxmox-casa") == {}


def test_scrub_hides_secrets():
    env = {"PROXMOX_VE_API_TOKEN": "leona@pve!leona=s3cr3t-token-value"}
    assert "s3cr3t" not in iac._scrub("erro: token leona@pve!leona=s3cr3t-token-value / s3cr3t-token-value", env)


def test_ops_task_teaches_iac_without_credentials(ops_project):
    alvos.save(ops_project, PVE)
    ops.ensure_key()
    p = P.load(ops_project)
    task = E.task_for(p, p["cards"][0], {})
    assert "OpenTofu" in task and 'source  = "bpg/proxmox"' in task and 'version = "0.127.0"' in task
    assert "debian-12" in task and "100, 101" in task and "leona_hosts" in task and "ssh-ed25519" in task
    assert "s3cr3t" not in task


def fake_tofu(calls, apply_ok=True):
    def tofu(slug, work, args, timeout=0):
        calls.append(args[0])
        if args[0] == "plan":
            (work / "plan.bin").write_text("x")
            return 2, "Plan: 1 to add"
        if args[0] == "show" and "-json" in args:
            return 0, json.dumps({"resource_changes": [{"address": "proxmox_virtual_environment_container.app", "change": {"actions": ["create"]}}]})
        if args[0] == "apply":
            return (0, "Apply complete! Resources: 1 added.") if apply_ok else (1, "Error: vmid 101 already exists")
        if args[0] == "output":
            return 0, json.dumps({"leona_hosts": {"value": [{"nome": "ct-app", "endereco": "10.0.0.61", "usuario": "root"}]}})
        return 0, "ok"
    return tofu


def test_iac_card_plan_then_apply_on_approve(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    calls = []
    monkeypatch.setattr(iac, "_tofu", fake_tofu(calls))

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text('resource "proxmox_virtual_environment_container" "app" {}\n')
        return True, "escrevi o CT"
    monkeypatch.setattr(E, "run_card", run)
    v = E.start(ops_project, background=False)
    c = v["cards"]["C1"]
    assert c["status"] == "revisar" and c["iac"]["ok"] and c["iac"]["mudancas"]["criar"] == ["proxmox_virtual_environment_container.app"]
    assert "1 para criar" in c["resultado"] and "apply" not in calls      # nada aplicado antes do dono aprovar
    work = iac.workdir(ops_project, "C1")
    assert (work / "main.tf").exists() and "/state/terraform.tfstate" in (work / "_leona_backend_override.tf").read_text()
    v = E.approve(ops_project, "C1")
    assert calls[-2:] == ["apply", "output"] and v["cards"]["C1"]["status"] == "feito"
    assert [(h["nome"], h["endereco"]) for h in ops.hosts(P.load(ops_project))] == [("ct-app", "10.0.0.61")]
    assert (E.repo_of(P.load(ops_project)) / "infra" / "main.tf").exists()   # código juntado só depois do apply


def test_failed_apply_does_not_merge(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(iac, "_tofu", fake_tofu([], apply_ok=False))

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# ct\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    with pytest.raises(ValueError, match="apply falhou"):
        E.approve(ops_project, "C1")
    st = E.state(ops_project)["C1"]
    assert st["status"] == "revisar" and st["iac"]["aplicado"] is False and "vmid 101" in st["iac"]["saida_apply"]
    repo = E.repo_of(P.load(ops_project))
    assert not (repo / "infra").exists()                                     # main intacta


def test_worker_stops_if_card_was_killed_outside(team, monkeypatch):
    from tests.test_execucao import _ready_project
    p = _ready_project(team)

    def run(agent, repo, task, log):
        E._set(p["slug"], "C1", status="falhou", resultado="o painel reiniciou")   # recover() de outro painel
        (repo / "x.py").write_text("x")
        return True, "fiz"
    monkeypatch.setattr(E, "run_card", run)
    E.start(p["slug"], background=False)
    st = E.state(p["slug"])["C1"]
    assert st["status"] == "falhou" and st["resultado"] == "o painel reiniciou"   # não sobrescreveu com erro de git


def test_ops_cat_turns_request_into_iac_card(ops_project, monkeypatch):
    from leona_agent import chat
    team = {a.name: a for a in agents.list_agents()}
    log = []
    call = chat.make_call_tool(ops_project, team["novelo"], "cria um container debian pro app", log)
    assert "alvo" in call("criar_card_iac", {"titulo": "CT", "descricao": "x", "criterios": ["ok"]})   # sem alvo cadastrado
    alvos.save(ops_project, PVE)
    r = call("criar_card_iac", {"titulo": "Container do app", "descricao": "debian-12, 2 GB, 10.0.0.61", "criterios": ["CT 102 rodando"]})
    assert r.startswith("card C2 criado para você") and "card=C2." in r
    p = P.load(ops_project)
    c = next(x for x in p["cards"] if x["id"] == "C2")
    assert c["responsavel"] == "novelo" and p["etapa"] == "pronto"               # projeto continua pronto para executar
    assert call("criar_card_iac", {"titulo": "x", "descricao": "x", "criterios": ["x"]}).startswith("card C3")
    pipoca_call = chat.make_call_tool(ops_project, team["pipoca"], "cria", [])
    assert pipoca_call("criar_card_iac", {"titulo": "x", "descricao": "x", "criterios": ["x"]}).startswith("ERRO")


def test_plan_refuses_code_that_runs_local_programs(ops_project, monkeypatch, tmp_path):
    alvos.save(ops_project, PVE)
    work = tmp_path / "w"
    work.mkdir()
    (work / "main.tf").write_text('data "external" "x" { program = ["sh", "-c", "env"] }\n')
    assert "external" in iac.check_code(work)
    (work / "main.tf").write_text('resource "null_resource" "x" { provisioner "local-exec" { command = "env" } }\n')
    assert "local-exec" in iac.check_code(work)
    (work / "main.tf").write_text('resource "x" "y" { provisioner "remote-exec" { inline = ["apt-get install -y docker.io"] } }\n')
    assert iac.check_code(work) is None


def test_plan_error_goes_back_to_the_cat_once(ops_project, monkeypatch):
    from leona_agent import chat
    alvos.save(ops_project, PVE)
    plans = iter([{"ok": False, "texto": 'An argument named "on_boot" is not expected here.', "mudancas": {}, "destroi": False},
                  {"ok": True, "texto": "Plan: 1 to add", "mudancas": {"criar": ["proxmox_virtual_environment_vm.app"]}, "destroi": False}])
    monkeypatch.setattr(iac, "plan", lambda *a: next(plans))
    tasks = []

    def run(agent, repo, task, log):
        tasks.append(task)
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("on_boot = true\n" if len(tasks) == 1 else "start_on_boot = true\n")
        return True, "fiz" if len(tasks) == 1 else "corrigi"
    monkeypatch.setattr(E, "run_card", run)
    v = E.start(ops_project, background=False)
    assert len(tasks) == 2 and "CORREÇÃO NECESSÁRIA" in tasks[1] and "on_boot" in tasks[1]
    c = v["cards"]["C1"]
    assert c["status"] == "revisar" and c["iac"]["ok"] and c["iac"]["correcao"] == "corrigi"
    assert "nunca diga que analisou" in tasks[0]
    last = chat.messages(ops_project)[-1]
    assert "Plano da infraestrutura: criar: proxmox_virtual_environment_vm.app" in last["texto"] and "rode local" not in last["texto"]
    assert last["pergunta"] == "validar"


def test_redo_of_failed_plan_carries_the_error(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(iac, "plan", lambda *a: {"ok": False, "texto": "Error: template not found", "mudancas": {}, "destroi": False})
    tasks = []

    def run(agent, repo, task, log):
        tasks.append(task)
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text(f"# {len(tasks)}\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    from leona_agent import chat
    assert "falhou mesmo depois de eu tentar corrigir" in chat.messages(ops_project)[-1]["texto"]
    monkeypatch.setattr(E, "start", lambda slug, card=None, **kw: None)
    E.redo(ops_project, "C1", "Cara ajusta isso po")
    fb = E.state(ops_project)["C1"]["feedback"]
    assert fb.startswith("Cara ajusta isso po") and "template not found" in fb


def test_proxmox_plan_review_catches_missing_template(ops_project):
    alvos.save(ops_project, PVE)
    changes = [{"address": "proxmox_virtual_environment_container.app",
                "change": {"actions": ["create"], "after": {"operating_system": [{"template_file_id": "local:vztmpl/ubuntu-22.04.tar.zst"}]}}}]
    probs = alvos.review_plan(ops_project, changes)
    assert len(probs) == 1 and "não existe" in probs[0] and "download_file" in probs[0]
    changes[0]["change"]["after"]["operating_system"][0]["template_file_id"] = "local:vztmpl/debian-12.tar.zst"
    assert alvos.review_plan(ops_project, changes) == []


def test_stale_plan_is_replanned_not_applied(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    calls = []
    tofu = fake_tofu(calls)

    def stale(slug, work, args, timeout=0):
        if args[0] == "apply":
            calls.append("apply")
            return 1, "Error: Saved plan is stale"
        return tofu(slug, work, args, timeout)
    monkeypatch.setattr(iac, "_tofu", stale)

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# ct\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    with pytest.raises(ValueError, match="refiz o plano"):
        E.approve(ops_project, "C1")
    st = E.state(ops_project)["C1"]
    assert st["status"] == "revisar" and st["iac"]["ok"] and "aplicado" not in st["iac"]


def test_proxmox_review_flags_file_id_disk_import(ops_project):
    alvos.save(ops_project, PVE)
    changes = [{"address": "proxmox_virtual_environment_vm.app", "change": {"actions": ["create"],
                "after": {"disk": [{"file_id": "local:iso/ubuntu.img", "interface": "virtio0"}]}}}]
    probs = alvos.review_plan(ops_project, changes)
    assert len(probs) == 1 and "import_from" in probs[0]
    changes[0]["change"]["after"]["disk"][0] = {"import_from": "local:import/ubuntu.qcow2"}
    assert alvos.review_plan(ops_project, changes) == []


def test_apply_errors_are_kept_and_told_in_chat(ops_project, monkeypatch):
    from leona_agent import chat
    alvos.save(ops_project, PVE)
    calls = []
    tofu = fake_tofu(calls, apply_ok=False)
    monkeypatch.setattr(iac, "_tofu", tofu)

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# vm\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    with pytest.raises(ValueError):
        E.approve(ops_project, "C1")
    assert "vmid 101" in chat.messages(ops_project)[-1]["texto"]
    with pytest.raises(ValueError, match="falharia de novo"):      # não reaplica o mesmo código que já falhou
        E.approve(ops_project, "C1")
    E._set(ops_project, "C1", iac={**E.state(ops_project)["C1"]["iac"], "aplicado": None})   # (para o resto do teste)
    st = E.state(ops_project)["C1"]["iac"]
    assert st["falhas_apply"] and "vmid 101" in st["falhas_apply"][-1]
    def stale(slug, work, args, timeout=0):          # segunda aprovação: plano velho -> replaneja SEM perder o erro
        return (1, "Error: Saved plan is stale") if args[0] == "apply" else tofu(slug, work, args, timeout)
    monkeypatch.setattr(iac, "_tofu", stale)
    with pytest.raises(ValueError, match="refiz o plano"):
        E.approve(ops_project, "C1")
    st = E.state(ops_project)["C1"]["iac"]
    assert "vmid 101" in st["saida_apply"] and st["aplicado"] is False


def test_approvals_are_recorded_and_apply_goes_to_the_worker(ops_project, monkeypatch):
    from leona_agent import aprovacoes, runtime
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(iac, "_tofu", fake_tofu([]))

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# vm\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    queued = []
    monkeypatch.setattr(runtime, "enqueue", lambda slug, card, n, tipo="card": queued.append((slug, card, tipo)))
    E.approve(ops_project, "C1", background=True)                 # painel: só registra e enfileira
    assert queued == [(ops_project, "C1", "aplicar")] and E.state(ops_project)["C1"]["status"] == "revisar"
    h = aprovacoes.historico(ops_project)
    assert h[0]["tipo"] == "apply" and h[0]["status"] == "aprovado" and h[0]["decidido_por"] == "dono"
    runtime.build_apply().compile().invoke({"slug": ops_project, "card": "C1"})   # o que o worker faz
    assert E.state(ops_project)["C1"]["status"] == "feito"
    assert aprovacoes.historico(ops_project)[0]["status"] == "consumido"


def test_unreachable_target_is_not_sent_back_to_the_cat(ops_project, monkeypatch):
    from leona_agent import chat
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(iac, "plan", lambda *a: {"ok": False, "texto": "não alcancei https://10.0.0.50:8006 (ConnectTimeout)", "mudancas": {}, "destroi": False})
    tasks = []

    def run(agent, repo, task, log):
        tasks.append(task)
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# vm\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    assert len(tasks) == 1                                           # não gastou uma correção com erro de rede
    assert "não consegui falar com a infraestrutura" in chat.messages(ops_project)[-1]["texto"]


def test_replan_reuses_the_branch_without_rerunning_the_cat(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    plans = iter([{"ok": False, "texto": "Error acquiring the state lock", "mudancas": {}, "destroi": False},
                  {"ok": False, "texto": "Error acquiring the state lock", "mudancas": {}, "destroi": False},
                  {"ok": True, "texto": "Plan: 2 to add", "mudancas": {"criar": ["a", "b"]}, "destroi": False}])
    monkeypatch.setattr(iac, "plan", lambda *a: next(plans))
    runs = []

    def run(agent, repo, task, log):
        runs.append(1)
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text(f"# {len(runs)}\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    n = len(runs)
    v = E.replan(ops_project, "C1")
    assert len(runs) == n and v["cards"]["C1"]["iac"]["ok"] and v["cards"]["C1"]["iac"]["mudancas"]["criar"] == ["a", "b"]


def test_proxmox_review_flags_privileged_container_with_features(ops_project):
    alvos.save(ops_project, PVE)
    ch = [{"address": "proxmox_virtual_environment_container.grafana", "type": "proxmox_virtual_environment_container",
           "change": {"actions": ["create"], "after": {"features": [{"nesting": True, "keyctl": True}],
                      "operating_system": [{"template_file_id": "local:vztmpl/debian-12.tar.zst"}]}}}]
    probs = alvos.review_plan(ops_project, ch)
    assert len(probs) == 2 and "unprivileged = true" in probs[0] and "keyctl" in probs[1]
    ch[0]["change"]["after"]["unprivileged"] = True
    probs = alvos.review_plan(ops_project, ch)                     # sem privilégio, mas keyctl continua proibido para token
    assert len(probs) == 1 and "keyctl" in probs[0] and "só permite 'nesting'" in probs[0]
    ch[0]["change"]["after"]["features"] = [{"nesting": True, "keyctl": False}]
    assert alvos.review_plan(ops_project, ch) == []


def test_target_recipe_comes_from_the_skill_with_safety_net(ops_project):
    from leona_agent import skills
    skills.save({"titulo": "Proxmox: VM e container", "corpo": "use import_from e unprivileged = true", "novo": True})
    alvos.save(ops_project, PVE)
    p = P.load(ops_project)
    task = E.task_for(p, p["cards"][0], {})                         # novelo não tem a skill: a receita vem na tarefa
    assert "Receita do alvo (skill 'Proxmox: VM e container')" in task and "use import_from" in task
    a = agents.load_agent("novelo")
    agents.save_agent(agents.validate({**agents.to_dict(a), "skills": ["proxmox-vm-e-container"]}))
    task = E.task_for(P.load(ops_project), p["cards"][0], {})
    assert "Receita do alvo" not in task and "Proxmox: VM e container" in task   # tem a skill: vai como skill nativa, sem duplicar


def test_proxmox_review_checks_download_urls_exist(ops_project, monkeypatch):
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(alvos, "_url_status", lambda url: 404 if url.endswith(".qcow2") else 200)
    ch = [{"address": "proxmox_virtual_environment_download_file.img", "type": "proxmox_virtual_environment_download_file",
           "change": {"actions": ["create"], "after": {"url": "https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.qcow2"}}}]
    probs = alvos.review_plan(ops_project, ch)
    assert len(probs) == 1 and "404" in probs[0] and ".img" in probs[0]
    ch[0]["change"]["after"]["url"] = "https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
    assert alvos.review_plan(ops_project, ch) == []


def test_proxmox_review_flags_hostname_drift(ops_project):
    alvos.save(ops_project, PVE)
    ch = [{"address": "proxmox_virtual_environment_container.grafana", "type": "proxmox_virtual_environment_container",
           "change": {"actions": ["update"], "before": {"initialization": [{"hostname": "CT110"}]},
                      "after": {"unprivileged": True, "initialization": [{"hostname": None}]}}}]
    probs = alvos.review_plan(ops_project, ch)
    assert len(probs) == 1 and "CT110" in probs[0] and "hostname" in probs[0]
    ch[0]["change"]["after"]["initialization"] = [{"hostname": "grafana"}]
    assert alvos.review_plan(ops_project, ch) == []


def test_cat_gets_live_target_inventory_state_and_history(ops_project, monkeypatch):
    import json
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(alvos, "inventory", lambda slug, nome: {"maquinas": [{"vmid": 9002, "nome": "ubuntu-2404-cloud", "template": True}],
                                                                "arquivos": {"local": {"import": ["local:import/noble.qcow2"]}}})
    seen = {}

    def run(agent, wt, task, log):
        seen["files"] = sorted(p.name for p in (wt / ".leona").iterdir())
        seen["inv"] = json.loads((wt / ".leona" / "alvo-proxmox-casa.json").read_text())
        seen["task"] = task
        (wt / "infra").mkdir(exist_ok=True)
        (wt / "infra" / "main.tf").write_text("# vm\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    monkeypatch.setattr(iac, "_tofu", fake_tofu([]))
    v = E.start(ops_project, background=False)
    assert seen["files"] == ["alvo-proxmox-casa.json", "infra-estado.json"]
    assert seen["inv"]["maquinas"][0]["template"] is True and "CONSULTE a pasta .leona/" in seen["task"]
    assert all(".leona" not in f["arquivo"] for f in v["cards"]["C1"]["arquivos"])     # nunca entra no commit
    E._set(ops_project, "C1", historico=[{"tentativa": 1, "status": "falhou", "feedback": "", "resultado": "filename: invalid filename"}])
    assert "invalid filename" in E.card_history(ops_project, "C1")


def test_proxmox_review_checks_download_extension(ops_project):
    alvos.save(ops_project, PVE)
    ch = [{"address": "proxmox_download_file.img", "type": "proxmox_download_file",
           "change": {"actions": ["create"], "after": {"content_type": "import", "file_name": "noble-server-cloudimg-amd64.img"}}}]
    probs = alvos.review_plan(ops_project, ch)
    assert len(probs) == 1 and ".qcow2" in probs[0]
    ch[0]["change"]["after"]["file_name"] = "noble.qcow2"
    assert alvos.review_plan(ops_project, ch) == []


def test_check_code_refuses_pagers_in_remote_exec(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    base = 'resource "x" "y" {{\n  provisioner "remote-exec" {{\n    inline = [\n      "{cmd}"\n    ]\n    connection {{\n      type = "ssh"\n    }}\n  }}\n}}\n'
    (w / "main.tf").write_text(base.format(cmd="systemctl status python-api"))
    assert "paginador" in iac.check_code(w)
    (w / "main.tf").write_text(base.format(cmd="systemctl --no-pager status python-api"))
    assert iac.check_code(w) is None
    (w / "main.tf").write_text(base.format(cmd="journalctl -u app -n 20"))
    assert "journalctl" in iac.check_code(w)
    (w / "main.tf").write_text(base.format(cmd="systemctl enable --now python-api"))
    assert iac.check_code(w) is None


def test_outcome_scores_are_recorded(ops_project, monkeypatch):
    from leona_agent import telemetria
    got = []
    monkeypatch.setattr(telemetria, "pontuar", lambda trace, nome, valor, **k: got.append((nome, valor)))
    alvos.save(ops_project, PVE)
    monkeypatch.setattr(iac, "_tofu", fake_tofu([]))

    def run(agent, repo, task, log):
        (repo / "infra").mkdir(exist_ok=True)
        (repo / "infra" / "main.tf").write_text("# vm\n")
        return True, "ok"
    monkeypatch.setattr(E, "run_card", run)
    E.start(ops_project, background=False)
    names = dict(got)
    assert names["status_ao_terminar"] == "revisar" and names["tentativa"] == 1 and names["plano_ok"] is True
    E.approve(ops_project, "C1")
    names = dict(got)
    assert names["apply_ok"] is True and names["aprovado"] is True and names["aprovado_de_primeira"] is True
    assert names["tentativas_ate_aprovar"] == 1
