"""Sandbox local: constrói a imagem do projeto e sobe o app num container preso a 127.0.0.1, com limites.

O container roda o que o agente escreveu, então fica sem capacidades extras, sem privilégio, com teto de memória,
CPU e processos, e só publica a porta do projeto no localhost. Não monta nenhuma pasta da sua máquina.
"""
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

MIN_FREE_BYTES = 1_000_000_000   # recusa construir imagem com menos de 1 GB livre
APP_PORT = 8000


def container_name(project: str) -> str:
    return f"leona-{project}"


def _docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def free_space(path: str = "/") -> int:
    return shutil.disk_usage(path).free


def status(project: str, port: int) -> dict:
    try:
        r = _docker("inspect", "-f", "{{.State.Running}}", container_name(project), timeout=15)
    except Exception:  # noqa: BLE001 - docker fora do ar
        return {"running": False, "url": None, "docker": False}
    running = r.returncode == 0 and r.stdout.strip() == "true"
    return {"running": running, "url": f"http://localhost:{port}" if running else None, "docker": True}


def stop(project: str) -> None:
    _docker("rm", "-f", container_name(project), timeout=60)


def _wait_http(url: str, seconds: int) -> tuple[bool, str]:
    end, last = time.time() + seconds, "sem resposta"
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                return (resp.status == 200), f"GET / respondeu {resp.status}"
        except urllib.error.HTTPError as e:
            last = f"GET / respondeu {e.code}"
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}"
        time.sleep(2)
    return False, last


def up(project: str, worktree: Path, port: int, run_id: str, *, wait: int = 60) -> tuple[bool, str, str | None]:
    """Devolve (ok, log, url). O log vai de volta ao Coder quando falha."""
    if not (worktree / "Dockerfile").exists():
        return False, "Não existe Dockerfile na raiz do projeto. Crie um que rode o app escutando em 0.0.0.0:8000.", None
    if free_space() < MIN_FREE_BYTES:
        return False, f"Disco com menos de 1 GB livre ({free_space() // 1_000_000} MB). O sandbox não constrói imagens assim.", None
    image = f"{container_name(project)}:{run_id}"
    try:
        b = _docker("build", "-t", image, str(worktree), timeout=900)
    except subprocess.TimeoutExpired:
        return False, "docker build passou de 15 minutos", None
    if b.returncode != 0:
        return False, "docker build falhou:\n" + (b.stdout + b.stderr)[-2500:], None
    stop(project)
    r = _docker("run", "-d", "--name", container_name(project), "-p", f"127.0.0.1:{port}:{APP_PORT}", "--memory", "512m", "--cpus", "1",
                "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--restart", "no", image, timeout=120)
    if r.returncode != 0:
        return False, "docker run falhou:\n" + (r.stdout + r.stderr)[-1500:], None
    url = f"http://localhost:{port}"
    ok, why = _wait_http(f"http://127.0.0.1:{port}/", wait)
    if not ok:
        logs = _docker("logs", "--tail", "40", container_name(project), timeout=30)
        stop(project)
        return False, f"o app não respondeu 200 em {wait}s ({why}). Logs do container:\n{(logs.stdout + logs.stderr)[-2000:]}", None
    # tira imagens antigas do mesmo projeto (disco é caro)
    old = _docker("images", "--format", "{{.Repository}}:{{.Tag}}", container_name(project), timeout=30).stdout.split()
    for img in old:
        if img != image:
            _docker("rmi", "-f", img, timeout=60)
    return True, f"app no ar em {url} ({why})", url
