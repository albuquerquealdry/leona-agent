"""Execução dos cards: um card de cada vez, feito pelo OpenHands do gato responsável, e o dono aprova antes do próximo.

Ciclo de um card:  pronto -> fazendo -> revisar -> feito
                                    \\-> falhou        (revisar -> pedir ajuste -> fazendo de novo, com o feedback)

Onde mora o quê:
- código: repositório próprio do projeto em ~/leona-projects/<slug> (nunca dentro do leona-agent).
  Cada card trabalha na branch `card/<id>`; aprovar = mesclar na main; ajuste/descartar = apagar a branch.
- estado da execução: dados/projetos/<slug>.exec.json (separado do plano: o líder pode conversar enquanto um card roda).
- saída inteira do OpenHands: dados/execucoes/<slug>/<card>-<tentativa>.log
"""
import json
import os
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from . import keys, openhands, projetos
from .agents import load_agent
from .config import DATA_DIR

PROJECTS_DIR = Path(os.environ.get("LEONA_PROJECTS_DIR") or Path.home() / "leona-projects")
ACTIVE = ("fazendo", "revisar", "feito")     # card nesses estados não pode mais ser editado no plano
GITIGNORE = "\n".join([".venv/", "venv/", "node_modules/", "__pycache__/", "*.pyc", ".pytest_cache/", "dist/", "build/",
                       ".next/", "out/", ".npm/", ".cache/", "coverage/", "*.tsbuildinfo", "next-env.d.ts", "*.db",
                       ".env", ".env.*", ".DS_Store", ".openhands/", "*.log", ".leona/"]) + "\n"
_lock = threading.RLock()
_running: dict[str, str] = {}               # slug -> card que está rodando agora
run_card = openhands.run                     # trocado nos testes


def _notify(fn: str, *args) -> None:
    """O gato conta no chat do projeto (chat.py). Falhar aqui nunca derruba a execução."""
    try:
        from . import chat
        getattr(chat, fn)(*args)
    except Exception:  # noqa: BLE001
        pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- estado ----------

def _state_path(slug: str) -> Path:
    return DATA_DIR / "projetos" / f"{slug}.exec.json"


def state(slug: str) -> dict:
    path = _state_path(slug)
    return json.loads(path.read_text()) if path.exists() else {}


@__import__("contextlib").contextmanager
def _file_lock(slug: str):
    """Painel e worker são processos diferentes e os dois escrevem o .exec.json: trava de arquivo entre processos."""
    import fcntl
    path = _state_path(slug).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _set(slug: str, card: str, **fields) -> dict:
    with _lock, _file_lock(slug):
        st = state(slug)
        st.setdefault(card, {"tentativa": 0, "historico": []}).update(fields)
        path = _state_path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2))
        tmp.replace(path)
        return st[card]


def status_of(p: dict, st: dict, card: dict) -> str:
    return st.get(card["id"], {}).get("status") or card["status"]


def repo_of(p: dict) -> Path:
    return PROJECTS_DIR / p["slug"]


def next_card(p: dict, st: dict | None = None) -> dict | None:
    """O primeiro card (na ordem das dependências) que está pronto e cujas dependências já foram aprovadas."""
    st = state(p["slug"]) if st is None else st
    done = {c["id"] for c in p["cards"] if status_of(p, st, c) == "feito"}
    by_id = {c["id"]: c for c in p["cards"]}
    for cid in projetos.ordem(p):
        c = by_id[cid]
        if status_of(p, st, c) == "pronto" and set(c["depende_de"]) <= done:
            return c
    return None


def view(p: dict) -> dict:
    """O que o painel precisa: estado de cada card, o próximo, o que está rodando e as ações ao vivo."""
    st = state(p["slug"])
    cards = {}
    for c in p["cards"]:
        s = dict(st.get(c["id"], {}))
        s["status"] = status_of(p, st, c)
        if s["status"] == "fazendo" and s.get("log"):
            s["ao_vivo"] = openhands.activity(Path(s["log"]))
        cards[c["id"]] = s
    nxt = next_card(p, st) if p["etapa"] == "pronto" else None
    feitos = sum(1 for c in cards.values() if c["status"] == "feito")
    return {"repo": str(repo_of(p)), "cards": cards, "proximo": nxt["id"] if nxt else None,
            "rodando": _active_card(p["slug"]), "passo": _active_step(p["slug"]), "feitos": feitos, "total": len(p["cards"]),
            "custo": round(sum(float(c.get("custo") or 0) for c in st.values()), 6)}


def _active_card(slug: str) -> str | None:
    if slug in _running:
        return _running[slug]
    from . import runtime
    a = runtime.active(slug)
    return a["card"] if a else None


def _active_step(slug: str) -> str | None:
    from . import runtime
    a = runtime.active(slug) if slug not in _running else None
    return a["descricao"] if a else None


def busy() -> bool:
    """Tem card rodando ou na fila em algum projeto? (reiniciar gateway/painel espera)"""
    from . import runtime
    return bool(_running) or runtime.any_active()


# ---------- git do projeto ----------

def _git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout.strip()


def agents_md(p: dict) -> str:
    r = p["resumo"]
    lines = [f"# {p['nome']}", "", "Instruções para quem trabalha neste repositório (gerado pelo leona-agent a partir do plano).", ""]
    for label, key in (("Objetivo", "objetivo"), ("Problema", "problema"), ("Para quem", "publico"), ("Stack", "stack"),
                       ("Fora do escopo", "fora_do_escopo"), ("Notas", "notas")):
        if r.get(key):
            lines += [f"**{label}:** {r[key]}", ""]
    lines += ["## Partes do projeto", ""] + [f"- {s['id']} {s['nome']}: {s['objetivo']}" for s in p["segmentos"]]
    lines += ["", "## Regras", "", "- Faça só o que o card pede.", "- Mantenha os testes passando; código novo vem com teste quando fizer sentido.",
              "- README explica como rodar e testar.", "- Nada de segredos no código."]
    return "\n".join(lines) + "\n"


def prepare_repo(p: dict) -> Path:
    repo = repo_of(p)
    if repo.exists() and not (repo / ".git").exists():
        raise ValueError(f"{repo} já existe e não é um repositório git; mova ou apague a pasta")
    if not repo.exists():
        repo.mkdir(parents=True)
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.name", "Leona Agent")
        _git(repo, "config", "user.email", "leona-agent@localhost")
        (repo / "AGENTS.md").write_text(agents_md(p))
        (repo / ".gitignore").write_text(GITIGNORE)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "início do projeto (plano do leona-agent)")
    return repo


def _clean_main(repo: Path) -> None:
    """Deixa a main limpa para o próximo card. Arquivo versionado alterado = mudança de verdade, quem resolve é o dono.
    Lixo não versionado (saída de build/cache) é apagado; o que a main ignora (node_modules, .venv) fica.
    Os cards rodam cada um no PRÓPRIO worktree (dados/worktrees/...), então a pasta principal fica sempre na main e
    isto nunca descarta o trabalho de um card em andamento."""
    if _git(repo, "branch", "--show-current") != "main":
        if _git(repo, "status", "--porcelain", "--untracked-files=no"):
            raise ValueError(f"a pasta principal de {repo} está fora da main e com mudanças; resolva antes (git status)")
        _git(repo, "checkout", "-q", "main")
    if _git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError(f"há arquivos versionados alterados na main de {repo} (git status mostra quais); resolva antes de executar um card")
    if _git(repo, "status", "--porcelain"):
        _git(repo, "clean", "-fdq")


def card_history(slug: str, card_id: str) -> str:
    """Tudo o que já aconteceu com o card, tentativa por tentativa: o que o dono pediu e o que deu errado."""
    s = state(slug).get(card_id, {})
    out = [f"# Histórico do card {card_id}", ""]
    for h in s.get("historico", []):
        out.append(f"## Tentativa {h.get('tentativa')}: {h.get('status')} ({h.get('fim', '')})")
        if h.get("feedback"):
            out.append(f"Pedido do dono / erro levado para esta tentativa:\n{h['feedback'][:2500]}")
        out.append(f"Resultado: {str(h.get('resultado', ''))[:1500]}\n")
    pl = s.get("iac") or {}
    if pl and not pl.get("ok"):
        out.append(f"## Último plano (falhou)\n{str(pl.get('texto', ''))[-3000:]}\n")
    for i, err in enumerate(pl.get("falhas_apply") or [], 1):
        out.append(f"## Apply que falhou ({i})\n{err[-2500:]}\n")
    return "\n".join(out) if len(out) > 2 else ""


def write_context(slug: str, card_id: str, wt: Path, with_targets: bool) -> list[str]:
    """Pasta .leona/ no worktree do card (fora do git): o que o gato precisa CONSULTAR antes de escrever."""
    import json
    d = wt / ".leona"
    d.mkdir(exist_ok=True)
    made = []
    hist = card_history(slug, card_id)
    if hist:
        (d / "historico.md").write_text(hist)
        made.append(".leona/historico.md (o que já aconteceu com este card, tentativa por tentativa)")
    if with_targets:
        from . import alvos, ferramentas
        for a in alvos.alvos(projetos.load(slug)):
            try:
                inv = ferramentas.call("inventario_alvo", projeto=slug, alvo=a["nome"])
                (d / f"alvo-{a['nome']}.json").write_text(json.dumps(inv, ensure_ascii=False, indent=2))
                made.append(f".leona/alvo-{a['nome']}.json (o que existe no alvo AGORA: storages, arquivos, redes, máquinas, regras da API)")
            except Exception as e:  # noqa: BLE001 - sem inventário o gato ainda trabalha, só avisamos
                (d / f"alvo-{a['nome']}.erro.txt").write_text(f"não consegui ler o alvo agora: {e}")
        try:
            est = ferramentas.call("iac_estado", projeto=slug)
            (d / "infra-estado.json").write_text(json.dumps(est, ensure_ascii=False, indent=2))
            made.append(".leona/infra-estado.json (o que a infraestrutura deste projeto já tem, segundo o state)")
        except Exception:  # noqa: BLE001
            pass
    return made


def worktree_of(slug: str, card_id: str) -> Path:
    return DATA_DIR / "worktrees" / slug / card_id


def new_worktree(repo: Path, slug: str, card_id: str) -> Path:
    """Pasta própria do card, na branch card/<id> criada da main (o OpenHands trabalha só aqui)."""
    remove_worktree(repo, slug, card_id)
    wt = worktree_of(slug, card_id)
    wt.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-f", "-B", f"card/{card_id}", str(wt), "main")
    return wt


def remove_worktree(repo: Path, slug: str, card_id: str) -> None:
    wt = worktree_of(slug, card_id)
    if wt.exists():
        _git(repo, "worktree", "remove", "--force", str(wt), check=False)
        if wt.exists():
            import shutil
            shutil.rmtree(wt, ignore_errors=True)
    _git(repo, "worktree", "prune", check=False)


def card_id_of(value) -> str:
    """O modelo às vezes manda 'C1 "Setup inicial..."' ou 'c1': fica só o id."""
    import re
    m = re.search(r"[Cc](\d+)", str(value or ""))
    return f"C{m[1]}" if m else str(value or "").strip()


def ensure_gitignore(repo: Path) -> None:
    """Acrescenta à .gitignore do projeto as regras básicas que faltarem (build, cache, dependências), para nada disso
    entrar no commit do card. Projetos criados antes das regras novas ganham elas no próximo card."""
    path = repo / ".gitignore"
    have = set(path.read_text().splitlines()) if path.exists() else set()
    missing = [ln for ln in GITIGNORE.splitlines() if ln and ln not in have]
    if missing:
        with open(path, "a") as f:
            f.write(("\n" if have else "") + "\n".join(missing) + "\n")


def _keep_attempt(repo: Path, card_id: str, n) -> None:
    """Antes de descartar a branch de um card, guarda a tentativa em tentativa/<card>-<n> (nada se perde)."""
    branch = f"card/{card_id}"
    if _git(repo, "rev-parse", "--verify", "--quiet", branch, check=False) and n:
        _git(repo, "branch", "-f", f"tentativa/{card_id}-{n}", branch, check=False)


def _stop_app_of(slug: str, card_id: str) -> None:
    """O app rodando local mostra a versão deste card? Ela deixou de existir (refazer/descartar/aprovar): derruba."""
    try:
        from . import apps
        app = apps.status(slug)
        if app and app.get("card") == card_id:
            apps.stop(slug)
    except Exception:  # noqa: BLE001
        pass


def _drop_branch(repo: Path, branch: str) -> None:
    if branch.startswith("card/"):
        remove_worktree(repo, repo.name, branch.split("/", 1)[1])
    if _git(repo, "branch", "--show-current", check=False) == branch:   # projetos antigos, de antes dos worktrees
        _git(repo, "checkout", "-q", "main")
    _git(repo, "branch", "-D", branch, check=False)


# ---------- o pedido para o OpenHands ----------

def task_for(p: dict, card: dict, st: dict) -> str:
    agent = load_agent(card["responsavel"])
    seg = next((s for s in p["segmentos"] if s["id"] == card["segmento"]), {"id": "", "nome": "", "objetivo": ""})
    r = p["resumo"]
    out = [f"Você é {agent.display}, do time de gatos do dono. {agent.role}".strip()]
    if agent.personality:
        out.append(f"Seu jeito: {agent.personality}")
    if agent.system:
        out.append(f"Instruções do dono para você:\n{agent.system}")
    if agent.memory:
        out.append("O que você lembra:\n" + "\n".join(f"- {m}" for m in agent.memory))
    from . import skills
    mine = skills.for_agent(agent)
    if mine:   # o conteúdo vai como skills nativas do OpenHands (~/.openhands/skills); aqui só o lembrete
        out.append("## Skills do dono\nO dono te ensinou estas skills (estão nas suas skills disponíveis; leia a que "
                   "tiver a ver com o card antes de começar e siga à risca): " + ", ".join(s["titulo"] for s in mine))
    out.append(f"## Projeto \"{p['nome']}\"\nObjetivo: {r.get('objetivo') or '-'}\nPara quem: {r.get('publico') or '-'}\n"
               f"Stack: {r.get('stack') or 'a que fizer mais sentido'}\nFora do escopo: {r.get('fora_do_escopo') or '-'}")
    out.append(f"## Parte {seg['id']}: {seg['nome']}\n{seg['objetivo']}")
    out.append(f"## Seu card {card['id']}: {card['titulo']}\n{card['descricao']}\n\n"
               "Critérios de aceite (todos precisam valer quando você terminar):\n" + "\n".join(f"- {c}" for c in card["criterios"]))
    done = [c for c in p["cards"] if st.get(c["id"], {}).get("status") == "feito"]
    if done:
        out.append("## Já feito por outros cards (está no código)\n" + "\n".join(
            f"- {c['id']} {c['titulo']}: {str(st[c['id']].get('resultado', ''))[:300]}" for c in done))
    s = st.get(card["id"], {})
    if s.get("feedback"):
        out.append(f"## AJUSTE pedido pelo dono (tentativa {s.get('tentativa', 1)})\n{s['feedback']}\n"
                   "A tentativa anterior foi descartada: faça o card de novo levando isso em conta.")
    from . import alvos, capacidades, iac, ops
    if capacidades.has(agent, "iac") and alvos.alvos(p):
        key = ops.public_key()
        out.append(iac.task_section(p["slug"], key["publica"] if key else None, agent.skills))
    if s.get("tentativa", 1) and s.get("historico"):
        out.append("## Tentativas anteriores\nEste card já teve tentativas. Leia .leona/historico.md antes de começar: "
                   "não repita o que já deu errado.")
    out.append("## Regras\n- Trabalhe só neste repositório (/workspace). Leia o AGENTS.md e o README se existirem.\n"
               "- Faça só o que este card pede; não adiante outros cards.\n"
               "- Escreva testes quando fizer sentido e rode; deixe tudo passando.\n"
               "- Não faça git commit (o leona faz) e não deixe servidores rodando.\n"
               "- Ao terminar, responda em PT-BR, curto: o que fez, como testar e se algum critério ficou de fora.\n"
               "- Relate SÓ o que você fez de verdade neste repositório. Você não tem acesso a máquinas, servidores nem à "
               "infraestrutura: nunca diga que analisou, testou ou aplicou algo neles.")
    return "\n\n".join(out)


# ---------- ações ----------

def start(slug: str, card_id: str | None = None, *, background: bool = True) -> dict:
    p = projetos.load(slug)
    card_id = card_id_of(card_id) if card_id else None
    if p["etapa"] != "pronto":
        raise ValueError("o projeto ainda não está pronto: termine o plano com o líder")
    with _lock:
        running = _active_card(slug)
        if running:
            raise ValueError(f"o card {running} ainda está rodando")
        st = state(slug)
        card = next((c for c in p["cards"] if c["id"] == card_id), None) if card_id else next_card(p, st)
        if not card:
            raise ValueError("nenhum card pronto para executar agora (falta aprovar algum anterior?)")
        if status_of(p, st, card) != "pronto":
            raise ValueError(f"o card {card['id']} está '{status_of(p, st, card)}'")
        pend = [d for d in card["depende_de"] if st.get(d, {}).get("status") != "feito"]
        if pend:
            raise ValueError(f"o card {card['id']} depende de {', '.join(pend)}, que ainda não foi aprovado")
        load_agent(card["responsavel"])
        openhands.check()
        repo = prepare_repo(p)
        _clean_main(repo)
        n = st.get(card["id"], {}).get("tentativa", 0) + 1
        log = DATA_DIR / "execucoes" / slug / f"{card['id']}-{n}.log"
        if background:   # quem executa é o `leona worker` (runtime.py): o painel só põe na fila
            from . import runtime
            runtime.enqueue(slug, card["id"], n)
        else:
            _running[slug] = card["id"]
        _set(slug, card["id"], status="fazendo", inicio=_now(), fim=None, log=str(log), resultado="", arquivos=[], tentativa=n, iac=None)
    _notify("card_started", slug, card, n)
    if not background:
        _work(slug, card["id"], log)
    return view(projetos.load(slug))


def _work(slug: str, card_id: str, log: Path) -> None:
    """Modo sem worker (testes): roda o mesmo grafo do runtime dentro deste processo, com checkpoint em memória."""
    from . import runtime
    try:
        runtime.run_inline(slug, card_id, state(slug).get(card_id, {}).get("tentativa", 1))
    finally:
        with _lock:
            _running.pop(slug, None)


def fix_task(p: dict, card: dict, error: str) -> str:
    return (task_for(p, card, state(p["slug"])) + "\n\n## CORREÇÃO NECESSÁRIA\nVocê já escreveu o código deste card (está no repo). "
            "O leona rodou o OpenTofu (init/plan) e deu ERRO. Corrija o código em infra/ para o plano passar, mexendo só no "
            f"necessário. Confira os nomes de argumentos do provider na documentação dele.\n\nErro:\n{error[-4000:]}")


def _score(slug: str, card_id: str, nome: str, valor, comentario: str | None = None, trace_key: str = "trace_id") -> None:
    """Score de resultado no trace do card (o trace da tentativa atual). Sem telemetria, não faz nada."""
    from . import telemetria
    tid = state(slug).get(card_id, {}).get(trace_key)
    telemetria.pontuar(tid, nome, valor, comentario=comentario, session=slug)


def _plan_line(pl: dict) -> str:
    from .runtime import alvo_inacessivel
    if not pl.get("ok") and alvo_inacessivel(pl.get("texto", "")):
        return "não consegui falar com o alvo (rede): o código não foi testado. Confira a conexão com a infraestrutura e peça para rodar de novo."
    if pl.get("sem_mudanca"):
        return "nada muda."
    m = pl.get("mudancas") or {}
    parts = [f"{len(m[k])} para {k}" for k in ("criar", "mudar", "recriar", "destruir") if m.get(k)]
    return ", ".join(parts) + (". ATENÇÃO: destrói recurso." if pl.get("destroi") else ".")


def _finish(slug: str, card_id: str, status: str, msg: str, files: list, cost: float) -> None:
    s = state(slug).get(card_id, {})
    hist = s.get("historico", []) + [{"tentativa": s.get("tentativa"), "status": status, "resultado": msg[:2000],
                                      "feedback": s.get("feedback", ""), "custo": cost, "fim": _now()}]
    _set(slug, card_id, status=status, resultado=msg[:4000], arquivos=files, fim=_now(),
         custo=round(float(s.get("custo") or 0) + cost, 6), historico=hist)
    try:
        card = next(c for c in projetos.load(slug)["cards"] if c["id"] == card_id)
        _notify("card_finished", slug, card, status, msg, files)
    except Exception:  # noqa: BLE001
        pass


def _card_in(slug: str, card_id: str, *allowed: str) -> tuple[dict, dict]:
    card_id = card_id_of(card_id)
    p = projetos.load(slug)
    card = next((c for c in p["cards"] if c["id"] == card_id), None)
    if not card:
        raise ValueError(f"card {card_id} não existe")
    cur = status_of(p, state(slug), card)
    if cur not in allowed:
        raise ValueError(f"o card {card_id} está '{cur}'")
    return p, card


def approve(slug: str, card_id: str, *, background: bool = False) -> dict:
    """O dono aprovou o card. A decisão vira registro (aprovacoes). Card de infraestrutura com mudança: o apply roda no
    worker (run 'aplicar', grafo aplicar -> juntar com checkpoint); com background=False (testes) roda aqui mesmo."""
    from . import aprovacoes
    card_id = card_id_of(card_id)
    p, card = _card_in(slug, card_id, "revisar")
    if _active_card(slug) == card_id:
        raise ValueError(f"o {card_id} já está sendo aplicado; espere terminar")
    _stop_app_of(slug, card_id)
    _clean_main(repo_of(p))
    s = state(slug).get(card_id, {})
    pl = s.get("iac")
    needs_apply = bool(pl and not pl.get("sem_mudanca"))
    if pl and not pl.get("ok"):
        raise ValueError("o plano da infraestrutura falhou; peça um ajuste em vez de aprovar")
    if pl and pl.get("aplicado") is False:
        raise ValueError("o apply deste código já falhou e falharia de novo do mesmo jeito; peça para refazer com o erro")
    item = aprovacoes.decidir(slug, "apply" if needs_apply else "card", card_id, True, quem="dono",
                              pedido={"titulo": card["titulo"], "tentativa": s.get("tentativa"), "mudancas": (pl or {}).get("mudancas")})
    if needs_apply and background:
        from . import runtime
        runtime.enqueue(slug, card_id, int(s.get("tentativa") or 1), tipo="aplicar")
        _notify("apply_started", slug, card)
        return view(projetos.load(slug))
    if needs_apply:
        apply_phase(slug, card_id)
    merge_phase(slug, card_id)
    aprovacoes.consumir(item)
    return view(projetos.load(slug))


def apply_phase(slug: str, card_id: str) -> None:
    """Aplica o plano revisado e registra as máquinas criadas. Levanta ValueError se não deu (nada é juntado)."""
    from . import iac, ops
    p = projetos.load(slug)
    card = next(c for c in p["cards"] if c["id"] == card_id)
    repo = repo_of(p)
    pl = state(slug).get(card_id, {}).get("iac") or {}
    from . import ferramentas
    res = ferramentas.call("iac_aplicar", projeto=slug, card=card_id)     # o apply roda no servidor de ferramentas
    falhas = list(pl.get("falhas_apply") or [])
    if not res["ok"] and "plan is stale" in res["texto"]:   # o state mudou desde o plano: refaz e pede de novo
        fresh = ferramentas.call("iac_plano", projeto=slug, card=card_id, ref=f"card/{card_id}")
        fresh["falhas_apply"] = falhas                      # nunca perde o erro de um apply anterior
        if falhas:
            fresh["saida_apply"], fresh["aplicado"] = falhas[-1], False
        _set(slug, card_id, iac=fresh)
        raise ValueError("a infraestrutura mudou desde o plano, então refiz o plano. Confira o plano novo no card "
                         "e aprove de novo (nada foi aplicado)." if fresh["ok"] else
                         "a infraestrutura mudou desde o plano e o plano novo falhou; veja no card e peça um ajuste")
    if not res["ok"]:
        falhas.append(res["texto"][-6000:])
    _set(slug, card_id, iac={**pl, "aplicado": res["ok"], "saida_apply": res["texto"][-6000:], "falhas_apply": falhas[-5:]})
    for key in ("trace_apply", "trace_id"):
        _score(slug, card_id, "apply_ok", bool(res["ok"]), comentario=None if res["ok"] else res["texto"][-400:], trace_key=key)
    if not res["ok"]:
        _notify("apply_failed", slug, card, res["texto"])
        raise ValueError("o apply falhou e nada foi juntado; veja a saída no card:\n" + res["texto"][-1500:])
    from . import alvos, ambiente
    dest = slug if ambiente.own(p, "alvos") else ambiente.GERAL    # alvo geral -> a máquina nova vale para todos
    for h in res["hosts"]:
        try:
            ops.save_host(dest, {"nome": h.get("nome"), "endereco": h.get("endereco"), "usuario": h.get("usuario", "root"),
                                 "porta": h.get("porta", 22), "papel": f"criada pelo {card_id}"})
        except (ValueError, TypeError):
            pass
    iac.drop(slug, card_id)


def replan(slug: str, card_id: str, *, background: bool = False) -> dict:
    """Roda o plano de novo sobre o código que já está na branch do card (sem refazer o card no OpenHands).
    Útil quando o plano falhou por motivo de fora do código: rede, trava do state, alvo fora do ar."""
    card_id = card_id_of(card_id)
    _card_in(slug, card_id, "revisar")
    s = state(slug).get(card_id, {})
    if not s.get("iac"):
        raise ValueError(f"o {card_id} não é um card de infraestrutura")
    if background:
        from . import runtime
        runtime.enqueue(slug, card_id, int(s.get("tentativa") or 1), tipo="replanejar")
        return view(projetos.load(slug))
    from . import ferramentas
    prev = s["iac"]
    pl = ferramentas.call("iac_plano", projeto=slug, card=card_id, ref=f"card/{card_id}")
    if prev.get("falhas_apply"):
        pl["falhas_apply"] = prev["falhas_apply"]
    _set(slug, card_id, iac=pl)
    card = next(c for c in projetos.load(slug)["cards"] if c["id"] == card_id)
    _notify("card_finished", slug, card, "revisar", f"Rodei o plano de novo.\n\nPlano da infraestrutura: {_plan_line(pl)}",
            s.get("arquivos") or [])
    return view(projetos.load(slug))


def merge_phase(slug: str, card_id: str) -> None:
    p = projetos.load(slug)
    card = next(c for c in p["cards"] if c["id"] == card_id)
    repo = repo_of(p)
    _clean_main(repo)
    _git(repo, "merge", "-q", "--no-ff", f"card/{card_id}", "-m", f"{card_id}: {card['titulo']} (aprovado pelo dono)")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "branch", "-d", f"card/{card_id}")
    _set(slug, card_id, status="feito", commit=sha, feedback="")
    n = int(state(slug).get(card_id, {}).get("tentativa") or 1)
    _score(slug, card_id, "aprovado", True)
    _score(slug, card_id, "aprovado_de_primeira", n == 1)
    _score(slug, card_id, "tentativas_ate_aprovar", n)


def redo(slug: str, card_id: str, feedback: str) -> dict:
    """Descarta a tentativa (apaga a branch) e roda de novo com o pedido de ajuste do dono."""
    feedback = (feedback or "").strip()
    if not feedback:
        raise ValueError("diga o que precisa mudar")
    card_id = card_id_of(card_id)
    p, _ = _card_in(slug, card_id, "revisar", "falhou", "pronto")    # na fila: só guarda o pedido e começa
    _stop_app_of(slug, card_id)
    _keep_attempt(repo_of(p), card_id, state(slug).get(card_id, {}).get("tentativa"))
    _score(slug, card_id, "dono_pediu_ajuste", True, comentario=feedback[:400])
    prev = state(slug).get(card_id, {}).get("iac") or {}
    if prev and not prev.get("ok"):
        feedback += f"\n\nO plano da infraestrutura da tentativa anterior falhou com:\n{prev.get('texto', '')[-1500:]}"
    elif prev.get("aplicado") is False:
        feedback += f"\n\nO apply da tentativa anterior falhou com:\n{prev.get('saida_apply', '')[-1500:]}"
    _drop_branch(repo_of(p), f"card/{card_id}")
    _set(slug, card_id, status="pronto", feedback=feedback[:4000], iac=None)
    return start(slug, card_id)


def back_to_queue(slug: str, card_id: str) -> dict:
    card_id = card_id_of(card_id)
    p, _ = _card_in(slug, card_id, "revisar", "falhou")
    _score(slug, card_id, "descartado", True)
    _stop_app_of(slug, card_id)
    _keep_attempt(repo_of(p), card_id, state(slug).get(card_id, {}).get("tentativa"))
    _drop_branch(repo_of(p), f"card/{card_id}")
    _set(slug, card_id, status="pronto", iac=None)
    return view(projetos.load(slug))


def diff(slug: str, card_id: str, limit: int = 150_000) -> str:
    p = projetos.load(slug)
    s = state(slug).get(card_id, {})
    repo = repo_of(p)
    if s.get("status") == "revisar":
        out = _git(repo, "diff", f"main...card/{card_id}")
    elif s.get("status") == "feito" and s.get("commit"):
        out = _git(repo, "diff", f"{s['commit']}^1", s["commit"])
    else:
        return ""
    return out[:limit] + ("\n\n(diff cortado: grande demais para mostrar inteiro)" if len(out) > limit else "")


def log_tail(slug: str, card_id: str, limit: int = 60_000) -> str:
    s = state(slug).get(card_id, {})
    try:
        return Path(s["log"]).read_text(errors="replace")[-limit:]
    except (KeyError, OSError):
        return ""


def activity(slug: str, card_id: str, tentativa: int | None = None) -> dict:
    """Passo a passo do OpenHands numa tentativa do card (a atual, se não disser qual)."""
    s = state(slug).get(card_id, {})
    n = tentativa or s.get("tentativa") or 0
    log = DATA_DIR / "execucoes" / slug / f"{card_id}-{int(n)}.log"
    return {"tentativa": n, "status": s.get("status"), "inicio": s.get("inicio"),
            "passos": openhands.timeline(log) if n and log.exists() else []}


def recover() -> None:
    """O painel subiu. Cards 'fazendo' que o worker conhece (run pendente/rodando) seguem com ele; só os que ficaram
    sem run nenhum (ex: rodavam no modelo antigo, em thread do painel) viram 'falhou'. Containers não são mexidos aqui:
    quem limpa órfãos é o worker ao subir."""
    from . import runtime
    folder = DATA_DIR / "projetos"
    for path in folder.glob("*.exec.json") if folder.exists() else []:
        slug = path.name[: -len(".exec.json")]
        a = runtime.active(slug)
        for cid, s in state(slug).items():
            if s.get("status") == "fazendo" and not (a and a["card"] == cid):
                try:
                    _drop_branch(PROJECTS_DIR / slug, f"card/{cid}")
                except Exception:  # noqa: BLE001
                    pass
                _finish(slug, cid, "falhou", "ficou sem execução (o worker não tinha esse card); execute de novo", [], 0.0)
