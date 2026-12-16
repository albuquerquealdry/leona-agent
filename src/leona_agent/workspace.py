"""Worktree git isolado onde os agentes trabalham, com ferramentas restritas.

Segurança: o modelo nunca roda comandos livres. Ele só lê/escreve dentro do worktree e
dispara `pytest` pelo `run_tests`. O pytest roda sem as variáveis de ambiente do host
(nada de chaves de API visíveis para código escrito pelo modelo).
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import RUNS_DIR

HIDDEN_DIRS = {"evals"}   # testes escondidos das avaliações: o agente não pode ler
MAX_FILE_CHARS = 30_000
MAX_OUTPUT_CHARS = 4_000


class Workspace:
    def __init__(self, repo: Path, run_id: str, workdir: str = ".", base: Path | None = None):
        self.repo = repo.resolve()
        self.run_id = run_id
        self.branch = f"leona/{run_id}"
        self.root = (base or self.repo / "runs" / run_id) / "worktree"
        self.workdir = workdir

    # --- ciclo de vida ---
    def create(self) -> None:
        self.root.parent.mkdir(parents=True, exist_ok=True)
        self._git(self.repo, "worktree", "add", "-b", self.branch, str(self.root), "HEAD")

    def commit(self, message: str) -> str:
        self._git(self.root, "add", "-A")
        status = self._git(self.root, "status", "--porcelain")
        if not status.strip():
            return ""
        self._git(self.root, "commit", "-m", message)
        return self._git(self.root, "rev-parse", "--short", "HEAD").strip()

    def _base(self) -> str:
        """Onde o trabalho deste job começou: o ponto em que a branch saiu da main. Assim o diff mostra TUDO que o job fez,
        mesmo depois de commits intermediários (senão uma rodada de ajuste sem mudança nova parece 'diff vazio')."""
        for main in ("main", "master"):
            try:
                return self._git(self.root, "merge-base", "HEAD", main).strip()
            except RuntimeError:
                continue
        return "HEAD"

    def diff(self) -> str:
        """Tudo que o job mudou em relação à base (inclui commits anteriores e arquivos novos)."""
        self._git(self.root, "add", "-N", ".")
        return self._git(self.root, "diff", self._base())

    # --- ferramentas do modelo ---
    def _safe(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError(f"caminho fora do worktree: {rel}")
        top = p.relative_to(self.root).parts[:1]
        if ".git" in p.relative_to(self.root).parts:
            raise ValueError("não é permitido acessar .git")
        if top and top[0] in HIDDEN_DIRS:
            raise ValueError(f"a pasta {top[0]} é reservada")
        return p

    def list_files(self, path: str = ".") -> str:
        base = self._safe(path)
        out = []
        for f in sorted(base.rglob("*")):
            rel = f.relative_to(self.root)
            if f.is_file() and not ({".git", "__pycache__", ".pytest_cache", ".venv", "runs"} | HIDDEN_DIRS) & set(rel.parts):
                out.append(str(rel))
        return "\n".join(out[:300]) or "(vazio)"

    def read_file(self, path: str) -> str:
        p = self._safe(path)
        if not p.is_file():
            return f"ERRO: {path} não existe"
        return p.read_text(errors="replace")[:MAX_FILE_CHARS]

    def write_file(self, path: str, content: str) -> str:
        p = self._safe(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return f"ok: {path} ({len(content)} caracteres)"

    def _test_python(self, cwd: Path) -> str:
        """Python que roda os testes. Com requirements.txt, um venv próprio (um por conjunto de dependências), para o app
        ter FastAPI, Flask etc. sem sujar a plataforma. Instala só wheels (sem rodar scripts de build de pacotes)."""
        req = cwd / "requirements.txt"
        if not req.exists() or not shutil.which("uv"):
            return sys.executable
        venv = RUNS_DIR / "venvs" / f"{self.repo.name}-{hashlib.sha256(req.read_bytes()).hexdigest()[:10]}"
        py = venv / "bin" / "python"
        if py.exists():
            return str(py)
        shutil.rmtree(venv, ignore_errors=True)   # sobra de uma tentativa anterior quebrada (ex: link para Python apagado)
        with tempfile.TemporaryDirectory(prefix="leona-uv-") as home:
            # HOME é descartável, mas o Python gerenciado pelo uv tem que ficar onde já está (senão o venv aponta para uma pasta apagada)
            env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "UV_CACHE_DIR": str(RUNS_DIR / "uv-cache"), "LANG": "C.UTF-8",
                   "UV_PYTHON_INSTALL_DIR": str(Path.home() / ".local" / "share" / "uv" / "python"), "UV_PYTHON_DOWNLOADS": "never"}
            steps = [["uv", "venv", "--python", "3.12", str(venv)],
                     ["uv", "pip", "install", "--python", str(py), "--only-binary", ":all:", "-r", str(req), "pytest"]]
            for cmd in steps:
                r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
                if r.returncode != 0:
                    shutil.rmtree(venv, ignore_errors=True)
                    raise RuntimeError(f"não consegui instalar as dependências de requirements.txt:\n{(r.stdout + r.stderr)[-1500:]}")
        return str(py)

    def run_tests(self) -> tuple[bool, str]:
        cwd = self._safe(self.workdir)
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        try:
            python = self._test_python(cwd)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            return False, f"ERRO ao preparar o ambiente de testes: {e}"
        try:
            r = subprocess.run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                               cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return False, "ERRO: testes passaram de 120s e foram interrompidos"
        except OSError as e:   # ex: o Python do venv sumiu
            return False, f"ERRO ao executar o pytest: {e}"
        out = (r.stdout + r.stderr)[-MAX_OUTPUT_CHARS:]
        return r.returncode == 0, out

    def call(self, name: str, args: dict) -> str:
        """Despacha uma chamada de ferramenta vinda do modelo; erros viram texto para o modelo corrigir."""
        try:
            if name == "list_files":
                return self.list_files(args.get("path", "."))
            if name == "read_file":
                return self.read_file(args["path"])
            if name == "write_file":
                return self.write_file(args["path"], args["content"])
            if name == "run_tests":
                ok, out = self.run_tests()
                return ("TESTES PASSARAM\n" if ok else "TESTES FALHARAM\n") + out
            return f"ERRO: ferramenta desconhecida {name}"
        except Exception as e:  # noqa: BLE001 - devolve o erro ao modelo
            return f"ERRO: {e}"

    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
        return r.stdout


TOOLS = [
    {"type": "function", "function": {
        "name": "list_files", "description": "Lista os arquivos do projeto.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "pasta, padrão '.'"}}}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Lê um arquivo de texto.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "Cria ou sobrescreve um arquivo com o conteúdo completo.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                       "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "run_tests", "description": "Roda a suíte de testes (pytest) do projeto e devolve o resultado.",
        "parameters": {"type": "object", "properties": {}}}},
]
