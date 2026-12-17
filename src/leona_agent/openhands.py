"""OpenHands num container isolado: é ele quem escreve o código de cada card.

Isolamento (infra/openhands + infra/docker-compose.yml):
- rede INTERNA `leona-agentes`: o container só alcança o gateway (`litellm`) e o proxy `egress`
  (allowlist em infra/egress/allowlist.txt: npm, PyPI, GitHub). Sem host, sem rede local.
- só o repositório do projeto é montado; sem capacidades, sem root, limites de memória/CPU/processos.
- a chave do gato vai por variável de ambiente pelo NOME (-e K): não aparece na linha de comando (ps).
"""
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

from .agents import Agent
from .config import GATEWAY_KEY
from .keys import key_for

IMAGE = os.environ.get("LEONA_OPENHANDS_IMAGE", "leona-openhands:1.16.0")
NETWORK = "leona-agentes"
TIMEOUT = int(os.environ.get("LEONA_OPENHANDS_TIMEOUT", "1500"))
LABEL = "leona.openhands=1"


class Unavailable(RuntimeError):
    pass


def check() -> None:
    if shutil.which("docker") is None:
        raise Unavailable("o Docker não está instalado ou não está no PATH")
    if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode != 0:
        raise Unavailable(f"a imagem {IMAGE} não existe. Construa com: scripts/build-openhands.sh")
    r = subprocess.run(["docker", "ps", "--filter", "name=litellm", "--filter", "name=egress", "--format", "{{.Names}}"],
                       capture_output=True, text=True)
    if "litellm" not in r.stdout or "egress" not in r.stdout:
        raise Unavailable("gateway ou proxy de saída fora do ar. Rode: cd infra && docker compose up -d litellm egress")


def env_for(agent: Agent) -> dict[str, str]:
    return {
        "LLM_MODEL": f"openai/{agent.model}", "LLM_BASE_URL": "http://litellm:4000/v1",
        "LLM_API_KEY": key_for(agent.name) or GATEWAY_KEY,
        "HTTP_PROXY": "http://egress:8888", "HTTPS_PROXY": "http://egress:8888", "NO_PROXY": "litellm",
        "npm_config_proxy": "http://egress:8888", "npm_config_https_proxy": "http://egress:8888",
        "OPENHANDS_SUPPRESS_BANNER": "1",
    }


def argv(repo: Path, name: str, agent: Agent, env: dict, task: str) -> list[str]:
    out = ["docker", "run", "--rm", "--name", name, "--init", "--label", LABEL, "--label", f"leona.agent={agent.name}",
           "--network", NETWORK, "-v", f"{Path(repo).resolve()}:/workspace", "-w", "/workspace",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--memory", "2g", "--cpus", "2", "--pids-limit", "512",
           "--tmpfs", "/home/agente:rw,uid=1000,gid=1000,size=512m"]
    for k in env:
        out += ["-e", k]
    return out + [IMAGE, "openhands", "--headless", "--json", "--override-with-envs", "--exit-without-confirmation", "-t", task]


def run(agent: Agent, repo: Path, task: str, log_path: Path) -> tuple[bool, str]:
    """Roda e espera. A saída vai direto para `log_path` (dá para acompanhar ao vivo). Devolve (ok, resumo)."""
    env = env_for(agent)
    name = f"leona-oh-{uuid.uuid4().hex[:10]}"
    proc_env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), **env}   # HOME real só para o cliente docker
    if os.environ.get("DOCKER_HOST"):
        proc_env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w") as log:
        try:
            code = subprocess.run(argv(repo, name, agent, env, task), env=proc_env, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return False, f"passou de {TIMEOUT // 60} minutos e foi interrompido"
    events = read_events(log_path)
    err = next((e for e in reversed(events) if e.get("kind") == "ConversationErrorEvent" or
                (e.get("source") == "environment" and str(e.get("code", "")).endswith("Error"))), None)
    if err:
        return False, explain_error(err)
    finish = finish_message(events)
    if code != 0 and not finish:
        return False, f"o OpenHands saiu com código {code}"
    return True, finish or "terminou sem mensagem final"


def explain_error(e: dict) -> str:
    detail = str(e.get("detail", ""))
    if "RateLimit" in str(e.get("code")) or "429" in detail:
        return "o provedor do modelo recusou por limite de uso (cota ou muitas chamadas). Tente mais tarde ou troque o modelo do gato."
    if "budget" in detail.lower():
        return "o gato estourou o teto de gasto do dia no gateway."
    return f"{e.get('code', 'erro')}: {detail[:300]}"


def read_events(log_path: Path) -> list[dict]:
    out = []
    try:
        lines = Path(log_path).read_text(errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def finish_message(events: list[dict]) -> str:
    for e in reversed(events):
        a = e.get("action") if isinstance(e.get("action"), dict) else {}
        if a.get("kind") == "FinishAction" and a.get("message"):
            return str(a["message"])
    return ""


def activity(log_path: Path, limit: int = 8) -> list[str]:
    """As últimas ações em uma linha cada (o que o painel mostra enquanto o card está sendo feito)."""
    out = []
    for e in read_events(log_path):
        a = e.get("action") if isinstance(e.get("action"), dict) else None
        if not a:
            continue
        s = e.get("summary") or a.get("command") or a.get("kind")
        if a.get("kind") == "FinishAction":
            s = "terminou"
        out.append(str(s)[:140])
    return out[-limit:]


def cleanup_orphans() -> int:
    """Derruba containers que sobraram (o painel caiu no meio de um card)."""
    if shutil.which("docker") is None:
        return 0
    r = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={LABEL}"], capture_output=True, text=True)
    ids = r.stdout.split()
    if ids:
        subprocess.run(["docker", "rm", "-f", *ids], capture_output=True)
    return len(ids)
