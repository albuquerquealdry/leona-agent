"""Quem decide se um agente PODE usar uma ferramenta, e registra tudo.

Cada chamada passa por: permissão (negar vence) -> validação dos argumentos -> escopo (repos/domínios) -> limite por job
-> política (permitir executa; perguntar guarda na caixa de aprovação e NÃO executa) -> auditoria.
O modelo nunca vê credenciais: o segredo entra em `toolkit.execute` e o resultado volta sem ele.
Ação irreversível nunca é executada por um agente: ele só a PROPÕE; a execução é do dono (aprovar), com os argumentos guardados.
"""
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from . import connections, toolkit
from .agents import effective_grants
from .config import RUNS_DIR

LIMITS = {"read": 30, "write": 200, "external": 3}   # chamadas por job, por agente e ferramenta (a menos que o grant diga outro)
DOMAIN_RE = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}")


def _db() -> sqlite3.Connection:
    path = Path(os.environ.get("LEONA_TOOLS_DB") or RUNS_DIR / "tools.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tool_calls (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, run_id TEXT, agent TEXT, tool TEXT, args TEXT,
        decision TEXT, status TEXT, summary TEXT, ms INTEGER);
    CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, run_id TEXT, agent TEXT, tool TEXT, args TEXT,
        connection TEXT, status TEXT DEFAULT 'pending', result TEXT, decided_at TEXT);""")
    return db


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def redact(text: str, *secrets: str | None) -> str:
    for s in secrets:
        if s and len(s) >= 8:
            text = text.replace(s, "[segredo]")
    return text


def validate_grants(grants: list[dict]) -> list[dict]:
    """Confere as permissões ao salvar um agente e devolve a versão normalizada."""
    out, seen = [], set()
    for g in grants or []:
        name, policy = g.get("tool"), g.get("policy", "allow")
        t = toolkit.CATALOG.get(name)
        if t is None:
            raise ValueError(f"ferramenta desconhecida: {name}")
        if name in seen:
            raise ValueError(f"ferramenta repetida: {name}")
        seen.add(name)
        if policy not in toolkit.POLICIES:
            raise ValueError(f"{name}: política inválida (use deny, ask ou allow)")
        if t.kind == "workspace" and policy == "ask":
            raise ValueError(f"{name}: ferramentas locais só aceitam permitir ou negar")
        item = {"tool": name, "policy": policy}
        if policy != "deny":
            if t.connection:
                conn = g.get("connection")
                if not conn or not connections.exists(conn):
                    raise ValueError(f"{name}: escolha uma conexão existente (aba Ferramentas > Conexões)")
                if connections.type_of(conn) != t.connection:
                    raise ValueError(f"{name}: a conexão '{conn}' não é do tipo {t.connection}")
                item["connection"] = conn
            if t.scope:
                key = t.scope
                vals = [str(v).strip().lower() for v in (g.get("scope") or {}).get(key, []) if str(v).strip()]
                if not vals:
                    raise ValueError(f"{name}: informe pelo menos um {'repositório (dono/nome)' if key == 'repos' else 'domínio'} permitido")
                pat = toolkit.REPO_RE if key == "repos" else DOMAIN_RE
                bad = [v for v in vals if not pat.fullmatch(v)]
                if bad:
                    raise ValueError(f"{name}: valor inválido no escopo: {', '.join(bad)}")
                item["scope"] = {key: vals}
        if g.get("limit_per_job"):
            item["limit_per_job"] = max(1, min(int(g["limit_per_job"]), 100))
        out.append(item)
    return out


def _check_args(t: toolkit.ToolDef, args: dict) -> str | None:
    for k in t.required:
        if args.get(k) in (None, ""):
            return f"falta o argumento '{k}'"
    for k, spec in t.params.items():
        if k in args and args[k] is not None:
            if spec["type"] == "integer":
                try:
                    args[k] = int(args[k])
                except (TypeError, ValueError):
                    return f"'{k}' deve ser um número inteiro"
            elif not isinstance(args[k], str):
                return f"'{k}' deve ser texto"
            elif len(args[k]) > 20000:
                return f"'{k}' é grande demais"
    return None


def _in_scope(t: toolkit.ToolDef, args: dict, scope: dict) -> str | None:
    if t.scope == "repos":
        allowed = {r.lower() for r in scope.get("repos", [])}
        if str(args.get("repo", "")).lower() not in allowed:
            return f"o repositório '{args.get('repo')}' não está liberado para este agente (liberados: {', '.join(sorted(allowed)) or 'nenhum'})"
    if t.scope == "domains":
        host = (urlparse(str(args.get("url", ""))).hostname or "").lower()
        allowed = scope.get("domains", [])
        if not any(host == d or host.endswith("." + d) for d in allowed):
            return f"o domínio '{host}' não está liberado para este agente (liberados: {', '.join(allowed) or 'nenhum'})"
    return None


class Runtime:
    def __init__(self, ws, run_id: str):
        self.ws, self.run_id = ws, run_id

    def _audit(self, agent, tool, args, decision, status, summary, t0, *secrets) -> None:
        db = _db()
        db.execute("INSERT INTO tool_calls (ts, run_id, agent, tool, args, decision, status, summary, ms) VALUES (?,?,?,?,?,?,?,?,?)",
                   (_now(), self.run_id, agent, tool, redact(json.dumps(args, ensure_ascii=False), *secrets)[:2000], decision, status,
                    redact(summary, *secrets)[:600], int((time.time() - t0) * 1000)))
        db.commit()

    def call(self, agent, name: str, args: dict) -> str:
        t0 = time.time()
        grant = next((g for g in effective_grants(agent) if g["tool"] == name), None)
        t = toolkit.CATALOG.get(name)
        if t is None or grant is None or grant["policy"] == "deny":
            self._audit(agent.name, name, args, "deny", "denied", "sem permissão para esta ferramenta", t0)
            return f"ERRO: você não tem permissão para usar a ferramenta '{name}'."
        if (err := _check_args(t, args)):
            self._audit(agent.name, name, args, "deny", "denied", err, t0)
            return f"ERRO: {err}."
        if t.scope and (err := _in_scope(t, args, grant.get("scope") or {})):
            self._audit(agent.name, name, args, "deny", "denied", err, t0)
            return f"ERRO: {err}."
        limit = grant.get("limit_per_job") or LIMITS[t.risk]
        used = _db().execute("SELECT count(*) FROM tool_calls WHERE run_id=? AND agent=? AND tool=? AND decision IN ('allow','ask')",
                             (self.run_id, agent.name, name)).fetchone()[0]
        if used >= limit:
            self._audit(agent.name, name, args, "deny", "denied", f"limite de {limit} chamadas por job", t0)
            return f"ERRO: limite de {limit} chamadas de '{name}' neste job. Siga sem essa ferramenta."
        if t.kind == "workspace":
            out = self.ws.call(name, args)
            self._audit(agent.name, name, args, "allow", "error" if out.startswith("ERRO") else "ok", out[:160], t0)
            return out
        conn = grant.get("connection")
        secret = connections.secret_of(conn) if conn else None
        if t.connection and not secret:
            self._audit(agent.name, name, args, "deny", "denied", f"conexão '{conn}' não encontrada", t0)
            return f"ERRO: a conexão '{conn}' não existe mais. Avise o dono."
        if grant["policy"] == "ask":
            db = _db()
            cur = db.execute("INSERT INTO pending (ts, run_id, agent, tool, args, connection) VALUES (?,?,?,?,?,?)",
                             (_now(), self.run_id, agent.name, name, json.dumps(args, ensure_ascii=False), conn))
            db.commit()
            self._audit(agent.name, name, args, "ask", "pending", f"aguardando aprovação (#{cur.lastrowid})", t0, secret)
            return (f"NADA FOI ENVIADO. Sua proposta foi guardada como pendente (#{cur.lastrowid}) e só será executada se o dono aprovar. "
                    "Ao responder, diga que você PROPÔS a ação e que ela aguarda a aprovação do dono. NUNCA diga que foi criada, aberta, enviada "
                    "ou publicada. Não espere por ela: continue o trabalho sem depender do resultado.")
        try:
            out = redact(toolkit.execute(t, args, secret), secret)
            self._audit(agent.name, name, args, "allow", "ok", out[:160], t0, secret)
            return out
        except Exception as e:  # noqa: BLE001 - erro de rede/API volta como texto para o modelo se ajustar
            msg = redact(f"{type(e).__name__}: {e}", secret)
            self._audit(agent.name, name, args, "allow", "error", msg, t0, secret)
            return f"ERRO: {msg}"


# ---------- caixa de aprovação (o dono decide) ----------
def pending_list(status: str = "pending") -> list[dict]:
    rows = _db().execute("SELECT * FROM pending WHERE status=? ORDER BY id", (status,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["args"] = json.loads(d["args"])
        t = toolkit.CATALOG.get(d["tool"])
        d["label"], d["risk"] = (t.label, toolkit.RISK_LABEL[t.risk]) if t else (d["tool"], "")
        out.append(d)
    return out


def approve(pid: int) -> dict:
    db = _db()
    r = db.execute("SELECT * FROM pending WHERE id=?", (pid,)).fetchone()
    if r is None or r["status"] != "pending":
        raise ValueError("ação não está mais pendente")
    t, args, t0 = toolkit.CATALOG[r["tool"]], json.loads(r["args"]), time.time()
    secret = connections.secret_of(r["connection"]) if r["connection"] else None
    try:
        out, status = redact(toolkit.execute(t, args, secret), secret), "done"
    except Exception as e:  # noqa: BLE001
        out, status = redact(f"{type(e).__name__}: {e}", secret), "failed"
    db.execute("UPDATE pending SET status=?, result=?, decided_at=? WHERE id=?", (status, out[:2000], _now(), pid))
    db.execute("INSERT INTO tool_calls (ts, run_id, agent, tool, args, decision, status, summary, ms) VALUES (?,?,?,?,?,?,?,?,?)",
               (_now(), r["run_id"], r["agent"], r["tool"], r["args"][:2000], "approved", "ok" if status == "done" else "error", out[:600], int((time.time() - t0) * 1000)))
    db.commit()
    return {"ok": status == "done", "result": out}


def reject(pid: int) -> dict:
    db = _db()
    r = db.execute("SELECT * FROM pending WHERE id=?", (pid,)).fetchone()
    if r is None or r["status"] != "pending":
        raise ValueError("ação não está mais pendente")
    db.execute("UPDATE pending SET status='rejected', decided_at=? WHERE id=?", (_now(), pid))
    db.execute("INSERT INTO tool_calls (ts, run_id, agent, tool, args, decision, status, summary, ms) VALUES (?,?,?,?,?,?,?,?,0)",
               (_now(), r["run_id"], r["agent"], r["tool"], r["args"][:2000], "rejected", "denied", "o dono recusou", ))
    db.commit()
    return {"ok": True}


def audit(limit: int = 100, only_external: bool = False) -> list[dict]:
    q = "SELECT * FROM tool_calls"
    if only_external:
        q += " WHERE tool NOT IN (%s)" % ",".join("'%s'" % n for n in toolkit.WORKSPACE_TOOLS)
    return [dict(r) for r in _db().execute(q + " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
