import pytest

from leona_agent import agents, alvos, ambiente, ops, projetos

PVE = {"tipo": "proxmox", "nome": "proxmox-casa", "url": "https://10.0.0.50:8006", "no": "bee",
       "token_id": "leona@pve!leona", "token_secret": "segredo-geral-123", "inseguro": "sim", "notas": "rede 10.0.0.0/24"}


def test_general_environment_is_inherited_by_every_project(team):
    p = projetos.new("Qualquer", "mapa")
    alvos.save(ambiente.GERAL, PVE)
    ops.save_host(ambiente.GERAL, {"nome": "vm-grafana", "endereco": "10.0.0.70", "usuario": "ubuntu"})
    p = projetos.load(p["slug"])
    a = alvos.public(p)
    assert [(x["nome"], x["origem"]) for x in a] == [("proxmox-casa", "geral")] and a[0]["segredos_ok"] == {"token_secret": True}
    assert "segredo-geral" not in str(a) and "segredo-geral" not in str(projetos.load(p["slug"]))
    assert alvos.env_for(p["slug"])["PROXMOX_VE_API_TOKEN"].endswith("segredo-geral-123")     # o plano do projeto enxerga
    assert ops.host_of(p, "vm-grafana")["endereco"] == "10.0.0.70"
    with pytest.raises(ValueError, match="ambiente geral"):
        alvos.remove(p["slug"], "proxmox-casa")                 # não se remove o que é geral de dentro do projeto
    alvos.save(p["slug"], {**PVE, "url": "https://10.0.0.99:8006", "token_secret": "do-projeto-456"})   # mesmo nome: o do projeto vale
    a = alvos.public(projetos.load(p["slug"]))
    assert len(a) == 1 and a[0]["url"] == "https://10.0.0.99:8006" and "origem" not in a[0]
    assert alvos.env_for(p["slug"])["PROXMOX_VE_API_TOKEN"].endswith("do-projeto-456")


def test_avulso_project_exists_and_ops_cat_can_take_a_task(team, monkeypatch):
    from leona_agent import chat
    agents.save_agent(agents.validate(dict(name="jujuba", nick="Jujuba", especialidade="sre", model="m")))
    assert ambiente.ensure_avulso() == ambiente.AVULSO
    assert ambiente.ensure_avulso() == ambiente.AVULSO                # idempotente
    p = projetos.load(ambiente.AVULSO)
    assert p["etapa"] == "pronto" and p["cards"] == []
    alvos.save(ambiente.GERAL, PVE)
    jujuba = agents.load_agent("jujuba")
    prompt = chat.system_for(p, jujuba)
    assert "proxmox-casa" in prompt                                   # enxerga o Proxmox geral sem estar no projeto
    call = chat.make_call_tool(ambiente.AVULSO, jujuba, "sobe um grafana num container no proxmox", [])
    r = call("criar_card_iac", {"titulo": "Grafana em container", "descricao": "LXC com grafana", "criterios": ["grafana responde na 3000"]})
    assert r.startswith("card C1 criado"), r
    p = projetos.load(ambiente.AVULSO)
    assert p["cards"][0]["responsavel"] == "jujuba" and p["etapa"] == "pronto"
