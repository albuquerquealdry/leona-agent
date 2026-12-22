"""ALVOS DE INFRAESTRUTURA: onde o time de operações cria coisas por IaC (OpenTofu).

Um alvo é uma conta/plataforma cadastrada no Ambiente do projeto (ex: o Proxmox de casa). Cada TIPO de alvo é uma entrada
em TIPOS dizendo: os campos da tela, quais são segredo, como testar a conexão, que variáveis de ambiente o OpenTofu recebe
e o que o gato precisa saber para escrever o código. Somar um tipo novo (AWS, Hetzner, ...) = uma entrada aqui.

Segredos (token, senha) ficam no cofre `runs/ops/cofre.json` (0600, fora do git) e só chegam ao container do plan/apply.
A API do painel nunca devolve um segredo: só diz se está preenchido.
"""
import json
import os
import re
from dataclasses import dataclass, field

import requests

from . import ambiente, projetos
from .config import RUNS_DIR

VAULT = RUNS_DIR / "ops" / "cofre.json"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


@dataclass(frozen=True)
class Campo:
    id: str
    label: str
    tipo: str = "texto"            # texto | segredo | sim_nao
    obrigatorio: bool = True
    exemplo: str = ""
    ajuda: str = ""
    padrao: str = ""


@dataclass(frozen=True)
class Tipo:
    id: str
    nome: str
    provider: str                  # source do provider OpenTofu
    versao: str                    # versão fixa do provider
    campos: tuple
    como_preparar: str             # o que o dono faz na plataforma antes (vai na tela)
    test: object = None            # fn(alvo, segredos) -> dict
    env: object = None             # fn(alvo, segredos) -> dict de variáveis de ambiente para o tofu
    contexto: object = None        # fn(alvo, info_do_teste) -> texto para o gato
    revisar: object = None         # fn(alvo, info, resource_changes) -> lista de problemas do plano neste alvo
    skill: str = ""                # skill com a receita deste tipo de alvo (o gato sem ela recebe o texto na tarefa)
    inventario: object = None      # fn(alvo, segredos) -> dict com o que existe no alvo agora (o gato lê antes de escrever)
    extra: dict = field(default_factory=dict)


# ---------- Proxmox ----------

def _pve(alvo: dict, segredos: dict, path: str):
    r = requests.get(f"{alvo['url'].rstrip('/')}/api2/json{path}", timeout=10, verify=alvo.get("inseguro") != "sim",
                     headers={"Authorization": f"PVEAPIToken={alvo['token_id']}={segredos.get('token_secret', '')}"})
    if r.status_code == 401:
        raise ValueError("o Proxmox recusou o token (401): confira o ID do token e o segredo")
    if r.status_code == 403:
        raise ValueError(f"o token entrou mas não tem permissão para {path} (403): confira o papel do usuário no Proxmox")
    r.raise_for_status()
    return r.json()["data"]


def _pve_test(alvo: dict, segredos: dict) -> dict:
    try:
        ver = _pve(alvo, segredos, "/version")
    except requests.exceptions.SSLError:
        raise ValueError("certificado HTTPS não confiável (o Proxmox usa um autoassinado por padrão): marque 'ignorar certificado'") from None
    except requests.RequestException as e:
        raise ValueError(f"não alcancei {alvo['url']} ({type(e).__name__})") from None
    nodes = [n["node"] for n in _pve(alvo, segredos, "/nodes")]
    if alvo["no"] not in nodes:
        raise ValueError(f"o nó {alvo['no']!r} não existe; nós que o token enxerga: {', '.join(nodes) or 'nenhum'}")
    tpl = []
    try:
        for st in _pve(alvo, segredos, f"/nodes/{alvo['no']}/storage?content=vztmpl"):
            tpl += [c["volid"] for c in _pve(alvo, segredos, f"/nodes/{alvo['no']}/storage/{st['storage']}/content?content=vztmpl")]
    except ValueError:
        pass
    used = sorted(int(x["vmid"]) for x in _pve(alvo, segredos, f"/nodes/{alvo['no']}/lxc") + _pve(alvo, segredos, f"/nodes/{alvo['no']}/qemu"))
    out = {"versao": f"Proxmox VE {ver.get('version')}", "nos": nodes, "templates": tpl, "ids_em_uso": used}
    if alvo["token_id"].startswith("root@"):
        out["aviso"] = ("o token é do root: o time tem poder total no Proxmox. Quando der, troque por um usuário só do leona "
                        "com papel limitado (veja 'Como preparar').")
    return out


PVE_REGRAS = [
    "Arquivo baixado por download_file: content_type 'import' exige file_name terminando em .qcow2, .raw ou .vmdk; "
    "'iso' aceita .iso ou .img; 'vztmpl' aceita .tar.zst, .tar.gz ou .tar.xz. A URL pode ter outro nome (ex: a imagem "
    "cloud do Ubuntu é publicada como .img e salva como .qcow2).",
    "Antes de baixar, veja em 'arquivos' se a imagem ou template já existe no storage: use o id que já está lá.",
    "Se existe uma VM marcada como template (template = true em 'maquinas'), dá para criar a VM clonando: clone { vm_id = <id do template> }.",
    "Disco de VM a partir de imagem: disk.import_from = <id em storage:import/...>; disk.file_id exige SSH no nó (o leona não tem).",
    "Container: sempre unprivileged = true; com token de API só a feature 'nesting' é permitida (keyctl e outras dão 403).",
    "Defina sempre initialization.hostname (letras minúsculas, números e hífen).",
    "Use vmid e IP que NÃO aparecem em 'maquinas'; a rede de cada bridge está em 'redes'.",
]


def _pve_inventory(alvo: dict, segredos: dict) -> dict:
    """O que existe no Proxmox agora: storages (o que aceitam e espaço), arquivos, redes, máquinas (id, nome, IP)."""
    n = alvo["no"]
    get = lambda path: _pve(alvo, segredos, path)   # noqa: E731
    out: dict = {"no": n, "regras": PVE_REGRAS}
    try:
        st = get(f"/nodes/{n}/status")
        out["recursos"] = {"cpus": (st.get("cpuinfo") or {}).get("cpus"), "memoria_livre_gb": round((st.get("memory") or {}).get("free", 0) / 1e9, 1)}
    except ValueError:
        pass
    out["storages"], out["arquivos"] = [], {}
    for x in get(f"/nodes/{n}/storage"):
        aceita = [c for c in (x.get("content") or "").split(",") if c]
        out["storages"].append({"nome": x["storage"], "tipo": x.get("type"), "aceita": aceita, "livre_gb": round((x.get("avail") or 0) / 1e9, 1)})
        for ct in ("iso", "import", "vztmpl"):
            if ct in aceita:
                files = [c["volid"] for c in get(f"/nodes/{n}/storage/{x['storage']}/content?content={ct}")]
                if files:
                    out["arquivos"].setdefault(x["storage"], {})[ct] = files
    out["redes"] = [{"bridge": b["iface"], "cidr": b.get("cidr"), "gateway": b.get("gateway")}
                    for b in get(f"/nodes/{n}/network") if b.get("type") == "bridge"]
    maquinas = []
    for kind, path in (("container", "lxc"), ("vm", "qemu")):
        for g in get(f"/nodes/{n}/{path}"):
            item = {"vmid": int(g["vmid"]), "tipo": kind, "nome": g.get("name"), "status": g.get("status"), "template": bool(g.get("template"))}
            try:
                cfg = get(f"/nodes/{n}/{path}/{g['vmid']}/config")
                net = cfg.get("net0", "") if kind == "container" else cfg.get("ipconfig0", "")
                ip = next((p.split("=", 1)[1] for p in net.split(",") if p.startswith("ip=")), None)
                item["ip"] = ip
            except ValueError:
                pass
            maquinas.append(item)
    out["maquinas"] = sorted(maquinas, key=lambda m: m["vmid"])
    return out


def _pve_env(alvo: dict, segredos: dict) -> dict:
    return {"PROXMOX_VE_ENDPOINT": alvo["url"].rstrip("/") + "/", "PROXMOX_VE_INSECURE": "true" if alvo.get("inseguro") == "sim" else "false",
            "PROXMOX_VE_API_TOKEN": f"{alvo['token_id']}={segredos.get('token_secret', '')}"}


def _pve_context(alvo: dict, info: dict | None) -> str:
    out = [f"Proxmox VE em {alvo['url']} (nó {alvo['no']}), provider OpenTofu bpg/proxmox {PROXMOX.versao}.",
           f"Storage para discos: {alvo.get('storage') or 'local-lvm'}; bridge de rede: {alvo.get('bridge') or 'vmbr0'}."]
    if info:
        out.append("Templates de container disponíveis: " + (", ".join(info["templates"][:20]) if info.get("templates") else
                   "NENHUM (se precisar, baixe no código com proxmox_virtual_environment_download_file)"))
        if info.get("ids_em_uso"):
            out.append("IDs (vmid) já em uso, não reutilize: " + ", ".join(map(str, info["ids_em_uso"])))
    out.append("Como criar VM e container aqui: siga a skill 'Proxmox: VM e container' (receita testada neste ambiente).")
    if alvo.get("notas"):
        out.append(f"Notas do dono: {alvo['notas']}")
    return "\n".join(out)


def _url_status(url: str) -> int | None:
    """Status HTTP do endereço (HEAD, seguindo redirecionamento). None se não deu para saber (rede): não barra o plano."""
    try:
        r = requests.head(url, allow_redirects=True, timeout=10)
        if r.status_code == 405:                     # servidor que não aceita HEAD
            r = requests.get(url, stream=True, timeout=10)
            r.close()
        return r.status_code
    except requests.RequestException:
        return None


def _pve_review(alvo: dict, info: dict | None, changes: list) -> list[str]:
    """Arquivos (template/imagem) citados literalmente no plano precisam existir no Proxmox, senão o apply falha."""
    if info is None:
        return []
    have = set(info.get("templates") or [])
    out = []
    for rc in changes:
        after = (rc.get("change") or {}).get("after") or {}
        for os_ in after.get("operating_system") or []:
            tpl = os_.get("template_file_id")
            if isinstance(tpl, str) and tpl and tpl not in have:
                out.append(f"{rc['address']} usa o template {tpl}, que não existe no Proxmox ({alvo['nome']}). "
                           f"Templates que existem: {', '.join(sorted(have)) or 'nenhum'}. Baixe no código com "
                           "proxmox_virtual_environment_download_file (content_type = \"vztmpl\") e use o id dele.")
        if rc.get("type") in ("proxmox_virtual_environment_download_file", "proxmox_download_file"):
            ext_ok = {"import": (".qcow2", ".raw", ".vmdk"), "iso": (".iso", ".img"), "vztmpl": (".tar.zst", ".tar.gz", ".tar.xz")}
            ct, fname = after.get("content_type"), after.get("file_name")
            if ct in ext_ok and isinstance(fname, str) and fname and not fname.endswith(ext_ok[ct]):
                out.append(f"{rc['address']} salva '{fname}' como {ct}: o Proxmox exige nome terminando em "
                           f"{' ou '.join(ext_ok[ct])} para esse tipo (400). Troque o file_name (a URL pode continuar igual).")
            url = after.get("url")
            if isinstance(url, str) and url.startswith("http"):
                code = _url_status(url)
                if code and code >= 400:
                    out.append(f"{rc['address']} vai baixar {url}, mas esse endereço responde {code}: o apply falharia no meio "
                               "(depois de já ter apagado o que o plano apaga). Corrija a URL (imagem cloud do Ubuntu termina em .img).")
        if rc.get("type") in ("proxmox_virtual_environment_container", "proxmox_virtual_environment_vm") \
                and "update" in ((rc.get("change") or {}).get("actions") or []):
            before = (rc.get("change") or {}).get("before") or {}
            h_before = next((i.get("hostname") for i in before.get("initialization") or [] if i.get("hostname")), None)
            h_after = next((i.get("hostname") for i in after.get("initialization") or [] if i.get("hostname")), None)
            if h_before and not h_after:
                out.append(f"{rc['address']} vai apagar o hostname ({h_before!r} -> vazio): o Proxmox recusa (400). O código "
                           f"precisa definir initialization {{ hostname = \"...\" }} (ex: o nome atual ou um nome válido).")
        if rc.get("type") == "proxmox_virtual_environment_container":
            feats = [k for f in after.get("features") or [] for k, v in f.items() if v is True]
            if not after.get("unprivileged") and feats:
                out.append(f"{rc['address']} é um container PRIVILEGIADO (falta unprivileged = true) com features ({', '.join(feats)}): "
                           "o Proxmox só deixa o root logado criar isso, com token dá 403. Use unprivileged = true.")
            extra = [k for k in feats if k != "nesting"]
            if extra:
                out.append(f"{rc['address']} usa features {', '.join(extra)}: com token de API o Proxmox só permite 'nesting' "
                           "(o resto dá 403). Tire essas features; para serviço simples instale direto no container (apt), "
                           "e se precisar de Docker use uma VM.")
        for d in after.get("disk") or []:
            fid = d.get("file_id")
            if isinstance(fid, str) and (":iso/" in fid or ":import/" in fid):
                out.append(f"{rc['address']} usa disk.file_id = {fid}: isso exige SSH no nó do Proxmox (o leona não tem) e a VM "
                           "nasce sem disco. Use disk.import_from com um download_file de content_type \"import\" (.qcow2).")
    return out


PROXMOX = Tipo(
    id="proxmox", nome="Proxmox VE", provider="bpg/proxmox", versao="0.127.0",
    campos=(
        Campo("url", "Endereço da API", exemplo="https://10.0.0.50:8006"),
        Campo("no", "Nó", exemplo="pve", ajuda="o nome do nó no Proxmox (aparece na árvore da esquerda)"),
        Campo("token_id", "ID do token", exemplo="leona@pve!leona", ajuda="usuário@realm!nome-do-token"),
        Campo("token_secret", "Segredo do token", tipo="segredo", ajuda="aparece uma vez só, quando você cria o token"),
        Campo("inseguro", "Ignorar certificado HTTPS (autoassinado)", tipo="sim_nao", obrigatorio=False, padrao="sim"),
        Campo("storage", "Storage dos discos", obrigatorio=False, exemplo="local-lvm"),
        Campo("bridge", "Bridge de rede", obrigatorio=False, exemplo="vmbr0"),
        Campo("notas", "O que o time precisa saber", obrigatorio=False,
              exemplo="rede 10.0.0.0/24, gateway 10.0.0.1; IPs livres de 10.0.0.60 a 10.0.0.90; containers não privilegiados"),
    ),
    como_preparar=("No Proxmox (Datacenter > Permissions): 1) crie o usuário leona@pve; 2) crie um papel só com o que o time precisa "
                   "(ex: VM.Allocate, VM.Config.*, VM.PowerMgmt, VM.Audit, Datastore.AllocateSpace, Datastore.Audit, SDN.Use, "
                   "Sys.Audit) e dê ao usuário no nó/storage que ele pode usar; 3) em API Tokens, crie um token para leona@pve "
                   "(desmarque 'Privilege Separation' ou dê o mesmo papel ao token) e cole o ID e o segredo aqui. Nunca use o root."),
    test=_pve_test, env=_pve_env, contexto=_pve_context, revisar=_pve_review, skill="proxmox-vm-e-container", inventario=_pve_inventory,
)

TIPOS = {t.id: t for t in (PROXMOX,)}


# ---------- cofre ----------

def _vault() -> dict:
    return json.loads(VAULT.read_text()) if VAULT.exists() else {}


def _save_vault(data: dict) -> None:
    VAULT.parent.mkdir(parents=True, exist_ok=True)
    VAULT.write_text(json.dumps(data, indent=2))
    os.chmod(VAULT, 0o600)


def secrets_of(slug: str, nome: str) -> dict:
    v = _vault()
    return v.get(slug, {}).get(nome) or v.get(ambiente.GERAL, {}).get(nome, {})


# ---------- inventário ----------

def alvos(p: dict) -> list[dict]:
    return ambiente.merged(p, "alvos")


def alvo_of(p: dict, nome: str) -> dict:
    for a in alvos(p):
        if a["nome"] == nome:
            return a
    raise ValueError(f"alvo {nome!r} não existe neste projeto nem no ambiente geral")


def public(p: dict) -> list[dict]:
    """Alvos para a tela: sem segredo, só se cada um está preenchido."""
    out = []
    for a in alvos(p):
        t = TIPOS.get(a["tipo"])
        secrets = [c.id for c in t.campos if c.tipo == "segredo"] if t else []
        have = secrets_of(p["slug"] if a.get("origem") != "geral" else ambiente.GERAL, a["nome"])
        out.append({**a, "segredos_ok": {s: bool(have.get(s)) for s in secrets}})
    return out


def tipos_view() -> list[dict]:
    return [{"id": t.id, "nome": t.nome, "provider": f"{t.provider} {t.versao}", "como_preparar": t.como_preparar,
             "campos": [c.__dict__ for c in t.campos]} for t in TIPOS.values()]


def save(slug: str, body: dict) -> dict:
    tipo = TIPOS.get(str(body.get("tipo", "")))
    if not tipo:
        raise ValueError(f"tipo de alvo desconhecido; tipos: {', '.join(TIPOS)}")
    nome = str(body.get("nome", "")).strip().lower()
    if not NAME.match(nome):
        raise ValueError("nome do alvo: letras minúsculas, números e hífen (ex: proxmox-casa)")
    p = ambiente.ctx(slug)
    old = next((a for a in ambiente.own(p, "alvos") if a["nome"] == nome), {})
    vault = _vault()
    mine = vault.setdefault(slug, {}).setdefault(nome, {})
    item = {"nome": nome, "tipo": tipo.id}
    for c in tipo.campos:
        v = str(body.get(c.id, "") or "").strip()
        if c.tipo == "segredo":
            if v:
                if any(ch.isspace() for ch in v) or len(v) > 500:
                    raise ValueError(f"{c.label}: sem espaços nem quebras de linha")
                mine[c.id] = v
            elif c.obrigatorio and not mine.get(c.id):
                raise ValueError(f"preencha {c.label}")
            continue
        if c.tipo == "sim_nao":
            v = "sim" if v in ("sim", "true", "1", "on") else ("nao" if v else old.get(c.id, c.padrao or "nao"))
        if c.obrigatorio and not v:
            raise ValueError(f"preencha {c.label}")
        if "\n" in v and c.id != "notas":
            raise ValueError(f"{c.label}: uma linha só")
        item[c.id] = v[:1000]
    if tipo.id == "proxmox" and not re.match(r"^https://[A-Za-z0-9.\-]+(:\d+)?/?$", item["url"]):
        raise ValueError("endereço da API: https://IP-ou-nome:8006")
    amb = p.setdefault("ambiente", {"hosts": []})
    amb["alvos"] = [a for a in ambiente.own(p, "alvos") if a["nome"] != nome] + [item]
    ambiente.save_ctx(p)
    _save_vault(vault)
    return item


def remove(slug: str, nome: str) -> None:
    p = ambiente.ctx(slug)
    if not any(a["nome"] == nome for a in ambiente.own(p, "alvos")):
        alvo_of(p, nome)
        raise ValueError(f"o alvo {nome} é do ambiente geral; remova pela tela Ambiente")
    p["ambiente"]["alvos"] = [a for a in ambiente.own(p, "alvos") if a["nome"] != nome]
    ambiente.save_ctx(p)
    vault = _vault()
    vault.get(slug, {}).pop(nome, None)
    _save_vault(vault)


INFO: dict[str, dict] = {}     # f"{slug}/{alvo}" -> último teste ok (templates, ids em uso) para contar ao gato


def test(slug: str, nome: str) -> dict:
    p = ambiente.ctx(slug)
    a = alvo_of(p, nome)
    info = TIPOS[a["tipo"]].test(a, secrets_of(slug, nome))
    INFO[f"{slug}/{nome}"] = info
    return {"ok": True, **info}


def env_for(slug: str) -> dict:
    """Variáveis de ambiente de TODOS os alvos do projeto, para o container do plan/apply."""
    p = ambiente.ctx(slug)
    env = {}
    for a in alvos(p):
        env.update(TIPOS[a["tipo"]].env(a, secrets_of(slug, a["nome"])))
    return env


def context_for(slug: str) -> str:
    p = ambiente.ctx(slug)
    parts = []
    for a in alvos(p):
        t = TIPOS[a["tipo"]]
        info = INFO.get(f"{slug}/{a['nome']}")
        if info is None:
            try:
                info = t.test(a, secrets_of(slug, a["nome"]))
                INFO[f"{slug}/{a['nome']}"] = info
            except Exception:  # noqa: BLE001
                info = None
        parts.append(f"- alvo {a['nome']} ({t.nome}):\n  " + t.contexto(a, info).replace("\n", "\n  "))
    return "\n".join(parts)


def providers_for(slug: str) -> dict[str, tuple[str, str]]:
    """{nome_local: (source, versão)} dos providers que o código do projeto pode usar."""
    out = {}
    for a in alvos(ambiente.ctx(slug)):
        t = TIPOS[a["tipo"]]
        out[t.id] = (t.provider, t.versao)
    return out


def review_plan(slug: str, changes: list) -> list[str]:
    p = ambiente.ctx(slug)
    out = []
    for a in alvos(p):
        t = TIPOS[a["tipo"]]
        if not t.revisar:
            continue
        info = INFO.get(f"{slug}/{a['nome']}")
        if info is None:
            try:
                info = t.test(a, secrets_of(slug, a["nome"]))
                INFO[f"{slug}/{a['nome']}"] = info
            except Exception:  # noqa: BLE001
                info = None
        out += t.revisar(a, info, changes)
    return out


def skills_for(slug: str) -> list[str]:
    """Skills com as receitas dos tipos de alvo que o projeto usa (ex: proxmox-vm-e-container)."""
    return list(dict.fromkeys(TIPOS[a["tipo"]].skill for a in alvos(ambiente.ctx(slug)) if TIPOS[a["tipo"]].skill))


def inventory(slug: str, nome: str) -> dict:
    p = ambiente.ctx(slug)
    a = alvo_of(p, nome)
    t = TIPOS[a["tipo"]]
    if not t.inventario:
        return {}
    owner = slug if any(x["nome"] == nome for x in ambiente.own(p, "alvos")) else ambiente.GERAL
    return t.inventario(a, secrets_of(owner, nome))
