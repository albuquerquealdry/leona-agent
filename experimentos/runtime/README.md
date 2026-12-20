# Experimento: LangGraph x DBOS para o runtime do leona (2026-12-20)

Mesmo card de IaC (escrever → plano com 1 autocorreção → aprovação → apply) nos dois motores, com passos
SIMULADOS (`passos.py`: sem modelo, sem OpenHands, sem Proxmox) e o Postgres do `infra/` num banco separado
(`leona_experimento`). Versões fixas: langgraph 1.3.5, langgraph-checkpoint-postgres 3.3.0, dbos 3.9.0
(pydantic-ai-slim 2.83.0 instalado; no DBOS ele entraria dentro do passo "escrever", não foi preciso para testar o motor).

## Como rodar

```sh
cd experimentos/runtime
uv venv -p 3.12 .venv && VIRTUAL_ENV=.venv uv pip install langgraph==1.3.5 langgraph-checkpoint-postgres==3.3.0 \
  "psycopg[binary]==3.3.10" dbos==3.9.0 pydantic-ai-slim==2.83.0
export PGPASSWORD=...   # o POSTGRES_PASSWORD de infra/.env
.venv/bin/python lg_card.py iniciar LG1 ; .venv/bin/python lg_card.py worker ; .venv/bin/python lg_card.py aprovar LG1
.venv/bin/python dbos_card.py iniciar DB1 ; .venv/bin/python dbos_card.py aprovar DB1 ; .venv/bin/python dbos_card.py worker
```

`.saida/eventos.log` conta quantas vezes cada passo rodou de verdade.

## Resultados

| Teste | LangGraph | DBOS |
|---|---|---|
| `kill -9` no meio da correção, subir de novo | retomou no passo interrompido; o 1º "escrever" e o 1º plano NÃO repetiram | igual |
| Quem relança o que morreu | nós (tabela `lg_runs` + `worker`, ~15 linhas) | o próprio `DBOS.launch()` |
| Aprovação depois de reiniciar o processo | ok (`Command(resume=...)` de outro processo) | ok (`DBOSClient.send` de outro processo) |
| Aprovação dada com o worker DESLIGADO | (não se aplica: a aprovação é o próprio processo que retoma) | ok: a mensagem ficou guardada e o worker, ao voltar, seguiu e aplicou |
| Aprovar duas vezes | apply rodou 1 vez (grafo já terminado) | apply rodou 1 vez (`idempotency_key` no send) |
| `kill -9` no MEIO do apply | o apply recomeça do zero (2 inícios, 1 fim) | igual |

Conclusões:
- Os dois resolvem o problema de hoje (card perdido quando o painel reinicia) e as aprovações longas.
- Nos dois, passo **concluído** não repete, mas passo **interrompido no meio** roda de novo: as ferramentas com efeito
  (apply, SSH, deploy) precisam ser idempotentes ou se proteger (o `tofu apply` de plano salvo já recusa plano velho).
- LangGraph: fluxo explícito em grafo e `get_state` mostra o próximo nó e os valores (bom para o painel e para times);
  custo: escrever o worker que relança (pequeno, provado aqui).
- DBOS: retomada automática e mensagens duráveis prontas; o fluxo é Python comum (laços e ifs), menos visual; o código
  do workflow precisa ser determinístico e mudanças com execuções pendentes pedem versionamento.
