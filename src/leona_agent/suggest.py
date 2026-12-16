"""O gatinho concierge sugere o próximo passo depois de cada pausa ou resultado. Falha nunca derruba o job."""
import json
import re

from .agents import load_agent
from .llm import ask

MAX_OPTIONS = 4
MAX_OPTION_LEN = 90


def build_context(task: str, status: str, summary: dict) -> str:
    parts = [f"Pedido: {task.splitlines()[0][:300]}", f"Estado: {status}"]
    if summary.get("plan") and status in ("awaiting_gate", "queued"):
        parts.append(f"Plano proposto:\n{summary['plan'][:1500]}")
    if summary.get("files_changed"):
        parts.append("Arquivos alterados: " + ", ".join(summary["files_changed"][:12]))
    if summary.get("sandbox_url"):
        parts.append(f"O app está no ar em {summary['sandbox_url']}")
    if "tests_ok" in summary and summary.get("paused_at", "") == "":
        bits = []
        if summary.get("has_tests", True):
            bits.append(f"testes {'passando' if summary['tests_ok'] else 'falhando'}")
        if summary.get("has_review", True):
            bits.append(f"reviewer {'aprovou' if summary.get('reviewer_approved') else 'não aprovou'}")
        else:
            bits.append("este fluxo não tem revisor (não fale de revisor)")
        parts.append("Resultado: " + "; ".join(bits))
    if summary.get("review"):
        parts.append(f"Parecer do reviewer:\n{summary['review'][:600]}")
    if summary.get("error"):
        parts.append(f"Erro: {summary['error'][:300]}")
    return "\n\n".join(parts)


def parse(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    msg = str(d.get("message", "")).strip()
    opts = [str(o).strip()[:MAX_OPTION_LEN] for o in (d.get("options") or []) if str(o).strip()]
    seen, uniq = set(), []
    for o in opts:
        if o.lower() not in seen:
            seen.add(o.lower()); uniq.append(o)
    return {"message": msg[:400], "options": uniq[:MAX_OPTIONS]} if msg else None


def static(status: str, summary: dict) -> dict:
    if status == "awaiting_gate" and summary.get("gate") == "plan":
        return {"message": "Esse é o plano. Quer ajustar alguma coisa antes de eu começar a programar?", "options": []}
    if summary.get("sandbox_url"):
        return {"message": f"O app está no ar em {summary['sandbox_url']}. Dá uma testada e me conta o que achou.", "options": []}
    return {"message": "Quer adicionar ou ajustar algo?", "options": []}


def suggest(task: str, status: str, summary: dict, *, run_id: str) -> dict:
    try:
        reply = ask(load_agent("concierge"), build_context(task, status, summary), run_id=run_id, step=99)
        return parse(reply.text) or static(status, summary)
    except Exception:  # noqa: BLE001 - sugestão é um agrado, não pode quebrar o fluxo
        return static(status, summary)
