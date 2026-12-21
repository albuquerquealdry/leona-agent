"""Time de OPERAÇÕES (SRE/redes): mexe nas máquinas que o dono ensinar, por SSH.

Regras combinadas com o dono:
- Onde estão as máquinas é por projeto (inventário em p["ambiente"]["hosts"]): LAN, Mac mini ou nuvem.
- Credencial: uma chave SSH só do leona (ed25519) em runs/ops/ (fora do git). O dono instala a pública nas VMs,
  de preferência num usuário dedicado. Nunca usamos as chaves, o agente SSH nem o ~/.ssh/config do dono (-F /dev/null).
- O gato roda comandos pela ferramenta rodar_comando, e cada comando é classificado:
    ler         status, logs, rede, disco: roda direto
    manutencao  reiniciar serviço, limpar log, recarregar: roda direto (o dono liberou)
    estrutural  instalar, criar usuário, mexer em /etc, abrir porta: NÃO roda; vira card de IaC
    perigoso    apagar recursivo, formatar, desligar, derrubar rede/ssh: só com OK explícito do dono no chat
- Tudo que roda (ou é recusado) vai para a auditoria em dados/ops/<slug>.jsonl.
"""
import json
import os
import re
import shlex
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import projetos
from .config import DATA_DIR, RUNS_DIR

OPS_DIR = RUNS_DIR / "ops"
KEY = OPS_DIR / "leona_ops_ed25519"
KNOWN = OPS_DIR / "known_hosts"
OPS_SPECIALTIES = ("sre", "redes")
TIMEOUT = 60
PENDING_TTL = 15 * 60

HOST_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ADDRESS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.:\-]{0,252}$")       # hostname, IPv4 ou IPv6; nunca começa com '-'
USER = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")

# ---------- chave ----------

def public_key() -> dict | None:
    pub = KEY.with_suffix(".pub")
    if not pub.exists():
        return None
    fp = subprocess.run(["ssh-keygen", "-lf", str(pub)], capture_output=True, text=True).stdout.split()
    return {"publica": pub.read_text().strip(), "fingerprint": fp[1] if len(fp) > 1 else ""}


def ensure_key() -> dict:
    if not KEY.exists():
        OPS_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(OPS_DIR, 0o700)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "leona-ops", "-f", str(KEY)], check=True)
        os.chmod(KEY, 0o600)
    return public_key()


# ---------- inventário (por projeto) ----------

def hosts(p: dict) -> list[dict]:
    from . import ambiente
    return ambiente.merged(p, "hosts")


def host_of(p: dict, name: str) -> dict:
    for h in hosts(p):
        if h["nome"] == name:
            return h
    known = ", ".join(h["nome"] for h in hosts(p)) or "nenhuma"
    raise ValueError(f"não conheço a máquina {name!r} neste projeto nem no ambiente geral (conheço: {known})")


def save_host(slug: str, body: dict) -> dict:
    name = str(body.get("nome", "")).strip().lower()
    addr = str(body.get("endereco", "")).strip()
    user = str(body.get("usuario", "")).strip()
    if not HOST_NAME.match(name):
        raise ValueError("nome da máquina: letras minúsculas, números e hífen (ex: vm-web)")
    if not ADDRESS.match(addr):
        raise ValueError("endereço inválido: use IP ou hostname (ex: 192.168.0.20 ou web.minhaempresa.com)")
    if not USER.match(user):
        raise ValueError("usuário inválido (ex: leona-ops)")
    try:
        port = int(body.get("porta") or 22)
    except (TypeError, ValueError):
        raise ValueError("porta precisa ser um número") from None
    if not 1 <= port <= 65535:
        raise ValueError("porta fora do intervalo 1-65535")
    host = {"nome": name, "endereco": addr, "porta": port, "usuario": user,
            "papel": str(body.get("papel", "")).strip()[:120], "notas": str(body.get("notas", "")).strip()[:2000]}
    from . import ambiente
    p = ambiente.ctx(slug)
    amb = p.setdefault("ambiente", {"hosts": []})
    amb["hosts"] = [h for h in ambiente.own(p, "hosts") if h["nome"] != name] + [host]
    ambiente.save_ctx(p)
    return host


def remove_host(slug: str, name: str) -> None:
    from . import ambiente
    p = ambiente.ctx(slug)
    if not any(h["nome"] == name for h in ambiente.own(p, "hosts")):
        host_of(p, name)
        raise ValueError(f"a máquina {name} é do ambiente geral; remova pela tela Ambiente")
    p["ambiente"]["hosts"] = [h for h in ambiente.own(p, "hosts") if h["nome"] != name]
    ambiente.save_ctx(p)


# ---------- política de comandos ----------

DANGER = [
    (r"\brm\s+(-\w*\s+)*(-\w*[rR]|--recursive)", "apagar recursivo"),
    (r"\b(mkfs|fdisk|parted|wipefs|sgdisk)\b", "mexer em disco/partição"),
    (r"\bdd\s+.*\bof=", "dd gravando em destino"),
    (r"\b(shutdown|reboot|poweroff|halt)\b|\binit\s+[06]\b|systemctl\s+(reboot|poweroff|halt)", "desligar/reiniciar a máquina"),
    (r"\b(iptables|ip6tables)\s+(-\w*\s+)*(-F|--flush|-X|-P\s+\w+\s+DROP)", "limpar/fechar o firewall"),
    (r"\bnft\s+flush\b|\bufw\s+(disable|reset)\b", "limpar/desligar o firewall"),
    (r"systemctl\s+(stop|disable|mask|restart)\s+(ssh|sshd|networking|network|NetworkManager|systemd-networkd)\b",
     "derrubar SSH/rede (eu perderia o acesso)"),
    (r"\bip\s+(link\s+set\s+\S+\s+down|addr\s+(del|flush)|route\s+(del|flush))|\bifdown\b", "derrubar interface/rota"),
    (r"\b(userdel|deluser|passwd|chpasswd|usermod)\b", "mexer em usuário/senha"),
    (r"\b(chmod|chown)\s+(-\w*\s+)*-\w*R", "permissão recursiva"),
    (r">\s*/dev/(sd|nvme|vd|xvd|disk)", "gravar direto no disco"),
    (r"(curl|wget)[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b", "baixar e executar script"),
    (r"\bcrontab\s+-r\b", "apagar crontab"),
    (r"\b(truncate|shred)\b", "truncar/destruir arquivo"),
    (r"docker\s+(system|volume|image)\s+prune|docker\s+volume\s+rm", "apagar dados do docker"),
    (r"\$\(|`", "substituição de comando (não dá para saber o que roda)"),
    (r":\(\)\s*\{", "fork bomb"),
]
STRUCTURAL = [
    (r"\b(apt|apt-get|aptitude|yum|dnf|zypper|pacman|apk|snap|brew)\s+(-\w+\s+)*(install|remove|purge|add|del|upgrade|dist-upgrade)\b", "instalar/remover pacote"),
    (r"\b(pip3?|npm|gem|cargo)\s+(install|i)\b", "instalar pacote"),
    (r"\b(useradd|adduser|groupadd|addgroup)\b", "criar usuário/grupo"),
    (r"(>>?|\btee\b(\s+-a)?)\s*/(etc|usr|opt|lib|boot)/", "escrever arquivo de sistema"),
    (r"\bsed\s+(-\w*\s+)*-i.*\s/(etc|usr|opt|lib)/", "editar arquivo de sistema"),
    (r"\b(cp|mv|ln|install)\b.*\s/(etc|usr|opt|lib|boot)/", "colocar arquivo em pasta de sistema"),
    (r"systemctl\s+(enable|disable|mask|unmask|edit)\b", "mudar o que liga no boot"),
    (r"\bufw\s+(allow|deny|limit|delete)\b|\b(iptables|ip6tables)\s+(-\w*\s+)*-[AIDR]\b|\bfirewall-cmd\b.*--(add|remove)", "abrir/fechar porta"),
    (r"\b(terraform|tofu|pulumi|ansible-playbook|helm)\b", "ferramenta de IaC (vai pelo card)"),
    (r"\bdocker\s+(run|create|compose\s+up)\b|\bkubectl\s+(apply|create|delete|patch|edit)\b", "criar/alterar serviço"),
    (r"\b(hostnamectl\s+set|timedatectl\s+set|localectl\s+set)", "mudar configuração do sistema"),
    (r"\bcrontab\s+(-e|\S+\.cron|-\s*$)", "mudar crontab"),
    (r"\b(mount|umount)\s+\S", "montar/desmontar disco"),
]
READ = {
    "ls", "cat", "head", "tail", "grep", "egrep", "zgrep", "awk", "sed", "sort", "uniq", "wc", "cut", "tr", "column",
    "find", "df", "du", "free", "uptime", "top", "htop", "ps", "pgrep", "pstree", "ss", "netstat", "ip", "ping",
    "traceroute", "tracepath", "mtr", "dig", "nslookup", "host", "curl", "wget", "systemctl", "journalctl", "docker",
    "uname", "hostname", "whoami", "id", "date", "lsblk", "blkid", "stat", "file", "which", "lsof", "dmesg", "nproc",
    "lscpu", "lsmem", "timedatectl", "hostnamectl", "resolvectl", "nmcli", "echo", "true", "test", "vmstat", "iostat",
    "sar", "last", "w", "who", "getent", "openssl", "nc", "arp", "route", "iptables", "nft", "ufw", "kubectl", "crontab",
    "tree", "less", "zcat", "md5sum", "sha256sum", "sysctl", "mount", "findmnt", "lsmod", "lspci",
    "lsusb", "sensors", "ethtool", "tcpdump", "conntrack", "apt", "dpkg", "rpm", "apt-cache", "uptime", "cd", "pwd",
}
READ_ONLY_ARGS = {   # comandos que só leem com certos argumentos
    "systemctl": r"^(status|is-active|is-enabled|is-failed|list-units|list-unit-files|list-timers|list-sockets|cat|show|--failed)\b",
    "docker": r"^(ps|logs|inspect|stats|images|top|port|version|info|network\s+(ls|inspect)|volume\s+(ls|inspect)|compose\s+(ps|logs|config))\b",
    "kubectl": r"^(get|describe|logs|top|version|config\s+view|cluster-info)\b",
    "ip": r"^(-\w+\s+)*(a|addr|address|r|route|l|link|n|neigh|rule|-s|-br|-c)(\s+(show|list|ls))?(\s|$)(?!.*\b(add|del|set|flush|change|replace)\b)",
    "iptables": r"^(-\w*\s+)*(-L|-S|--list|-nvL|-vnL|-nL)\b", "nft": r"^list\b", "ufw": r"^status\b",
    "crontab": r"^-l\b", "journalctl": r"^(?!.*--(vacuum|rotate|flush))", "apt": r"^(list|show|policy|search)\b",
    "curl": r"^(?!.*(-X\s*(POST|PUT|DELETE|PATCH)|--data|\s-d\s|-T\s|--upload))", "wget": r"^(--spider|-q?S|-O\s*-)",
    "sed": r"^(?!.*\s-i)", "find": r"^(?!.*\s-(delete|exec|execdir|ok)\b)", "mount": r"^$", "sysctl": r"^(-a|-n|\w[\w.]*$)",
}
ORDER = {"ler": 0, "manutencao": 1, "estrutural": 2, "perigoso": 3}


def _segment_class(seg: str) -> tuple[str, str]:
    try:
        words = shlex.split(seg)
    except ValueError:
        return "perigoso", "comando com aspas quebradas"
    while words and (words[0] in ("sudo", "-n", "nice", "ionice", "time", "command") or re.match(r"^\w+=", words[0])
                     or (words[0] == "timeout" and len(words) > 1)):
        words = words[2:] if words[0] == "timeout" else words[1:]
    if not words:
        return "ler", ""
    cmd, rest = Path(words[0]).name, " ".join(words[1:])
    if cmd not in READ:
        return "manutencao", f"{cmd} muda o estado da máquina"
    rule = READ_ONLY_ARGS.get(cmd)
    if rule and not re.search(rule, rest):
        return "manutencao", f"{cmd} {rest.split(' ')[0] if rest else ''} muda o estado".strip()
    return "ler", ""


def classify(cmd: str) -> tuple[str, str]:
    """Devolve (classe, motivo). Sempre a classe mais severa entre as partes do comando."""
    cmd = (cmd or "").strip()
    if not cmd:
        return "perigoso", "comando vazio"
    if "\n" in cmd or "\r" in cmd:
        return "perigoso", "comando em várias linhas"
    for pat, why in DANGER:
        if re.search(pat, cmd):
            return "perigoso", why
    for pat, why in STRUCTURAL:
        if re.search(pat, cmd):
            return "estrutural", why
    worst, why = "ler", ""
    if re.search(r"(^|[^2&])>{1,2}\s*[^&\s]", cmd):
        worst, why = "manutencao", "grava em arquivo"
    for seg in re.split(r"\|\||&&|;|\|", cmd):
        c, w = _segment_class(seg.strip())
        if ORDER[c] > ORDER[worst]:
            worst, why = c, w
    return worst, why


# ---------- rodar ----------

def _ssh_argv(h: dict, cmd: str) -> list[str]:
    return ["ssh", "-F", "/dev/null", "-i", str(KEY), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
            "-o", f"UserKnownHostsFile={KNOWN}", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=8",
            "-o", "ServerAliveInterval=10", "-o", "LogLevel=ERROR", "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-T",
            "-p", str(h["porta"]), "-l", h["usuario"], "--", h["endereco"], cmd]


def run(h: dict, cmd: str, timeout: int = TIMEOUT) -> dict:
    if not KEY.exists():
        raise ValueError("o leona ainda não tem chave SSH: gere na tela Ambiente do projeto e instale nas máquinas")
    env = {k: v for k, v in os.environ.items() if k not in ("SSH_AUTH_SOCK", "SSH_AGENT_PID")}
    t = time.time()
    try:
        r = subprocess.run(_ssh_argv(h, cmd), capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
        code, out = r.returncode, (r.stdout + (("\n" + r.stderr) if r.stderr.strip() else ""))
    except subprocess.TimeoutExpired:
        code, out = 124, f"passou de {timeout}s e eu parei"
    if code == 255 and ("Permission denied" in out or "Connection" in out or "Could not resolve" in out or "timed out" in out):
        out += "\n(dica: confira endereço/porta/usuário e se a chave pública do leona está no authorized_keys)"
    return {"codigo": code, "saida": out[-6000:], "segundos": round(time.time() - t, 1)}


def audit(slug: str, **entry) -> None:
    path = DATA_DIR / "ops" / f"{slug}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"em": datetime.now().isoformat(timespec="seconds"), **entry}
    with path.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def history(slug: str, n: int = 100) -> list[dict]:
    path = DATA_DIR / "ops" / f"{slug}.jsonl"
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines()[-n:]]




def test_host(slug: str, name: str) -> dict:
    from . import ambiente
    h = host_of(ambiente.ctx(slug), name)
    r = run(h, "hostname; uptime; (. /etc/os-release 2>/dev/null && echo $PRETTY_NAME) || uname -sr", timeout=20)
    audit(slug, quem="dono", host=name, comando="(testar conexão)", classe="ler", codigo=r["codigo"], saida=r["saida"][:1500])
    return {"ok": r["codigo"] == 0, **r}


def execute(slug: str, agent_name: str, host_name: str, cmd: str, owner_ok: bool) -> str:
    """O que a ferramenta rodar_comando faz. Devolve o texto que volta para o gato."""
    from . import ambiente
    h = host_of(ambiente.ctx(slug), host_name)
    klass, why = classify(cmd)
    if klass == "estrutural":
        audit(slug, quem=agent_name, host=host_name, comando=cmd, classe=klass, recusado=why)
        return (f"RECUSADO: isso é mudança estrutural ({why}). Estrutural vai por IaC: use criar_card_iac (se o dono pediu "
                "essa mudança) em vez de rodar direto.")
    ok_item = None
    if klass == "perigoso":   # o pedido e a decisão ficam registrados (aprovacoes), não na memória do processo
        from . import aprovacoes
        chave = f"{host_name}::{cmd}"
        pend = aprovacoes.pendente(slug, "comando", chave, ttl=PENDING_TTL)
        if not (pend and owner_ok):
            aprovacoes.pedir(slug, "comando", chave, {"maquina": host_name, "comando": cmd, "motivo": why}, quem=agent_name)
            audit(slug, quem=agent_name, host=host_name, comando=cmd, classe=klass, pendente=why)
            return (f"PRECISA DO OK DO DONO: esse comando é perigoso ({why}). Pergunte ao dono, mostrando o comando exato "
                    f"e a máquina ({host_name}), se pode rodar. Só rode de novo depois que ele disser que sim.")
        ok_item = aprovacoes.decidir(slug, "comando", chave, True, quem="dono", motivo="OK no chat")
    r = run(h, cmd)
    if ok_item:
        from . import aprovacoes
        aprovacoes.consumir(ok_item)
    audit(slug, quem=agent_name, host=host_name, comando=cmd, classe=klass, codigo=r["codigo"], saida=r["saida"][:3000])
    return f"[{host_name}] $ {cmd}\n(saída {r['codigo']}, {r['segundos']}s)\n{r['saida'] or '(sem saída)'}"


# ---------- implantar (deploy) ----------

COMPOSE = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")


def deploy(slug: str, agent_name: str, host_name: str, owner_ok: bool) -> str:
    """Leva a main aprovada do projeto para ~/apps/<slug> na máquina e roda docker compose up -d --build.

    Só a main (o que o dono aprovou), nunca branch de card. Precisa do OK do dono para cada implantação (mesmo esquema
    dos comandos perigosos: pergunta, o dono diz sim, roda uma vez)."""
    from . import execucao
    p = projetos.load(slug)
    h = host_of(p, host_name)
    repo = execucao.repo_of(p)
    if not (repo / ".git").exists():
        raise ValueError("o projeto ainda não tem código")
    files = subprocess.run(["git", "-C", str(repo), "ls-tree", "--name-only", "main"], capture_output=True, text=True).stdout.split()
    compose = next((c for c in COMPOSE if c in files), None)
    if not compose:
        return ("ERRO: não há docker-compose.yml na main do projeto. Primeiro um card seu escreve Dockerfile(s) e "
                "docker-compose.yml (criar_card_iac ou peça ao líder), o dono aprova, e aí dá para implantar.")
    from . import aprovacoes
    cmd = f"implantar main em {host_name}"
    pend = aprovacoes.pendente(slug, "deploy", host_name, ttl=PENDING_TTL)
    if not (pend and owner_ok):
        aprovacoes.pedir(slug, "deploy", host_name, {"maquina": host_name, "endereco": h["endereco"]}, quem=agent_name)
        audit(slug, quem=agent_name, host=host_name, comando=cmd, classe="implantar", pendente="precisa do OK do dono")
        return (f"PRECISA DO OK DO DONO: vou levar a versão aprovada (main) para {host_name} ({h['endereco']}) em ~/apps/{slug} "
                f"e rodar docker compose up -d --build. Pergunte ao dono se pode; rode implantar de novo quando ele disser sim.")
    ok_item = aprovacoes.decidir(slug, "deploy", host_name, True, quem="dono", motivo="OK no chat")
    aprovacoes.consumir(ok_item)
    if not KEY.exists():
        raise ValueError("o leona ainda não tem chave SSH (gere na seção Ambiente)")
    archive = subprocess.run(["git", "-C", str(repo), "archive", "main"], capture_output=True, check=True).stdout
    env = {k: v for k, v in os.environ.items() if k not in ("SSH_AUTH_SOCK", "SSH_AGENT_PID")}
    dest = f"apps/{slug}"
    up = subprocess.run(_ssh_argv(h, f"mkdir -p ~/{dest} && tar -x -C ~/{dest}"), input=archive, capture_output=True, timeout=180, env=env)
    if up.returncode != 0:
        out = (up.stdout + up.stderr).decode(errors="replace")[-2000:]
        audit(slug, quem=agent_name, host=host_name, comando=cmd, classe="implantar", codigo=up.returncode, saida=out)
        return f"ERRO ao copiar o projeto para {host_name}: {out}"
    r = run(h, f"cd ~/{dest} && docker compose -f {compose} up -d --build 2>&1 | tail -40 && docker compose -f {compose} ps", timeout=900)
    audit(slug, quem=agent_name, host=host_name, comando=cmd, classe="implantar", codigo=r["codigo"], saida=r["saida"][:3000])
    status = "implantado" if r["codigo"] == 0 else "FALHOU"
    return f"[{host_name}] {status} (saída {r['codigo']}, {r['segundos']}s):\n{r['saida']}"
