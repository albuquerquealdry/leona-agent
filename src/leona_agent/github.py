"""Integração com o GitHub. Push usa SSH (git); issues e PR usam `gh` quando existir."""
import json
import re
import shutil
import subprocess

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


def publish(job, summary: dict) -> str:
    """Envia a branch (SSH) e abre o PR. Sem `gh`, devolve o link de comparação do GitHub."""
    branch = summary["branch"]
    subprocess.run(["git", "push", "-u", "origin", branch], cwd=ROOT, check=True, capture_output=True, text=True)
    slug = repo_slug()
    if has_gh():
        title = job["task"].splitlines()[0][:70]
        out = subprocess.run(["gh", "pr", "create", "--repo", slug, "--head", branch, "--base", "main",
                              "--title", f"leona: {title}", "--body", pr_body(job, summary)],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return out.splitlines()[-1]
    return f"https://github.com/{slug}/compare/main...{branch}?expand=1"
