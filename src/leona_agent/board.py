"""Quadro de tarefas de um job: onde o Gerente cria, distribui e revisa o trabalho do time.

Estados: todo (a fazer) -> doing (fazendo) -> review (para o gerente revisar) -> done (feito) | redo (volta para todo com feedback).
Uma tarefa só começa quando as tarefas de que ela depende estão feitas.
"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from .config import RUNS_DIR

STATUSES = ("todo", "doing", "review", "done", "blocked")
MAX_ATTEMPTS = 3


def _db() -> sqlite3.Connection:
    path = Path(os.environ.get("LEONA_BOARD_DB") or RUNS_DIR / "board.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, num INTEGER, title TEXT, description TEXT,
        assignee TEXT, status TEXT, depends_on TEXT, result TEXT DEFAULT '', feedback TEXT DEFAULT '', attempts INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""")
    return db


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row(r) -> dict:
    d = dict(r)
    d["depends_on"] = json.loads(d["depends_on"] or "[]")
    return d


def tasks(run_id: str) -> list[dict]:
    return [_row(r) for r in _db().execute("SELECT * FROM tasks WHERE run_id=? ORDER BY num", (run_id,)).fetchall()]


def get(run_id: str, num: int) -> dict | None:
    r = _db().execute("SELECT * FROM tasks WHERE run_id=? AND num=?", (run_id, num)).fetchone()
    return _row(r) if r else None


def add(run_id: str, title: str, description: str, assignee: str, depends_on: list[int] | None = None) -> dict:
    db = _db()
    num = (db.execute("SELECT max(num) FROM tasks WHERE run_id=?", (run_id,)).fetchone()[0] or 0) + 1
    deps = [int(d) for d in (depends_on or []) if int(d) < num]
    db.execute("INSERT INTO tasks (run_id, num, title, description, assignee, status, depends_on, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
               (run_id, num, title[:200], description[:4000], assignee, "todo", json.dumps(deps), _now(), _now()))
    db.commit()
    return get(run_id, num)


def update(run_id: str, num: int, **fields) -> None:
    if "depends_on" in fields:
        fields["depends_on"] = json.dumps(fields["depends_on"])
    cols = ", ".join(f"{k}=?" for k in fields)
    db = _db()
    db.execute(f"UPDATE tasks SET {cols}, updated_at=? WHERE run_id=? AND num=?", (*fields.values(), _now(), run_id, num))
    db.commit()


def ready(run_id: str) -> list[dict]:
    """Tarefas a fazer cujas dependências já estão feitas (na ordem em que foram criadas)."""
    all_ = tasks(run_id)
    done = {t["num"] for t in all_ if t["status"] == "done"}
    return [t for t in all_ if t["status"] == "todo" and set(t["depends_on"]) <= done]


def text(run_id: str, result_chars: int = 700) -> str:
    """O quadro em texto, para o gerente enxergar."""
    rows = tasks(run_id)
    if not rows:
        return "(quadro vazio: nenhuma tarefa criada ainda)"
    out = []
    for t in rows:
        deps = f" depende de {', '.join('#' + str(d) for d in t['depends_on'])}" if t["depends_on"] else ""
        out.append(f"#{t['num']} [{t['status']}] {t['title']} -> {t['assignee']}{deps}")
        if t["status"] == "review" and t["result"]:
            out.append(f"   RESULTADO para você revisar:\n   {t['result'][:result_chars]}")
        if t["feedback"] and t["status"] == "todo":
            out.append(f"   (refazer, tentativa {t['attempts'] + 1}: {t['feedback'][:200]})")
    return "\n".join(out)
