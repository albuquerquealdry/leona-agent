"""Card de IaC em DBOS (workflow durável no Postgres). PydanticAI entraria DENTRO do passo 'escrever' (o agente);
aqui o que se compara é o motor de execução, então os passos são os mesmos simulados do LangGraph.

Uso:
  python dbos_card.py worker            sobe o executor: retoma sozinho os workflows pendentes e fica atendendo
  python dbos_card.py iniciar C7        começa o card (no worker que estiver rodando neste processo)
  python dbos_card.py aprovar C7        manda a aprovação (de fora, por DBOSClient), mesmo com o worker desligado
  python dbos_card.py estado C7
"""
import sys
import time

from dbos import DBOS, DBOSClient, DBOSConfig, SetWorkflowID

import passos

M = "dbos"
SEMANA = 7 * 24 * 3600

config: DBOSConfig = {"name": "leona-experimento", "system_database_url": passos.db_url(), "console_log_level": "WARNING"}


@DBOS.step()
def escrever(card: str, erro: str) -> str:
    return passos.escrever(M, card, erro)


@DBOS.step()
def planejar(card: str, codigo: str) -> dict:
    return passos.planejar(M, card, codigo)


@DBOS.step()
def aplicar(card: str, plano: dict) -> str:
    return passos.aplicar(M, card, plano, chave=f"dbos-{card}")


@DBOS.workflow()
def card_iac(card: str) -> str:
    erro, correcoes = "", 0
    while True:
        codigo = escrever(card, erro)
        plano = planejar(card, codigo)
        if plano["ok"]:
            break
        erro, correcoes = plano["erro"], correcoes + 1
        if correcoes > 1:
            return "desisti: plano falhou depois da correção"
    DBOS.set_event("status", "esperando aprovação")
    resposta = DBOS.recv("aprovacao", timeout_seconds=SEMANA)    # pausa durável: pode esperar dias
    if not resposta or not resposta.get("ok"):
        return "recusado"
    DBOS.set_event("status", "aplicando")
    return aplicar(card, plano)


def main() -> None:
    cmd, card = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
    if cmd in ("aprovar", "estado"):
        client = DBOSClient(system_database_url=passos.db_url())
        if cmd == "aprovar":
            client.send(card, {"ok": True}, "aprovacao", idempotency_key=f"aprovacao-{card}")   # vale uma vez só
            print(f"[{M}] {card}: aprovação registrada")
        else:
            h = client.retrieve_workflow(card)
            print({"status": h.get_status().status, "evento": client.get_event(card, "status", timeout_seconds=0)})
        return
    DBOS(config=config)
    DBOS.launch()                    # aqui o DBOS procura workflows pendentes deste app e retoma sozinho
    if cmd == "iniciar":
        with SetWorkflowID(card):
            DBOS.start_workflow(card_iac, card)
        print(f"[{M}] {card}: iniciado")
    print(f"[{M}] worker no ar (Ctrl+C para sair)")
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
