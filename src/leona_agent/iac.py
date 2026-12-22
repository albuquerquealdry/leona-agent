"""IaC do time de operações: plan na revisão, apply ao aprovar (OpenTofu, imagem leona-tofu).

- O código mora no repo do projeto, em infra/ (o OpenHands escreve; ele NUNCA recebe credencial).
- O leona exporta o infra/ da branch do card para dados/infra/<slug>/cards/<card>/ e roda o tofu num container:
  sem capabilities, sem root, só esse diretório + o state + o cache de providers montados.
- Credenciais dos alvos (alvos.env_for) vão por variável de ambiente pelo NOME (-e K), nunca na linha de comando.
- O state fica em dados/infra/<slug>/state/ (fora do git: tem segredo e IDs reais). Um apply por projeto por vez.
- Aprovar aplica EXATAMENTE o plano salvo na revisão (plan.bin); se a infra mudou desde então o apply recusa.
- Se o código tiver `output "leona_hosts"` (lista de {nome, endereco, usuario, porta?}), as máquinas criadas entram no
  inventário do projeto e o time já consegue entrar nelas por SSH.
"""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import re

from . import alvos
from .config import DATA_DIR

IMAGE = "leona-tofu:1.13.12"
TIMEOUT = 15 * 60
_locks: dict[str, threading.Lock] = {}


def _base(slug: str) -> Path:
    return DATA_DIR / "infra" / slug


def workdir(slug: str, card: str) -> Path:
    return _base(slug) / "cards" / card


def touches_iac(files: list[str]) -> bool:
    return any(f.startswith("infra/") and f.endswith((".tf", ".tofu", ".tfvars")) for f in files)


def _export(repo: Path, ref: str, dest: Path) -> None:
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-C", str(repo), "archive", ref, "infra"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest), "--strip-components", "1"], input=archive, check=True)
    # o state é do leona, não do código: sobrescreve qualquer backend que o gato tenha escrito
    (dest / "_leona_backend_override.tf").write_text('terraform {\n  backend "local" {\n    path = "/state/terraform.tfstate"\n  }\n}\n')


# O plan roda ANTES da revisão do dono: código que executa programa local no runner (com as credenciais no ambiente)
# fica proibido. Provisionar DENTRO da máquina nova (remote-exec por SSH) pode.
FORBIDDEN = [(r'data\s+"external"', 'data "external" (roda programa local)'), (r'"local-exec"', "provisioner local-exec"),
             (r'provider\s+"(external|local)"', "provider external/local"), (r"\bkubeconfig\b|~/\.ssh|/root/", "caminho local da máquina do leona")]


# remote-exec abre um terminal (PTY): comando que pagina ou é interativo espera uma tecla para sempre e trava o apply
def _line_problems(line: str) -> list[str]:
    out = []
    if re.search(r"\bsystemctl\b.*\b(status|show|cat|list-[a-z-]+)\b", line) and "--no-pager" not in line:
        out.append("systemctl sem --no-pager (abre o paginador)")
    if re.search(r"\bjournalctl\b", line) and "--no-pager" not in line:
        out.append("journalctl sem --no-pager (abre o paginador)")
    if re.search(r"(^|[\s;&|\"])(less|more|vim?|nano)(\s|\"|$)", line):
        out.append("comando interativo (less/more/vim/nano)")
    if re.search(r"(^|[\s;&|\"])top(\s|\"|$)", line) and not re.search(r"\btop\b.*\s-b", line):
        out.append("top sem -b")
    if re.search(r"(^|[\s;&|\"])watch\s", line):
        out.append("watch (não termina)")
    return out


def _remote_exec_problems(text: str) -> list[str]:
    out = []
    for block in re.findall(r'provisioner\s+"remote-exec"\s*\{(.*?)\n\s*connection\s*\{', text, re.S):
        for line in block.splitlines():
            out += _line_problems(line)
    return out


def check_code(work: Path) -> str | None:
    for tf in work.rglob("*.tf"):
        if tf.name.startswith("_leona_"):
            continue
        text = tf.read_text(errors="replace")
        for pat, why in FORBIDDEN:
            if re.search(pat, text):
                return f"{tf.relative_to(work)} usa {why}, que o leona não permite (o plan roda antes da sua revisão)"
        inter = _remote_exec_problems(text)
        if inter:
            return (f"{tf.relative_to(work)}: o remote-exec tem {', '.join(sorted(set(inter)))}. O remote-exec abre um terminal e "
                    "esse comando fica esperando uma tecla para sempre, travando o apply. Use --no-pager (systemctl, journalctl), "
                    "top -b -n1, e nada de less/more/vim/nano/watch.")
    return None


PLAN_TIMEOUT = 6 * 60      # init/plan: alvo que não responde não pode segurar a trava do state por 15 min


def _running_runners(slug: str) -> list[str]:
    r = subprocess.run(["docker", "ps", "-q", "--filter", "label=leona.iac=1", "--filter", f"label=leona.project={slug}"],
                       capture_output=True, text=True)
    return r.stdout.split()


def _clear_stale_lock(slug: str) -> None:
    """Runner morto deixa a trava do state para trás; sem runner deste projeto rodando, a trava é velha."""
    lock = _base(slug) / "state" / ".terraform.tfstate.lock.info"
    if lock.exists() and not _running_runners(slug):
        lock.unlink()


def _tofu(slug: str, work: Path, args: list[str], timeout: int | None = None) -> tuple[int, str]:
    import uuid
    timeout = timeout or (TIMEOUT if args and args[0] == "apply" else PLAN_TIMEOUT)
    name = f"leona-iac-{slug[:30]}-{uuid.uuid4().hex[:8]}"
    state, cache = _base(slug) / "state", DATA_DIR / "infra" / "_plugins"
    state.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    env = alvos.env_for(slug)
    argv = ["docker", "run", "--rm", "--init", "--name", name, "--label", "leona.iac=1", "--label", f"leona.project={slug}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "1g", "--pids-limit", "256", "--user", "1000:1000",
            "-v", f"{work.resolve()}:/work", "-v", f"{state.resolve()}:/state", "-v", f"{cache.resolve()}:/cache",
            "-e", "TF_PLUGIN_CACHE_DIR=/cache", "-e", "TF_IN_AUTOMATION=1", "-e", "HOME=/tmp", "-e", "TF_INPUT=0"]
    from . import ops
    if ops.KEY.exists():   # para provisionar a máquina nova por SSH (remote-exec), só leitura
        argv += ["-v", f"{ops.KEY.resolve()}:/keys/leona_ops:ro"]
    for k in env:
        argv += ["-e", k]
    proc_env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), **env}
    if os.environ.get("DOCKER_HOST"):
        proc_env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
    try:
        r = subprocess.run(argv + [IMAGE, *args], capture_output=True, text=True, timeout=timeout, env=proc_env)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)    # matar o cliente não para o container
        _clear_stale_lock(slug)
        return 124, f"o tofu passou de {timeout // 60} min e foi interrompido (o alvo não respondeu a tempo: ConnectTimeout)"
    return r.returncode, _scrub(r.stdout + r.stderr, env)


def _scrub(text: str, env: dict) -> str:
    """Nunca deixa segredo sair em log/tela, mesmo que o provider imprima."""
    for v in env.values():
        if v and len(v) > 6:
            text = text.replace(v, "***")
            if "=" in v:
                text = text.replace(v.split("=", 1)[1], "***")
    return text


def _summary(work: Path, slug: str) -> tuple[dict, list]:
    """(ações por tipo, resource_changes do plano em JSON)."""
    code, out = _tofu(slug, work, ["show", "-json", "plan.bin"], timeout=120)
    acts, changes = {"criar": [], "mudar": [], "destruir": [], "recriar": []}, []
    if code == 0:
        try:
            changes = json.loads(out[out.index("{"):]).get("resource_changes", [])
            for rc in changes:
                a = rc["change"]["actions"]
                key = ("recriar" if "delete" in a and "create" in a else "criar" if a == ["create"] else
                       "destruir" if a == ["delete"] else "mudar" if a == ["update"] else None)
                if key:
                    acts[key].append(rc["address"])
        except (ValueError, KeyError):
            pass
    return acts, changes


def plan(slug: str, repo: Path, ref: str, card: str) -> dict:
    """Roda init + plan e guarda o plan.bin. Devolve {ok, texto, mudancas, destroi}."""
    work = workdir(slug, card)
    with _locks.setdefault(slug, threading.Lock()):
        _clear_stale_lock(slug)
        _export(repo, ref, work)
        bad = check_code(work)
        if bad:
            return {"ok": False, "texto": f"recusei rodar o plan: {bad}", "mudancas": {}, "destroi": False}
        code, out = _tofu(slug, work, ["init", "-input=false", "-no-color"])
        if code != 0:
            return {"ok": False, "texto": "tofu init falhou:\n" + out[-6000:], "mudancas": {}, "destroi": False}
        code, out = _tofu(slug, work, ["plan", "-input=false", "-no-color", "-out=plan.bin", "-detailed-exitcode"])
        if code not in (0, 2):
            return {"ok": False, "texto": "tofu plan falhou:\n" + out[-6000:], "mudancas": {}, "destroi": False}
        acts, changes = _summary(work, slug)
        problems = alvos.review_plan(slug, changes)   # ex: template que não existe no Proxmox (o plan não pega, o apply falharia)
        if problems:
            return {"ok": False, "texto": "o plano passou no OpenTofu, mas não vai funcionar no alvo:\n- " + "\n- ".join(problems),
                    "mudancas": acts, "destroi": False}
        _, shown = _tofu(slug, work, ["show", "-no-color", "plan.bin"], timeout=120)
    return {"ok": True, "texto": shown[-20000:] if code == 2 else "Nenhuma mudança: a infraestrutura já está como o código descreve.",
            "mudancas": acts, "destroi": bool(acts["destruir"] or acts["recriar"]), "sem_mudanca": code == 0}


def apply(slug: str, card: str) -> dict:
    """Aplica o plano salvo. Devolve {ok, texto, hosts}."""
    work = workdir(slug, card)
    if not (work / "plan.bin").exists():
        raise ValueError("não há plano salvo para este card; peça para o gato refazer")
    with _locks.setdefault(slug, threading.Lock()):
        _clear_stale_lock(slug)
        code, out = _tofu(slug, work, ["apply", "-input=false", "-no-color", "-auto-approve", "plan.bin"])
        if code != 0:
            return {"ok": False, "texto": out[-8000:], "hosts": []}
        _, outputs = _tofu(slug, work, ["output", "-json"], timeout=120)
    hosts = []
    try:
        data = json.loads(outputs[outputs.index("{"):])
        hosts = (data.get("leona_hosts") or {}).get("value") or []
    except (ValueError, KeyError):
        pass
    return {"ok": True, "texto": out[-8000:], "hosts": hosts if isinstance(hosts, list) else []}


def task_section(slug: str, agent_pub_key: str | None, agent_skills: list | None = None) -> str:
    """O que o gato de operações precisa saber para escrever IaC neste projeto."""
    provs = alvos.providers_for(slug)
    req = "\n".join(f'    {name} = {{\n      source  = "{src}"\n      version = "{ver}"\n    }}' for name, (src, ver) in provs.items())
    out = ["## Infraestrutura como código (OpenTofu)",
           "Mudança de infraestrutura (criar container/VM, rede, disco) é feita SÓ com código OpenTofu na pasta infra/ do repo.",
           "ANTES DE ESCREVER, CONSULTE a pasta .leona/ (o leona gerou agora, direto do alvo):\n"
           "- .leona/alvo-<nome>.json: storages e o que cada um aceita, arquivos que JÁ existem (imagens, templates), redes,\n"
           "  máquinas existentes (vmid, nome, IP, se é template) e as regras da API. Use os nomes e ids que estão lá; não invente.\n"
           "- .leona/infra-estado.json: o que este projeto já criou (não recrie nem apague sem querer).\n"
           "- .leona/historico.md: tentativas anteriores deste card e os erros delas.",
           "Alvos que o dono cadastrou:\n" + alvos.context_for(slug),
           "Regras:\n"
           f"- Declare os providers assim (versão fixa):\n  terraform {{\n  required_providers {{\n{req}\n  }}\n  }}\n"
           "- NÃO coloque credencial, endpoint nem token no código: os providers leem do ambiente quando o leona roda.\n"
           "  Pode declarar o provider vazio (ex: provider \"proxmox\" {}).\n"
           "- NÃO declare backend (o leona guarda o state) e NÃO rode tofu/terraform: você não tem acesso à infraestrutura;\n"
           "  quando você terminar, o leona roda o plan e mostra ao dono, que aprova antes de aplicar.\n"
           "- Mantenha o que já existe em infra/: o código descreve a infraestrutura inteira do projeto; apagar um recurso\n"
           "  do código destrói ele de verdade.\n"
           "- Para cada máquina/container que dá para acessar por SSH, exponha no output leona_hosts:\n"
           "  output \"leona_hosts\" { value = [{ nome = \"ct-app\", endereco = \"10.0.0.61\", usuario = \"root\" }] }\n"
           "  (endereço sem máscara; assim o time já entra nela depois de criada).\n"
           "- IP fixo dentro da faixa que o dono indicou nas notas do alvo e um vmid livre (a lista vem acima).\n"
           "- Use só argumentos que existem no provider na versão fixada; a receita de cada tipo de alvo está na skill dele.\n"           "- Para preparar a máquina nova (ex: instalar Docker numa VM/CT Ubuntu), use provisioner \"remote-exec\" com\n"
           "  connection { type = \"ssh\", host = <ip>, user = <usuario>, private_key = file(\"/keys/leona_ops\") }.\n"
           "  Proibido: local-exec, data \"external\" e providers external/local (o leona recusa o plano)."]
    from . import skills
    for sid in alvos.skills_for(slug):      # rede de segurança: gato sem a skill do alvo recebe a receita aqui mesmo
        if sid not in (agent_skills or []):
            try:
                sk = skills.load(sid)
                out.append(f"\n## Receita do alvo (skill '{sk['titulo']}')\n{sk['corpo']}")
            except (FileNotFoundError, ValueError):
                pass
    if agent_pub_key:
        out.append(f"- Coloque esta chave pública do leona no acesso da máquina (ex: initialization.user_account.keys no container "
                   f"Proxmox), para o time entrar por SSH depois:\n  {agent_pub_key}")
    return "\n".join(out)


def drop(slug: str, card: str) -> None:
    shutil.rmtree(workdir(slug, card), ignore_errors=True)


KEEP = ("vm_id", "node_name", "name", "hostname", "address", "gateway", "template_file_id", "file_name", "content_type",
        "datastore_id", "url", "unprivileged", "started", "bridge", "size", "dedicated", "cores", "import_from", "id")


def state_summary(slug: str) -> dict:
    """Recursos que o state diz que existem, com os atributos úteis (sem segredo): o gato sabe o que já criou."""
    f = _base(slug) / "state" / "terraform.tfstate"
    if not f.exists():
        return {"recursos": []}
    data = json.loads(f.read_text())

    def pick(v, depth=0):
        if isinstance(v, dict):
            return {k: pick(x, depth + 1) for k, x in v.items() if (k in KEEP or isinstance(x, (dict, list))) and depth < 12}
        if isinstance(v, list):
            return [pick(x, depth + 1) for x in v][:10]
        return v

    out = []
    for r in data.get("resources", []):
        for i in r.get("instances", []):
            attrs = pick(i.get("attributes") or {})
            attrs = {k: v for k, v in attrs.items() if v not in ({}, [], None)}
            out.append({"recurso": f"{r['type']}.{r['name']}", "status": i.get("status", "ok"), "atributos": attrs})
    return {"recursos": out}
