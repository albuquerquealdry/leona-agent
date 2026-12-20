"""Rodar local: sobe o app de um card para o dono validar no navegador antes de aprovar.

O código roda numa CÓPIA da branch do card (git archive em dados/apps/<slug>-<card>), nunca no repo do projeto,
dentro de um container: sem capacidades, sem root, teto de memória/processos, só a porta publicada em 127.0.0.1.
Ele precisa de internet para instalar dependências (npm/pip), por isso fica na rede bridge padrão; não monta nada
além da cópia. Um app por projeto: subir de novo derruba o anterior.
"""
import json
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import openhands
from .config import DATA_DIR

LABEL = "leona.app=1"
WAIT = 240          # instalar dependências do npm pode levar um tempo
STARTING: dict[str, str] = {}   # slug -> card enquanto instala/sobe (a porta já existe, mas ainda não responde)


def _name(slug: str) -> str:
    return f"leona-app-{slug}"[:60]


def _free_port() -> int:
    for port in range(8900, 9000):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("nenhuma porta livre entre 8900 e 8999")


def plan(folder: Path) -> tuple[str, int, str]:
    """Descobre como rodar o app: (comando dentro do container, porta interna, descrição)."""
    pkg = folder / "package.json"
    if pkg.exists():
        data = json.loads(pkg.read_text() or "{}")
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        scripts = data.get("scripts", {})
        install = "npm install --no-audit --no-fund --loglevel=error"
        if "next" in deps:
            return f"{install} && npx next dev -H 0.0.0.0 -p 3000", 3000, "Next.js (next dev)"
        if "vite" in deps:
            return f"{install} && npx vite --host 0.0.0.0 --port 3000", 3000, "Vite"
        if "start" in scripts or "dev" in scripts:
            script = "dev" if "dev" in scripts else "start"
            return f"{install} && HOST=0.0.0.0 PORT=3000 npm run {script}", 3000, f"npm run {script}"
    py = [p for p in ("main.py", "app/main.py", "app.py", "src/main.py", "backend/main.py", "backend/app/main.py", "api/main.py",
                      "server/main.py", "backend/app.py") if (folder / p).exists()]
    if py:
        reqs = [r for r in ("requirements.txt", f"{Path(py[0]).parent}/requirements.txt") if (folder / r).exists()]
        req = f"pip install -q -r {reqs[0]}" if reqs else "pip install -q fastapi uvicorn sqlalchemy"
        venv = "python -m venv /tmp/v && . /tmp/v/bin/activate"
        src = (folder / py[0]).read_text(errors="replace")
        module = py[0][:-3].replace("/", ".")
        if "FastAPI(" in src:
            return f"{venv} && {req} && pip install -q uvicorn && uvicorn {module}:app --host 0.0.0.0 --port 8000", 8000, f"FastAPI ({py[0]})"
        if "Flask(" in src:
            return f"{venv} && {req} && FLASK_APP={py[0]} flask run --host 0.0.0.0 --port 8000", 8000, f"Flask ({py[0]})"
    for index in ("index.html", "static/index.html", "public/index.html", "web/index.html"):
        if (folder / index).exists():
            root = str(Path(index).parent)
            return f"cd {root} && python -m http.server 8000 --bind 0.0.0.0", 8000, f"site estático ({index})"
    raise ValueError("não descobri como rodar este projeto (sem package.json, main.py/app.py com FastAPI/Flask ou index.html)")


def _export(repo: Path, ref: str, dest: Path) -> None:
    subprocess.run(["rm", "-rf", str(dest)], check=True)
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-C", str(repo), "archive", ref], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)


def _wait(url: str, name: str, seconds: int) -> tuple[bool, str]:
    end, last = time.time() + seconds, "sem resposta"
    while time.time() < end:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", name], capture_output=True, text=True)
        if r.stdout.strip() != "true":
            return False, "o app parou logo depois de subir"
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                return True, f"respondeu {resp.status}"
        except urllib.error.HTTPError as e:
            return True, f"respondeu {e.code}"     # está de pé, só a rota / não é 200
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
        time.sleep(2)
    return False, f"não respondeu em {seconds}s ({last})"


def logs(slug: str, lines: int = 40) -> str:
    r = subprocess.run(["docker", "logs", "--tail", str(lines), _name(slug)], capture_output=True, text=True)
    return (r.stdout + r.stderr)[-4000:]


def up(slug: str, repo: Path, ref: str, card: str) -> dict:
    """Sobe o app do `ref` (branch do card ou main). Devolve {ok, url, como, detalhe}."""
    openhands.check()
    stop(slug)
    STARTING[slug] = card
    try:
        return _up(slug, repo, ref, card)
    finally:
        STARTING.pop(slug, None)


def _up(slug: str, repo: Path, ref: str, card: str) -> dict:
    folder = DATA_DIR / "apps" / f"{slug}-{card}"
    _export(repo, ref, folder)
    cmd, inner, how = plan(folder)
    port, name = _free_port(), _name(slug)
    r = subprocess.run([
        "docker", "run", "-d", "--name", name, "--init", "--label", LABEL, "--label", f"leona.project={slug}",
        "--label", f"leona.card={card}", "-p", f"127.0.0.1:{port}:{inner}",
        "-v", f"{folder.resolve()}:/app", "-w", "/app", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "2g", "--cpus", "1.5", "--pids-limit", "256", "--tmpfs", "/home/agente:rw,uid=1000,gid=1000,size=512m",
        "-e", "HOME=/home/agente", "-e", "npm_config_cache=/home/agente/.npm", "-e", "NEXT_TELEMETRY_DISABLED=1",
        openhands.IMAGE, "sh", "-c", cmd], capture_output=True, text=True)
    if r.returncode != 0:
        return {"ok": False, "url": None, "como": how, "detalhe": (r.stderr or r.stdout)[-600:]}
    url = f"http://localhost:{port}"
    ok, detail = _wait(f"http://127.0.0.1:{port}/", name, WAIT)
    if not ok:
        out = logs(slug)
        stop(slug)
        return {"ok": False, "url": None, "como": how, "detalhe": f"{detail}\n{out}"}
    return {"ok": True, "url": url, "como": how, "detalhe": detail, "card": card}


def status(slug: str) -> dict | None:
    r = subprocess.run(["docker", "ps", "--filter", f"name=^{_name(slug)}$", "--format", '{{.Label "leona.card"}}|{{.Ports}}'],
                       capture_output=True, text=True)
    line = r.stdout.strip()
    if slug in STARTING:
        return {"card": STARTING[slug], "url": None, "subindo": True}
    if not line:
        return None
    card, ports = line.split("|", 1)
    port = ports.split("127.0.0.1:")[-1].split("->")[0] if "127.0.0.1:" in ports else ""
    return {"card": card, "url": f"http://localhost:{port}" if port else None}


def stop(slug: str) -> None:
    subprocess.run(["docker", "rm", "-f", _name(slug)], capture_output=True)
