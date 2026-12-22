"""CAPACIDADES: o que cada gato pode fazer, marcado na tela (substitui o "se a especialidade é sre/redes").

Cada capacidade liga um conjunto de ferramentas no chat do gato (e o contexto de IaC no card). As perigosas mexem em
infraestrutura de verdade. Gato sem nenhuma marcada herda o padrão da especialidade (os gatos antigos não mudam).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Capacidade:
    id: str
    label: str
    resumo: str
    ferramentas: tuple
    perigosa: bool = False


CAPACIDADES = (
    Capacidade("cards", "Cuida dos próprios cards", "começa, refaz e junta (com seu pedido) os cards dele", ("executar", "pedir_ajuste", "aprovar")),
    Capacidade("rodar_local", "Roda o app local", "sobe o app do card para você ver no navegador", ("rodar_local", "parar_local")),
    Capacidade("maquinas", "Comandos em máquina", "diagnóstico e manutenção por SSH; perigoso só com seu OK",
               ("rodar_comando", "testar_conexao"), perigosa=True),
    Capacidade("iac", "Infra como código", "consulta os alvos e cria cards de OpenTofu (aplica só com sua aprovação)",
               ("consultar_alvo", "testar_alvo", "criar_card_iac"), perigosa=True),
    Capacidade("deploy", "Implanta apps", "leva a main aprovada para uma máquina (docker compose), sempre com seu OK",
               ("implantar",), perigosa=True),
)
BY_ID = {c.id: c for c in CAPACIDADES}
OPS_PADRAO = ("cards", "maquinas", "iac", "deploy")
DEV_PADRAO = ("cards", "rodar_local")


def of(agent) -> list[str]:
    """As capacidades do gato: as marcadas, ou o padrão da especialidade."""
    marked = [c for c in (getattr(agent, "capacidades", None) or []) if c in BY_ID]
    if marked:
        return marked
    from .agents import OPS
    return list(OPS_PADRAO if agent.especialidade in OPS else DEV_PADRAO)


def has(agent, cap: str) -> bool:
    return cap in of(agent)


def tools_allowed(agent) -> set[str]:
    return {t for c in of(agent) for t in BY_ID[c].ferramentas}


def view() -> list[dict]:
    return [{"id": c.id, "label": c.label, "resumo": c.resumo, "perigosa": c.perigosa} for c in CAPACIDADES]
