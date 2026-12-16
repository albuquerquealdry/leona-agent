"""Harnesses externos (OpenHands etc.) como passo do fluxo, com comandos de uma lista fixa (harnesses.yaml)."""
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .agents import Agent
from .config import GATEWAY_KEY, GATEWAY_URL, ROOT
from .keys import key_for

HARNESS_FILE = ROOT / "harnesses.yaml"
MAX_OUTPUT = 4000


class HarnessUnavailable(RuntimeError):
    pass


@dataclass
class Spec:
    name: str
    argv: list[str]
    env: dict[str, str]
    timeout: int
    fail_patterns: tuple = ()
    docker: dict = field(default_factory=dict)   # vazio = roda no host; preenchido = roda num container isolado
    agent: str = ""                              # quem está usando (vira etiqueta do container: o escritório mostra o computador de cada gato)


def load_harnesses() -> dict[str, dict]:
    return yaml.safe_load(HARNESS_FILE.read_text()) or {} if HARNESS_FILE.exists() else {}


def resolve(name: str, agent: Agent, task: str, *, gateway_url: str = GATEWAY_URL, table: dict | None = None) -> Spec:
    table = load_harnesses() if table is None else table
    if name not in table:
        raise HarnessUnavailable(f"harness {name!r} não está em harnesses.yaml (disponíveis: {', '.join(table) or 'nenhum'})")
    h = table[name]
    values = {"task": task, "model": agent.model, "gateway_url": gateway_url, "agent_key": key_for(agent.name) or GATEWAY_KEY}
    argv = [part.format(**values) for part in h["command"]]
    docker = dict(h.get("docker") or {})
    if docker:
        if not docker.get("image"):
            raise HarnessUnavailable(f"harness {name!r}: falta docker.image em harnesses.yaml")
        if shutil.which("docker") is None:
            raise HarnessUnavailable("docker não está instalado ou não está no PATH")
        if not image_exists(docker["image"]):
            raise HarnessUnavailable(f"imagem {docker['image']} não existe. Construa com: {h.get('install_hint', 'veja harnesses.yaml')}")
    else:
        exe = shutil.which(argv[0])
        if exe is None:
            raise HarnessUnavailable(f"{argv[0]} não está instalado. Instale com: {h.get('install_hint', 'veja a documentação')}")
        argv[0] = exe
    env = {k: str(v).format(**values) for k, v in (h.get("env") or {}).items()}
    return Spec(name, argv, env, int(h.get("timeout", 600)), tuple(h.get("fail_patterns") or ()), docker, agent.name)


def cleanup_orphans() -> int:
    """Derruba containers de harness que sobraram (o worker caiu ou foi reiniciado no meio de uma tarefa)."""
    if shutil.which("docker") is None:
        return 0
    r = subprocess.run(["docker", "ps", "-aq", "--filter", "label=leona.harness=1"], capture_output=True, text=True)
    ids = r.stdout.split() if r.returncode == 0 else []
    if ids:
        subprocess.run(["docker", "rm", "-f", *ids], capture_output=True)
    return len(ids)


def image_exists(image: str) -> bool:
    r = subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True)
    return r.returncode == 0


def docker_argv(spec: Spec, cwd: Path, name: str) -> list[str]:
    """Monta o `docker run`. Só o worktree entra no container; as variáveis vão por NOME (-e K), o valor vem do
    ambiente do processo, então a chave do gatinho não aparece na linha de comando (ps)."""
    d = spec.docker
    argv = ["docker", "run", "--rm", "--name", name, "--init", "--label", "leona.harness=1", "--label", f"leona.agent={spec.agent}",
            "--network", d.get("network", "leona-agentes"),
            "-v", f"{Path(cwd).resolve()}:/workspace", "-w", "/workspace",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", str(d.get("memory", "2g")), "--cpus", str(d.get("cpus", "2")),
            "--pids-limit", str(d.get("pids", 512)),
            "--tmpfs", f"/home/agente:rw,uid=1000,gid=1000,size={d.get('home_size', '512m')}"]
    for k in spec.env:
        argv += ["-e", k]
    return argv + [d["image"], *spec.argv]


def run(spec: Spec, cwd: Path, log_path: Path | None = None) -> tuple[int, str]:
    """Roda o harness no worktree. Ambiente mínimo e HOME descartável: nada do host (chaves, configs) é herdado.
    Com `docker`, roda num container na rede interna leona-agentes (só gateway e proxy de saída)."""
    if spec.docker:
        name = f"leona-h-{uuid.uuid4().hex[:10]}"
        # o cliente docker precisa do HOME real (contexto do Docker Desktop); o container não herda nada disso
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), **spec.env}
        if os.environ.get("DOCKER_HOST"):
            env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
        try:
            r = subprocess.run(docker_argv(spec, cwd, name), env=env, capture_output=True, text=True, timeout=spec.timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return 124, f"ERRO: {spec.name} passou de {spec.timeout}s e o container foi derrubado"
        return _check(spec, r.returncode, r.stdout + r.stderr, log_path)
    with tempfile.TemporaryDirectory(prefix="leona-home-") as home:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "LANG": "C.UTF-8", "TERM": "dumb", **spec.env}
        try:
            r = subprocess.run(spec.argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=spec.timeout)
        except subprocess.TimeoutExpired:
            return 124, f"ERRO: {spec.name} passou de {spec.timeout}s e foi interrompido"
    return _check(spec, r.returncode, r.stdout + r.stderr, log_path)


def _check(spec: Spec, code: int, full: str, log_path: Path | None = None) -> tuple[int, str]:
    for pat in spec.fail_patterns:   # falha silenciosa: saiu 0, mas a saída mostra que não funcionou
        m = re.search(pat, full, re.MULTILINE)
        if code == 0 and m:
            code = 1
            full += f"\nERRO detectado pelo leona (padrão {pat!r}): {full[max(0, m.start() - 40): m.end() + 260]}"
    if log_path is not None:   # saída inteira em disco (runs/<id>/harness-*.log): o resumo corta, o log não
        try:
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            Path(log_path).write_text(full)
        except OSError:
            pass
    fin = _finish_message(full)   # calculado na saída inteira: o corte abaixo pode pegar o evento pela metade
    return code, (f"[resumo] {fin}\n" if fin else "") + full[-MAX_OUTPUT:]


def summary(out: str, limit: int = 1500) -> str:
    """O que o OpenHands disse ao terminar (FinishAction). Sem isso, o fim da saída."""
    if out.startswith("[resumo] "):
        return out.splitlines()[0][9:].strip()[:limit]
    return (_finish_message(out) or out[-limit:]).strip()[:limit]


def _finish_message(out: str) -> str | None:
    import json
    last = None
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        act = d.get("action") if isinstance(d.get("action"), dict) else {}
        if act.get("kind") == "FinishAction" and act.get("message"):
            last = str(act["message"])
    return last
