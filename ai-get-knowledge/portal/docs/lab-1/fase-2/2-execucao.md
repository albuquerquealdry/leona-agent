# Fase 2 · 2. Execução — Caos

> Momento 2 de 3. Roteiro do que rodar e observar. O que aconteceu de fato fica no [Registro](3-registro.md).

## O que foi construído

| Peça | Onde |
|---|---|
| Endpoint `/admin/fault` (POST/GET/DELETE) no app | `labs/lab-1-anomaly-detection/apps/target-app/app.py` |
| Injetor com agendamento aleatório e `events.jsonl` | `labs/lab-1-anomaly-detection/apps/fault-injector/` |
| Serviço `fault-injector` (profile `chaos`) | `platform/compose/docker-compose.yml` |
| Anotações das falhas no dashboard | `platform/observability/grafana/provisioning/dashboards/json/golden-signals.json` |

## Comandos

```bash
make up            # plataforma (já inclui app e Locust)
make chaos-train   # liga o injetor, SEM o tipo reservado
make chaos-test    # liga o injetor, COM o tipo reservado (degradation)
make chaos-stop    # desliga o injetor; aborta a falha em curso
```

!!! note "O injetor não sobe com `make up`"
    A coleta com falhas é uma decisão explícita (profile `chaos`). Depois de `chaos-train`, a primeira falha só acontece após 10 min de normal.

## Passo 1 — Provocar uma falha na mão

Com o app no ar, dispare uma falha manualmente para ver a assinatura:

```bash
curl -X POST localhost:8001/admin/fault -H 'Content-Type: application/json' \
  -d '{"type": "latency", "duration_s": 120, "params": {"delay_ms": 300}}'

curl localhost:8001/admin/fault          # lista as ativas
curl -X DELETE localhost:8001/admin/fault  # aborta todas
```

Troque `type` por `cpu_spike` (`{"duty": 0.9}`), `memory_leak` (`{"mb_per_min": 40}`), `error_burst` (`{"error_rate": 0.5}`) ou `degradation`.

**Observe** no dashboard Golden Signals qual painel reage a cada tipo, e qual **não** reage.

## Passo 2 — Ver o injetor automático

1. `make chaos-train` e abra o Grafana (Dashboards → Lab → Golden Signals).
2. Aguarde a primeira falha. As anotações vermelhas marcam o período.
3. Acompanhe o ground truth em tempo real:

```bash
tail -f labs/lab-1-anomaly-detection/data/events/events.jsonl
docker logs -f fault-injector
```

## Passo 3 — Conferir a métrica de ground truth

No Explore: `chaos_fault_active`. Vale `1` durante a falha e `0` fora dela, e existe desde o primeiro scrape.

!!! warning "Isso é o label"
    `chaos_fault_active` serve para o Grafana e para conferir o `events.jsonl`. **Nunca** como feature (ver o [contrato de dados](../contrato-de-dados.md)).
