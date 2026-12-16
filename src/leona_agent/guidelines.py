"""Diretrizes: o texto que todo gatinho recebe e a definição de pronto que o Guardião confere sozinho.

Dois níveis: a casa (diretrizes/casa.md + casa.yaml, no leona-agent) e o projeto (AGENTS.md + diretrizes.yaml na raiz do
repositório do projeto). O projeto completa o texto e sobrescreve os limites. O que é checável vira trava: diretriz só no
prompt é sugestão.
"""
import re
from pathlib import Path

import yaml

from .config import ROOT

HOUSE_DIR = ROOT / "diretrizes"
CHECKS = {
    "testes_passando": "Testes passando",
    "readme": "README presente",
    "sem_segredos": "Nenhum segredo no código",
    "teste_para_codigo_novo": "Código novo tem teste",
    "changelog": "CHANGELOG atualizado",
    "max_linhas_alteradas": "Mudança de tamanho razoável",
}
DEFAULTS = {"testes_passando": True, "readme": True, "sem_segredos": True, "teste_para_codigo_novo": True, "changelog": False, "max_linhas_alteradas": 1200}
CODE_EXT = (".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rb", ".java", ".rs")
SECRET_PATTERNS = [
    ("chave AWS", r"AKIA[0-9A-Z]{16}"), ("token do GitHub", r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    ("chave do Google", r"AIza[0-9A-Za-z_\-]{35}"), ("chave estilo sk-", r"\bsk-[A-Za-z0-9_\-]{20,}"), ("token do Slack", r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    ("chave privada", r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ("senha no código", r"(?i)(password|senha|secret|api_key|apikey|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
]


def house_text() -> str:
    p = HOUSE_DIR / "casa.md"
    return p.read_text() if p.exists() else ""


def house_rules() -> dict:
    p = HOUSE_DIR / "casa.yaml"
    data = yaml.safe_load(p.read_text()) if p.exists() else {}
    return {**DEFAULTS, **((data or {}).get("definicao_de_pronto") or {})}


def project_text(root: Path) -> str:
    p = Path(root) / "AGENTS.md"
    return p.read_text() if p.exists() else ""


def rules_for(root: Path | None) -> dict:
    rules = house_rules()
    if root and (Path(root) / "diretrizes.yaml").exists():
        over = yaml.safe_load((Path(root) / "diretrizes.yaml").read_text()) or {}
        rules.update({k: v for k, v in (over.get("definicao_de_pronto") or {}).items() if k in DEFAULTS})
    return rules


def context(root: Path | None) -> str:
    """O bloco que entra na tarefa de todo gatinho."""
    parts = []
    if (h := house_text().strip()):
        parts.append(h)
    if root and (pj := project_text(root).strip()):
        parts.append("# Diretrizes deste projeto (AGENTS.md)\n" + pj)
    rules = rules_for(root)
    on = [CHECKS[k] + (f" (até {rules[k]} linhas)" if k == "max_linhas_alteradas" else "") for k in CHECKS if rules.get(k)]
    if on:
        parts.append("# Definição de pronto (o Guardião confere sozinho e devolve o trabalho se faltar algo)\n" + "\n".join(f"- {x}" for x in on))
    return ("\n\n---\n" + "\n\n".join(parts)) if parts else ""


def _diff_files(diff: str) -> list[str]:
    return sorted({l[6:] for l in diff.splitlines() if l.startswith("+++ b/")})


def scan_secrets(diff: str) -> list[str]:
    found, current = [], "?"
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            for label, pat in SECRET_PATTERNS:
                if re.search(pat, line):
                    found.append(f"{label} em {current}")
                    break
    return sorted(set(found))


def check(root: Path, diff: str, tests_ok: bool | None, rules: dict | None = None) -> list[dict]:
    """Confere a definição de pronto. Devolve [{id, label, ok, detail}] só das checagens ligadas."""
    rules = rules or rules_for(root)
    files = _diff_files(diff)
    code = [f for f in files if f.endswith(CODE_EXT) and not re.search(r"(^|/)tests?/|(^|/)test_[^/]*$|_test\.[a-z]+$", f)]
    tests = [f for f in files if re.search(r"(^|/)tests?/|(^|/)test_[^/]*$|_test\.[a-z]+$", f)]
    changed = sum(1 for l in diff.splitlines() if (l.startswith("+") or l.startswith("-")) and not l.startswith(("+++", "---")))
    out = []

    def add(k, ok, detail):
        out.append({"id": k, "label": CHECKS[k], "ok": bool(ok), "detail": detail})

    if rules.get("testes_passando") and tests_ok is not None:
        add("testes_passando", tests_ok, "a suíte passou" if tests_ok else "a suíte de testes está falhando")
    if rules.get("readme"):
        readme = Path(root) / "README.md"
        ok = readme.exists() and len(readme.read_text(errors="replace").strip()) >= 40
        add("readme", ok, "README.md ok" if ok else "falta um README.md com o que é o projeto, como rodar e como testar")
    if rules.get("sem_segredos"):
        found = scan_secrets(diff)
        add("sem_segredos", not found, "nada encontrado" if not found else "remova e use variável de ambiente: " + "; ".join(found))
    if rules.get("teste_para_codigo_novo"):
        ok = not code or bool(tests)
        add("teste_para_codigo_novo", ok, "ok" if ok else f"mudou código ({', '.join(code[:4])}) sem mudar nenhum teste")
    if rules.get("changelog"):
        ok = not code or "CHANGELOG.md" in files
        add("changelog", ok, "ok" if ok else "mudou código sem atualizar o CHANGELOG.md")
    lim = rules.get("max_linhas_alteradas")
    if lim:
        add("max_linhas_alteradas", changed <= int(lim), f"{changed} linhas" + ("" if changed <= int(lim) else f", acima do limite de {lim}: quebre em tarefas menores"))
    return out


def report(results: list[dict]) -> str:
    return "\n".join(f"{'✓' if r['ok'] else '✗'} {r['label']}: {r['detail']}" for r in results)
