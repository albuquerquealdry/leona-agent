# Contrato de dados do Lab 1

> Fonte de referência para o [pipeline da fase 3](fase-3/1-conceito.md). Descreve **onde estão os dados, em que formato, e as armadilhas conhecidas**. Se algo aqui mudar, atualize esta página.

## Fontes

| Fonte | O que é | Como acessar |
|---|---|---|
| **Prometheus** | Métricas do `target-app` (as features) | API HTTP em `http://localhost:9090/api/v1/query_range` |
| **`events.jsonl`** | Ground truth das falhas injetadas (os labels) | `labs/lab-1-anomaly-detection/data/events/events.jsonl` (fora do git) |
| **`chaos_fault_active`** | Mesmo ground truth, como métrica (job `fault-injector`) | Prometheus; serve para conferir o `events.jsonl` e para o Grafana |

!!! danger "Regra de ouro: nada de `chaos_*` nas features"
    `chaos_fault_active` e tudo do job `fault-injector` **é o label**. Usar como feature faria o modelo "acertar" olhando a resposta. O `target-app` também **não** expõe nenhuma métrica de falha ativa, de propósito.

## Métricas do `target-app` (as features)

Job `target-app`, scrape a cada **15s**.

| Sinal | Série | Tipo | Consulta base |
|---|---|---|---|
| Tráfego | `http_requests_total{method,route,status}` | counter | `sum(rate(http_requests_total[1m]))` |
| Erros | `http_requests_total{status=~"5.."}` | counter | razão sobre o total (**cuidado: série ausente**, ver abaixo) |
| Latência | `http_request_duration_seconds_bucket{method,route,le}` | histogram | `histogram_quantile(0.95, sum by (le) (rate(..._bucket[1m])))` |
| Saturação | `http_requests_in_progress` | gauge | direto |
| Saturação | `process_cpu_seconds_total` | counter | `rate(...[1m])` (1.0 = um core) |
| Saturação | `process_resident_memory_bytes` | gauge | direto |

## `events.jsonl`

Um registro JSON por linha, **append-only**. Cada falha gera duas linhas (`start` e `end`) ligadas pelo `id`.

| Campo | Presente em | Significado |
|---|---|---|
| `ts` | todos | Instante do evento, em **epoch segundos (UTC)**, float |
| `event` | todos | `run_start`, `start`, `end`, `error` ou `run_end` |
| `id` | `start`, `end` | Une o início ao fim da mesma falha |
| `type` | `start`, `end` | `cpu_spike`, `memory_leak`, `latency`, `error_burst`, `degradation` |
| `params` | `start` | Intensidade sorteada (ex.: `{"delay_ms": 300}`) |
| `planned_duration_s` | `start` | Duração prevista |
| `split` | `start` | `train` ou `test`: modo em que o injetor rodou |
| `held_out` | `start` | `true` se for o tipo reservado (`degradation`) |
| `reason` | `end` | `completed` ou `aborted` (injetor desligado no meio) |
| `mode`, `seed`, `types`, `gap_s`, `duration_s`, `initial_delay_s` | `run_start` | Configuração do run, para reprodutibilidade |

Exemplo:

```json
{"ts": 1795473344.25, "event": "start", "id": "92a2ded1", "type": "error_burst", "params": {"error_rate": 0.5}, "planned_duration_s": 11, "split": "test", "held_out": false}
{"ts": 1795473355.25, "event": "end", "id": "92a2ded1", "type": "error_burst", "reason": "completed"}
```

## Como rotular (regras base)

1. **Intervalo anômalo** de uma falha = de `start.ts` até `end.ts` (mesmo `id`).
2. **Tudo fora desses intervalos é *tratado como* normal**, mas isso é uma aproximação: o `events.jsonl` só registra falhas **injetadas**. Antes do primeiro `run_start` não há ground truth, e mesmo depois dele existem perturbações **não injetadas** (reinícios, rebuilds, pausas) que parecem anomalias nas métricas e estão rotuladas como normal. Veja "Perturbações não injetadas" abaixo.
3. **Split de treino/teste:** use o campo `split` de cada falha. O tipo `degradation` (`held_out: true`) só existe no `split=test` e **nunca deve entrar no treino**.
4. **Borda:** o efeito nas métricas não coincide exatamente com `start`/`end`. Um leak leva minutos pra ficar visível; depois do `end`, a memória cai de uma vez. A margem a usar é uma decisão da fase 3 (ver conceito).
5. **Evento incompleto:** `start` sem `end` (injetor morto à força) deve ser tratado como suspeito e excluído, ou tratado explicitamente.

## Perturbações não injetadas (contaminação do "normal")

Durante a construção do lab, mexemos no ambiente, e isso deixou marcas nas métricas que **não são falhas injetadas**. No gráfico, aparecem como picos ou quedas fora das regiões de falha:

| Quando | O que aconteceu | Como aparece | Certeza |
|---|---|---|---|
| Recorrente (65 buracos em 6 dias) | **O Mac dormiu** (Idle/Maintenance Sleep) | Buracos de 2 a 17 min, sem nenhum ponto | **Confirmada** pelo `pmset -g log` |
| 2026-11-23 ~22:10-22:12 UTC | Mac dormiu das 19:09:54 às 19:12:27 (local) | Buraco de 2,5 min | **Confirmada** (antes eu havia atribuído a um rebuild: estava errado) |
| 2026-11-23 ~20:48-21:03 UTC | Mac dormiu das 17:48 às 18:03 (local) | Buraco de 15 min | **Confirmada** |
| 2026-11-23 ~22:34-22:36 UTC | Reinício do Prometheus (22:35:17) e recriação do app no 1º `make chaos-train` | Picos de p95, CPU e memória (≈81 MB) | Confirmada pelos horários de início dos serviços |
| 2026-11-23 22:41:45 UTC | Recriação do `target-app` e do injetor | Counters e processo zerados | Confirmada |

!!! warning "As bordas do buraco também estão sujas (e o motivo NÃO é o que eu disse antes)"
    O tráfego despenca (~29 → ~12 req/s) **antes** do buraco e volta baixo **depois** dele. Eu havia atribuído isso ao Mac "entrando em sono". Está errado: é um **artefato do `rate()`**. A janela de 1 min deveria ter 4 coletas, e quando as coletas somem ela fica com 3, 2, 1, e o `rate()` com janela parcial **subestima**. A coluna `amostras_1m` mostra isso (4 → 3 → 2 → 1 → buraco → 1 → 2 → 3 → 4).

    Regra: um `rate()[1m]` só é confiável com `amostras_1m == 4`. São ~420 linhas de borda em 6 dias.

!!! danger "O Mac dorme se ninguém impedir"
    A configuração do sistema é `sleep 1` (dorme após 1 min ocioso) e só era impedida enquanto havia uma sessão ativa mantendo o `caffeinate`. Quando o Mac dorme, **os contêineres param**: Prometheus não coleta, o Locust não gera tráfego e o injetor congela. Em ~6 dias, cerca de **8,5% dos pontos esperados não existem** por isso.

    **Risco para os labels:** se o Mac dormir no meio de uma falha, o relógio de parede (`events.jsonl`) avança, mas a falha dentro do app pode continuar contando outro tempo. O `start`/`end` do log pode então não corresponder ao efeito real nas métricas. Durante a coleta, use `make keep-awake`.

**Regra:** o pipeline não deve confiar cegamente no "normal". Os reinícios podem ser **detectados automaticamente** (mudança de `process_start_time_seconds`) e marcados como janelas de manutenção, para serem excluídas ou tratadas à parte. Isso é conteúdo da etapa 4.

## O começo do dataset é um app ocioso

De 2026-11-17 ~23:40 UTC até **2026-11-18 00:01 UTC** (~72 linhas de 15 s), o `target-app` estava no ar **sem nenhum tráfego**: o Locust só subiu às 00:00:33Z. Tráfego e CPU ~0, latência e erros `NaN`. Isso **não é "normal sob carga"** e deve ficar de fora do treino.

## Armadilhas conhecidas

- **Série ausente ≠ zero.** `http_requests_total{status="500"}` só existe depois do primeiro 500. Dividir por série inexistente dá vazio, então preencher com 0 é uma decisão consciente. (As séries `chaos_fault_active` não têm esse problema: nascem em 0.)
- **Reinício do `target-app` zera contadores e métricas de processo.** Isso aconteceu e vai acontecer (`make up`, `make chaos-*`). `rate()` lida com reset de counter, mas `process_resident_memory_bytes` simplesmente cai.
- **Gauges são "segurados" pelo Prometheus por até 5 min** (lookback): num buraco curto, `mem_mb` e `em_andamento` repetem o último valor e parecem saudáveis. Só `idade_amostra_s` e `amostras_1m` mostram o buraco de verdade (ver etapa 3).
- **`or vector(0)` inventa zeros dentro de buracos.** Por isso a extração não o usa.
- **Gaps de scrape.** Existem buracos (sono do Mac, reinícios). Não interpolar sem olhar.
- **Tempo no pandas 3 é em microssegundos** (`datetime64[us]`). Converter para epoch com `astype("int64") // 10**9` dá resultado errado; use `(idx - pd.Timestamp(0, tz="UTC")).total_seconds()`.
- **Memory leak libera tudo no `end`.** O RSS despenca no fim da falha: a assinatura é "rampa e depois queda".
- **O ciclo diário não está alinhado ao relógio.** O Locust começa o ciclo de 1800s quando o contêiner sobe (`load-generator` iniciado em `2026-11-18T00:00:33Z`). A fase do dia pode ser inferida do próprio tráfego, mas **não** de `hora % 1800`. Se o Locust for recriado, o ciclo reinicia.
- **`route="unmatched"`** agrupa qualquer URL sem rota. Esperado.
- **`/metrics` responde 307.** Inofensivo para o Prometheus; relevante só para quem consultar o app direto.

## Retenção e janela de extração

O Prometheus retém **30 dias** (era 7; ampliado na fase 2). O dado mais antigo é de **2026-11-17 ~23:38 UTC** (20:38 local), e vence por volta de 2026-12-17. A extração para Parquet na fase 3 deve acontecer antes disso, ou os dados são perdidos.

## Volumes e perfis de coleta

O injetor tem dois ritmos. A configuração de cada run fica registrada no `run_start` do `events.jsonl`, e **um mesmo arquivo pode misturar runs com ritmos diferentes**.

| Perfil | Comando | Espaço entre falhas | Duração | Falhas/hora (aprox.) |
|---|---|---|---|---|
| normal | `make chaos-train` / `chaos-test` | 5-15 min | 2-6 min | ~4 |
| fast | `make chaos-train-fast` / `chaos-test-fast` | 1,5-3 min | 1,5-3 min | ~13 |

- **Baseline normal** (sem nenhum injetor): de 2026-11-17 ~21:00 até o primeiro `run_start` (2026-11-23), cerca de **130 h**. É dado normal limpo por construção, mas **sem registro** em `events.jsonl`.
- **Semente:** `SEED=42` no `train` e `SEED=43` no `test-fast`; a semente efetiva é `<seed>-<modo>`. Mesmo seed e mesmo modo geram a mesma sequência de tipos.
- **Contagem por tipo:** `python3 labs/lab-1-anomaly-detection/pipeline/events_summary.py` (considera só falhas completas).
- **Trade-off do perfil fast:** com 50% do tempo em falha, sobram menos janelas de normal "puro" entre as anomalias, e as janelas de features (ex.: 5 min) passam a pegar falhas pela metade. Isso entra nas regras de rotulagem da fase 3.

## Runs registrados

| `run_start` (ts) | Modo | Perfil | Observação |
|---|---|---|---|
| 1795473392 | train | normal | Interrompido após 5 min, 0 falhas (`run_end faults=0`) |
| 1795473705 | train | fast | Em andamento |
