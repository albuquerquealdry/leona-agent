# Fase 1 · 1. Conceito — Infra e observabilidade

> Momento 1 de 3. Leia antes de construir. Quando fizer sentido, a gente parte pra [Execução](2-execucao.md).

## O que vamos fazer e por quê

Construir um mini-ambiente de observabilidade que gere **métricas reais com padrão conhecido**. Esse é o "normal" que o modelo de ML vai aprender nas fases seguintes. Sem um normal bem definido, não existe anomalia.

## Observabilidade e métricas

Métricas são medições numéricas amostradas ao longo do tempo (uma *série temporal*). Elas respondem "o que está acontecendo?", e são a matéria-prima do nosso dataset.

## Prometheus: modelo *pull*

O Prometheus **busca** (`scrape`) as métricas expostas em `/metrics` por cada alvo, em intervalo fixo (ex.: 15s). Ninguém empurra dado para ele. Cada série é identificada por um nome + **labels** (`http_requests_total{route="/", status="200"}`).

!!! warning "Cardinalidade"
    Cada combinação única de labels vira uma série nova. Labels com valores ilimitados (user id, request id) explodem a memória do Prometheus.

## Tipos de métrica

| Tipo | Uso | Exemplo |
|---|---|---|
| Counter | Só cresce; use `rate()` | total de requests |
| Gauge | Sobe e desce | requests em andamento |
| Histogram | Distribuição em buckets; use `histogram_quantile()` | latência |

## Golden signals

Latência, tráfego, erros e saturação. São os sinais que o app de teste vai expor e que as features do modelo vão derivar.

## Arquitetura desta fase

```mermaid
flowchart LR
    LG[Locust<br/>gera tráfego] --> APP[target-app<br/>FastAPI]
    APP -- /metrics --> PROM[Prometheus]
    PROM --> GRAF[Grafana<br/>dashboard]
```

O tráfego segue uma curva senoidal que simula um "dia" comprimido em 30 minutos. Assim, em poucas horas existem vários "dias" de padrão normal para o modelo aprender.

## Perguntas pra fixar

??? question "Se você escolhesse 3-4 métricas para saber se uma API está saudável, quais seriam?"
    Os **quatro golden signals**, e como cada um vira métrica Prometheus:

    | Sinal | Pergunta | Métrica |
    |---|---|---|
    | Latência | Está lenta? | `http_request_duration_seconds` (histogram) → `histogram_quantile(0.95, ...)` |
    | Tráfego | Quanta demanda? | `http_requests_total` (counter) → `rate(...)` |
    | Erros | Está falhando? | `http_requests_total{status=~"5.."}` dividido pelo total |
    | Saturação | Está perto do limite? | `process_cpu_seconds_total`, `process_resident_memory_bytes`, `http_requests_in_progress` |

    Detalhe: saturação costuma "avisar antes" (CPU e memória sobem antes de a latência e os erros estourarem), e por isso é ótima como feature para o modelo.

??? question "O que acontece com o Prometheus se um label de métrica for o ID do usuário numa app com 1 milhão de usuários?"
    Cada combinação única de labels cria **uma série temporal nova**, e cada série custa memória (índice e buffer) e disco.

    - `handler` × `code`: dezenas de séries. Barato.
    - `user_id`: **1 milhão de séries por métrica**, multiplicando pelos outros labels. O Prometheus estoura memória, as queries ficam lentas e o servidor pode cair.

    **Regra prática:** label só aceita valores de um conjunto pequeno e conhecido (rota, método, status). Identificadores de alta variação (user id, request id, IP) vão para logs ou traces.

??? question "Por que medir latência com histogram e não com uma média (gauge)?"
    Média esconde a cauda. Se 99% das requests levam 20ms e 1% leva 5s, a média parece aceitável, mas 1 em cada 100 usuários sofre. O histogram guarda a *distribuição* em buckets, e `histogram_quantile(0.95, ...)` calcula percentis (p95, p99) em qualquer janela. Histograms também podem ser agregados entre instâncias; médias não.
