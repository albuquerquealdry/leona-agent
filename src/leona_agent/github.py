"""Integração com o GitHub. Push usa SSH (git); issues e PR usam `gh` quando existir."""
import json
import re
import shutil
import subprocess

import requests

from . import connections
from .config import ROOT


def has_gh() -> bool:
    return shutil.which("gh") is not None


def repo_slug() -> str:
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    if not m:
        raise RuntimeError(f"remoto não é do GitHub: {url}")
    return m.group(1)


def fetch_issues(label: str = "leona") -> list[dict]:
    """Issues abertas com o label, criadas SÓ pelo dono do repo (issue de terceiros nunca vira tarefa)."""
    slug = repo_slug()
    owner = slug.split("/")[0]
    out = subprocess.run(
        ["gh", "issue", "list", "--repo", slug, "--label", label, "--author", owner, "--state", "open",
         "--json", "number,title,body", "--limit", "20"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def parse_issue(issue: dict) -> tuple[str, str]:
    """Devolve (tarefa, workdir). Uma linha `workdir: pasta` no corpo escolhe a pasta do projeto."""
    body = issue.get("body") or ""
    m = re.search(r"^workdir:\s*(\S+)\s*$", body, re.M | re.I)
    workdir = m.group(1) if m else "."
    text = re.sub(r"^workdir:.*$", "", body, flags=re.M | re.I).strip()
    return f"{issue['title']}\n\n{text}".strip(), workdir


def pr_body(job, summary: dict) -> str:
    costs = ", ".join(f"{k} US$ {v:.4f}" for k, v in summary["cost_by_agent"].items())
    closes = f"\n\nCloses #{job['ref'].split('#')[1]}" if (job["ref"] or "").startswith("issue#") else ""
    return (f"## Tarefa\n{job['task']}\n\n## Resultado\n"
            f"- Testes: {'passando' if summary['tests_ok'] else 'FALHANDO'}\n"
            f"- Reviewer: {'aprovou' if summary['reviewer_approved'] else 'não aprovou'}\n"
            f"- Iterações: {summary['iterations']} | custo total US$ {summary['cost_usd']:.4f} ({costs})\n"
            f"- Arquivos: {', '.join(summary['files_changed'])}\n\n## Plano\n{summary['plan']}\n\n"
            f"## Parecer do Reviewer\n{summary['review']}\n\n"
            f"_Gerado pelo leona-agent, sessão `{summary['run_id']}`._{closes}")


def _token() -> str | None:
    name = connections.first_of_type("github")
    return connections.secret_of(name) if name else None


def _api(method: str, path: str, token: str, **kw) -> requests.Response:
    return requests.request(method, f"https://api.github.com{path}", timeout=20, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "leona-agent"}, **kw)


def can_intake() -> bool:
    return _token() is not None or has_gh()


def fetch_issues_api(token: str, label: str = "leona") -> list[dict]:
    """Issues abertas com o label, criadas SÓ pelo dono do repositório (issue de terceiros nunca vira tarefa)."""
    slug = repo_slug()
    r = _api("GET", f"/repos/{slug}/issues", token, params={"labels": label, "creator": slug.split("/")[0], "state": "open", "per_page": 20})
    r.raise_for_status()
    return [{"number": i["number"], "title": i["title"], "body": i.get("body") or ""} for i in r.json() if "pull_request" not in i]


def publish(job, summary: dict) -> tuple[str, str]:
    """Envia a branch (SSH) e abre o PR pela API, com a conexão do GitHub. Devolve (url, nota).
    Sem conexão, ou se a API recusar, devolve o link de comparação do GitHub para abrir o PR com um clique."""
    branch = summary["branch"]
    subprocess.run(["git", "push", "-u", "origin", branch], cwd=ROOT, check=True, capture_output=True, text=True)
    slug = repo_slug()
    compare = f"https://github.com/{slug}/compare/main...{branch}?expand=1"
    token = _token()
    if not token:
        return compare, "branch enviada. Sem conexão do GitHub cadastrada, abra o PR por este link:"
    title = "leona: " + job["task"].splitlines()[0][:70]
    try:
        r = _api("POST", f"/repos/{slug}/pulls", token, json={"title": title, "head": branch, "base": "main", "body": pr_body(job, summary)})
    except requests.RequestException as e:
        return compare, f"branch enviada, mas o GitHub não respondeu ({type(e).__name__}). Abra o PR por este link:"
    if r.status_code in (200, 201):
        return r.json()["html_url"], "PR aberto:"
    try:
        why = r.json().get("message", "")
    except Exception:  # noqa: BLE001
        why = r.text[:100]
    hint = " (o token precisa da permissão Pull requests: Read and write)" if r.status_code in (401, 403, 404) else ""
    return compare, f"branch enviada, mas o GitHub recusou abrir o PR ({r.status_code}: {why}){hint}. Abra por este link:"
