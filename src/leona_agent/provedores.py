"""Providers e modelos do gateway, editáveis pelo painel.

A fonte da verdade continua sendo `infra/gateway/config.yaml` (versionado): o painel só reescreve o trecho entre os
marcadores `# >>> modelos` e `# <<< modelos` e reinicia o LiteLLM. Os gatos (chat e OpenHands) pedem o modelo pelo
NOME do catálogo, então trocar ou somar provider não mexe neles.

As chaves dos providers ficam em `infra/.env` (0600, ignorado pelo git). O dono cola a chave na tela Modelos: o painel
confere no próprio provider, grava e reinicia o gateway; a API nunca devolve o valor, só se está configurada.
"""
import re
import subprocess
import time

import requests
import yaml

from .config import GATEWAY_KEY, GATEWAY_URL, ROOT

INFRA = ROOT / "infra"
CONFIG = INFRA / "gateway" / "config.yaml"
ENV_FILE = INFRA / ".env"
START, END = "  # >>> modelos (gerenciado pelo painel: tela Modelos)", "  # <<< modelos"
FB_START, FB_END = "    # >>> reservas (gerenciado pelo painel: tela Modelos)", "    # <<< reservas"
_GW = GATEWAY_URL.rsplit("/v1", 1)[0]

# Para somar um provider: uma entrada aqui + a variável no docker-compose.yml (serviço litellm) e no .env.example.
PROVIDERS = {
    "gemini": {"nome": "Google Gemini", "prefixo": "gemini/", "chave": "GEMINI_API_KEY",
               "onde": "https://aistudio.google.com/apikey",
               "testar": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", "x-goog-api-key"),
               "ajuda": "id do modelo como o Google chama, ex: gemini-2.5-flash"},
    "openrouter": {"nome": "OpenRouter", "prefixo": "openrouter/", "chave": "OPENROUTER_API_KEY",
                   "onde": "https://openrouter.ai/keys",
                   "testar": ("https://openrouter.ai/api/v1/key", "Authorization"),
                   "ajuda": "id do OpenRouter, ex: z-ai/glm-5.3:free (os que terminam em :free não cobram)",
                   "catalogo": "https://openrouter.ai/api/v1/models"},
}
NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{1,48}$")
SECRET = re.compile(r"^[A-Za-z0-9_\-.:]{10,300}$")
_env_dirty = False      # chave mudou no .env e o gateway ainda não foi recriado


def _text() -> str:
    return CONFIG.read_text()


def _region(text: str, start: str = START, end: str = END) -> tuple[int, int]:
    a, b = text.find(start), text.find(end)
    if a < 0 or b < a:
        raise RuntimeError(f"marcadores '{start.strip()}' não encontrados em {CONFIG}")
    return a + len(start) + 1, b


def models() -> list[dict]:
    """Modelos gerenciados: [{nome, provider, id, gratis}] na ordem do arquivo."""
    a, b = _region(_text())
    items = yaml.safe_load(_text()[a:b]) or []
    out = []
    for it in items:
        full = it["litellm_params"]["model"]
        prov = next((k for k, p in PROVIDERS.items() if full.startswith(p["prefixo"])), "outro")
        mid = full[len(PROVIDERS[prov]["prefixo"]):] if prov in PROVIDERS else full
        out.append({"nome": it["model_name"], "provider": prov, "id": mid, "gratis": mid.endswith(":free") or mid == "free"})
    return out


def _write(items: list[dict]) -> None:
    blocks = []
    for m in items:
        p = PROVIDERS[m["provider"]]
        blocks.append(f"  - model_name: {m['nome']}\n    litellm_params:\n      model: {p['prefixo']}{m['id']}\n"
                      f"      api_key: os.environ/{p['chave']}\n")
    text = _text()
    a, b = _region(text)
    CONFIG.write_text(text[:a] + "".join(blocks) + text[b:])   # mesmo inode: o bind mount do container enxerga


def _fallbacks() -> list[dict]:
    return (yaml.safe_load(_text()).get("router_settings") or {}).get("fallbacks") or []


def reserves() -> dict[str, str]:
    """modelo -> reserva (o gateway desvia para ela quando o modelo falha: 429, 503, timeout)."""
    out = {}
    for rule in _fallbacks():
        for k, v in rule.items():
            if v:
                out[k] = v[0]
    return out


def set_reserve(name: str, reserve: str | None) -> dict:
    """Define (ou tira, com vazio) a reserva de um modelo. Escreve só o trecho entre os marcadores de reservas."""
    names = {m["nome"] for m in models()}
    if name not in names:
        raise FileNotFoundError(f"modelo {name} não existe")
    if reserve and (reserve not in names or reserve == name):
        raise ValueError("a reserva precisa ser outro modelo da lista")
    rules = reserves()
    if reserve:
        rules[name] = reserve
    else:
        rules.pop(name, None)
    text = _text()
    a, b = _region(text, FB_START, FB_END)
    CONFIG.write_text(text[:a] + "".join(f"    - {k}: [{v}]\n" for k, v in rules.items()) + text[b:])
    return {"ok": True}


def key_set(var: str) -> bool:
    """A variável está preenchida em infra/.env? Só responde sim/não."""
    if not ENV_FILE.exists():
        return False
    for line in ENV_FILE.read_text().splitlines():
        k, _, v = line.partition("=")
        if k.strip() == var:
            return bool(v.strip().strip('"').strip("'"))
    return False


def providers() -> list[dict]:
    return [{"id": k, "nome": p["nome"], "chave": p["chave"], "chave_ok": key_set(p["chave"]), "ajuda": p["ajuda"],
             "onde": p.get("onde", ""), "tem_catalogo": "catalogo" in p} for k, p in PROVIDERS.items()]


def check_key(provider: str, value: str) -> None:
    """Pergunta ao próprio provider se a chave vale (a chave só vai para o dono dela, no cabeçalho)."""
    url, header = PROVIDERS[provider]["testar"]
    try:
        r = requests.get(url, headers={header: f"Bearer {value}" if header == "Authorization" else value}, timeout=15)
    except requests.RequestException as e:
        raise ValueError(f"não consegui falar com {PROVIDERS[provider]['nome']} para conferir a chave ({type(e).__name__})") from None
    if r.status_code in (401, 403) or (r.status_code == 400 and "key" in r.text.lower()):
        raise ValueError(f"{PROVIDERS[provider]['nome']} recusou a chave ({r.status_code}). Confira se copiou inteira.")
    if not r.ok:
        raise ValueError(f"{PROVIDERS[provider]['nome']} respondeu {r.status_code} ao conferir a chave")


def set_key(provider: str, value: str, busy: bool) -> dict:
    """Grava (ou apaga, com valor vazio) a chave do provider em infra/.env e recria o gateway."""
    global _env_dirty
    if provider not in PROVIDERS:
        raise ValueError(f"provider desconhecido: {provider}")
    value = (value or "").strip()
    if value and not SECRET.match(value):
        raise ValueError("isso não parece uma chave (sem espaços nem quebras de linha)")
    if value:
        check_key(provider, value)
    else:
        users = sorted({u for m in models() if m["provider"] == provider for u in _in_use(m["nome"])})
        if users:
            raise ValueError(f"sem essa chave os modelos de {PROVIDERS[provider]['nome']} param, e estão em uso por: {', '.join(users)}")
    var = PROVIDERS[provider]["chave"]
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    out, done = [], False
    for line in lines:
        if line.partition("=")[0].strip() == var:
            line, done = f"{var}={value}", True
        out.append(line)
    if not done:
        out.append(f"{var}={value}")
    ENV_FILE.write_text("\n".join(out) + "\n")
    ENV_FILE.chmod(0o600)
    _env_dirty = True
    if busy:
        return {"ok": True, "aviso": "Chave salva. Tem card rodando, então o gateway não foi reiniciado: clique em Aplicar quando ele terminar."}
    apply(False)
    return {"ok": True, "aviso": "Chave salva e conferida; gateway reiniciado." if value else "Chave removida; gateway reiniciado."}


def catalog(provider: str, only_free: bool = True) -> list[dict]:
    """Catálogo público do provider (OpenRouter não precisa de chave para listar)."""
    p = PROVIDERS.get(provider) or {}
    if "catalogo" not in p:
        return []
    data = requests.get(p["catalogo"], timeout=15).json()["data"]
    out = []
    for m in data:
        price = m.get("pricing") or {}
        free = m["id"].endswith(":free") or (price.get("prompt") == "0" and price.get("completion") == "0")
        if only_free and not free:
            continue
        if "text" not in ((m.get("architecture") or {}).get("output_modalities") or ["text"]):
            continue    # modelos de música/imagem não servem para os gatos
        out.append({"id": m["id"], "nome": m.get("name") or m["id"], "contexto": m.get("context_length"),
                    "ferramentas": "tools" in (m.get("supported_parameters") or []), "gratis": free,
                    "sugestao": suggest_name(provider, m["id"])})
    return sorted(out, key=lambda m: (not m["ferramentas"], m["id"]))


def suggest_name(provider: str, mid: str) -> str:
    base = mid.split("/")[-1].replace(":free", "-free").lower()
    base = re.sub(r"[^a-z0-9.-]+", "-", base).strip("-")
    return f"{'or' if provider == 'openrouter' else provider}-{base}"[:48]


def _in_use(name: str) -> list[str]:
    from . import agents
    users = [a.name for a in agents.list_agents() if a.model == name]
    if any(name in rule or name in sum(rule.values(), []) for rule in _fallbacks()):
        users.append("fallbacks do gateway (router_settings)")
    return users


def add(body: dict) -> dict:
    provider, mid = str(body.get("provider", "")), str(body.get("id", "")).strip()
    if provider not in PROVIDERS:
        raise ValueError(f"provider desconhecido: {provider}")
    if not mid or any(c.isspace() for c in mid):
        raise ValueError("informe o id do modelo (sem espaços)")
    name = str(body.get("nome") or suggest_name(provider, mid)).strip().lower()
    if not NAME.match(name) or name == "mock":
        raise ValueError("nome inválido: use letras minúsculas, números, ponto e hífen (2 a 49)")
    items = models()
    if any(m["nome"] == name for m in items):
        raise ValueError(f"já existe um modelo chamado {name}")
    items.append({"nome": name, "provider": provider, "id": mid})
    _write(items)
    return {"ok": True, "nome": name, "aviso": "" if key_set(PROVIDERS[provider]["chave"]) else
            f"Falta a chave: coloque {PROVIDERS[provider]['chave']}=... em infra/.env antes de aplicar."}


def remove(name: str) -> dict:
    users = _in_use(name)
    if users:
        raise ValueError(f"{name} está em uso por: {', '.join(users)}. Troque o modelo deles antes.")
    items = models()
    if not any(m["nome"] == name for m in items):
        raise FileNotFoundError(f"modelo {name} não existe")
    _write([m for m in items if m["nome"] != name])
    return {"ok": True}


def live() -> list[str]:
    """O que o gateway está servindo agora (pode estar atrás do arquivo até aplicar)."""
    r = requests.get(f"{_GW}/v1/models", headers={"Authorization": f"Bearer {GATEWAY_KEY}"}, timeout=10)
    r.raise_for_status()
    return [m["id"] for m in r.json()["data"]]


def apply(busy: bool) -> dict:
    """Recria o container do LiteLLM (relê o config e pega chaves novas do .env) e espera ficar de pé."""
    if busy:
        raise ValueError("tem card sendo feito agora; reiniciar o gateway cortaria o OpenHands no meio. Aplique quando terminar.")
    r = subprocess.run(["docker", "compose", "up", "-d", "--force-recreate", "--no-deps", "litellm"],
                       cwd=INFRA, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout)[-600:])
    global _env_dirty
    _env_dirty = False
    end = time.time() + 120
    while time.time() < end:
        try:
            if requests.get(f"{_GW}/health/liveliness", timeout=3).ok:
                try:   # chave de gato salva enquanto o gateway reiniciava ficou com a lista velha de modelos
                    from . import keys
                    keys.sync_all()
                except Exception:  # noqa: BLE001
                    pass
                return {"ok": True, "servindo": live()}
        except requests.RequestException:
            pass
        time.sleep(3)
    raise RuntimeError("o gateway não voltou em 2 min; veja docker compose logs litellm na pasta infra/")


def view() -> dict:
    try:
        serving = live()
    except Exception:  # noqa: BLE001
        serving = None
    items = models()
    rs = reserves()
    for m in items:
        m["reserva"] = rs.get(m["nome"])
        m["em_uso"] = _in_use(m["nome"])
        m["no_ar"] = serving is not None and m["nome"] in serving
    return {"providers": providers(), "modelos": items, "gateway_ok": serving is not None,
            "pendente": _env_dirty or serving is not None and {m["nome"] for m in items} != {s for s in serving if s != "mock"}}
