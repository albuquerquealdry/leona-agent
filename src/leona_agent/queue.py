"""Fila de jobs em SQLite. Um job é uma tarefa que passa por: queued -> running -> awaiting_approval -> pr_open."""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .config import RUNS_DIR

STATUSES = ("queued", "running", "awaiting_gate", "awaiting_approval", "failed", "rejected", "pr_open", "delivered")
DB_PATH = RUNS_DIR / "queue.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,            -- 'manual' ou 'issue#12'
  ref TEXT UNIQUE,                 -- evita duplicar a mesma issue
  task TEXT NOT NULL,
  workdir TEXT NOT NULL DEFAULT '.',
  status TEXT NOT NULL DEFAULT 'queued',
  run_id TEXT, branch TEXT,
  cost_usd REAL NOT NULL DEFAULT 0,
  pr_url TEXT, error TEXT,
  summary TEXT,                    -- JSON do resultado da rodada
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
)"""


class Queue:
    def __init__(self, path: Path | None = None):
        self.path = path or DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(_SCHEMA)
        for col in ("flow TEXT NOT NULL DEFAULT 'dev'", "project TEXT", "gate TEXT"):   # migração: bancos antigos ganham as colunas
            try:
                self.db.execute(f"ALTER TABLE jobs ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass
        self.db.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def add(self, task: str, workdir: str = ".", source: str = "manual", ref: str | None = None, flow: str = "dev", project: str | None = None) -> int | None:
        """Cria um job. Devolve None se já existe um com a mesma `ref`."""
        try:
            cur = self.db.execute(
                "INSERT INTO jobs (source, ref, task, workdir, flow, project, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (source, ref, task, workdir, flow, project, self._now(), self._now()))
        except sqlite3.IntegrityError:
            return None
        self.db.commit()
        return cur.lastrowid

    def get(self, job_id: int) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(f"job {job_id} não existe")
        return row

    def list(self, status: str | None = None) -> list[sqlite3.Row]:
        if status:
            return self.db.execute("SELECT * FROM jobs WHERE status=? ORDER BY id", (status,)).fetchall()
        return self.db.execute("SELECT * FROM jobs ORDER BY id").fetchall()

    def update(self, job_id: int, **fields) -> None:
        if "summary" in fields and not isinstance(fields["summary"], str):
            fields["summary"] = json.dumps(fields["summary"], ensure_ascii=False)
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE jobs SET {cols}, updated_at=? WHERE id=?", (*fields.values(), self._now(), job_id))
        self.db.commit()

    def claim_next(self) -> sqlite3.Row | None:
        """Pega o job mais antigo em 'queued' e o marca como 'running'."""
        row = self.db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        self.update(row["id"], status="running")
        return self.get(row["id"])

    def recover_interrupted(self) -> int:
        """Jobs que ficaram 'running' porque o processo caiu voltam para a fila."""
        n = self.db.execute("UPDATE jobs SET status='queued', updated_at=? WHERE status='running'", (self._now(),)).rowcount
        self.db.commit()
        return n
