# Fase 1 · 2. Execução — Infra e observabilidade

> Momento 2 de 3. Roteiro do que rodar e observar. O que aconteceu de fato fica no [Registro](3-registro.md).

## Pré-requisitos

- Docker rodando, `uv` e `make` instalados (ver `README.md` na raiz).

## Subir o ambiente

```bash
make up       # Prometheus, Grafana, target-app e Locust
make portal   # em outro terminal
```

| Serviço | URL |
|---|---|
| Prometheus | http://localhost:9090 |
| Grafana (sem login) | http://localhost:3000 |
| App alvo (Swagger) | http://localhost:8001/docs |
| Portal | http://localhost:8000 |

## Passo 1 — Prometheus sozinho

1. Abra `localhost:9090` → **Status → Targets**. O job `prometheus` deve estar `UP`.
2. No **Graph**, rode `up`. Vale `1` quando o alvo respondeu ao scrape.
3. Rode `prometheus_http_requests_total` (counter) e depois `rate(prometheus_http_requests_total[1m])`.

**Observe:** o `rate()` transforma "total acumulado" em "por segundo".

## Passo 2 — Grafana

1. Abra `localhost:3000` → **Explore** (o datasource Prometheus já vem configurado por arquivo).
2. Rode `rate(prometheus_http_requests_total[1m])` e alterne entre Table e Graph.

**Observe:** o datasource aponta para `prometheus:9090` (DNS do compose), não `localhost`.

## Passo 3 — App alvo instrumentado

1. Abra `localhost:8001/docs` e dispare `/items/1`, `/compute` e uma URL inexistente.
2. Veja o texto cru em `localhost:8001/metrics/`: procure `http_requests_total`, `http_request_duration_seconds_bucket`, `process_resident_memory_bytes`.
3. No Grafana (Explore):
    - `rate(http_requests_total[1m])`
    - `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))`
    - `process_resident_memory_bytes`

## Passo 4 — Locust e dashboard

1. O Locust já sobe com `make up`. Confira: `docker logs load-generator --tail 5`.
2. Abra **Dashboards → Lab → Golden Signals — target-app** e ajuste o intervalo para **Last 1 hour**.

**Observe:** o tráfego desenha uma onda (ciclo de 30 min). Compare com latência e CPU. A memória deve ficar quase plana, e esse é o padrão "normal" que a fase 2 vai quebrar.
