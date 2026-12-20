"""Passos SIMULADOS do card de IaC, iguais para os dois motores (LangGraph e DBOS).

O que se testa aqui é o motor de execução (retomada, pausa para aprovação, efeito que não se repete), não o modelo.
Cada passo anota em .saida/eventos.log quando roda, para contar quantas vezes cada coisa executou de verdade.
"""
import json
import os
import time
from pathlib import Path

SAIDA = Path(__file__).parent / ".saida"
LENTO = float(os.environ.get("LENTO", "4"))     # segundos de "trabalho" por passo: dá tempo de matar o processo


def _evento(motor: str, passo: str, card: str, extra: str = "") -> None:
    SAIDA.mkdir(exist_ok=True)
    with (SAIDA / "eventos.log").open("a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {motor} {card} {passo} {extra}\n".rstrip() + "\n")
        f.flush()
        os.fsync(f.fileno())


def escrever(motor: str, card: str, erro_anterior: str) -> str:
    """Faz o papel do OpenHands: escreve o código de infra. Com erro anterior, escreve a versão corrigida."""
    _evento(motor, "escrever:inicio", card, "corrigindo" if erro_anterior else "")
    time.sleep(LENTO)
    codigo = 'resource "vm" { start_on_boot = true }' if erro_anterior else 'resource "vm" { on_boot = true }'
    _evento(motor, "escrever:fim", card)
    return codigo


def planejar(motor: str, card: str, codigo: str) -> dict:
    """Faz o papel do tofu plan: o argumento on_boot não existe no provider, start_on_boot sim."""
    _evento(motor, "planejar", card)
    time.sleep(LENTO / 2)
    if "on_boot = true" in codigo and "start_on_boot" not in codigo:
        return {"ok": False, "erro": 'An argument named "on_boot" is not expected here.'}
    return {"ok": True, "criar": ["proxmox_virtual_environment_vm.app"]}


def aplicar(motor: str, card: str, plano: dict, chave: str) -> str:
    """Faz o papel do tofu apply. Idempotente por chave: se já aplicou esta chave, não aplica de novo."""
    reg = SAIDA / "aplicados.json"
    feitos = json.loads(reg.read_text()) if reg.exists() else {}
    if chave in feitos:
        _evento(motor, "aplicar:ja-aplicado", card, chave)
        return feitos[chave]
    _evento(motor, "aplicar:inicio", card, chave)
    time.sleep(LENTO)
    feitos[chave] = f"criou {', '.join(plano['criar'])}"
    reg.write_text(json.dumps(feitos, indent=2))
    _evento(motor, "aplicar:fim", card, chave)
    return feitos[chave]


def db_url(dbname: str = "leona_experimento") -> str:
    senha = os.environ["PGPASSWORD"]
    return f"postgresql://postgres:{senha}@127.0.0.1:5432/{dbname}"
