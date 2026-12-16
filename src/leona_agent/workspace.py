"""Worktree git isolado onde os agentes trabalham, com ferramentas restritas.

Segurança: o modelo nunca roda comandos livres. Ele só lê/escreve dentro do worktree e
dispara `pytest` pelo `run_tests`. O pytest roda sem as variáveis de ambiente do host
(nada de chaves de API visíveis para código escrito pelo modelo).
"""
import os
import subprocess
import sys
from pathlib import Path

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

    def diff(self) -> str:
        """Tudo que mudou em relação ao commit de partida (inclui arquivos novos)."""
        self._git(self.root, "add", "-N", ".")
        return self._git(self.root, "diff", "HEAD")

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

    def run_tests(self) -> tuple[bool, str]:
        cwd = self._safe(self.workdir)
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                               cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return False, "ERRO: testes passaram de 120s e foram interrompidos"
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
