# Fase 2 · 3. Registro — Caos

> Momento 3 de 3. **Rascunho para revisão.** Escrito a partir do que realmente aconteceu na execução.

## O que construímos

Um sistema de injeção de falhas com ground truth, separado do app:

- **No app:** endpoint `/admin/fault` com 5 tipos de falha, aplicadas às rotas de carga por uma *dependency* do FastAPI.
- **Fora do app:** o `fault-injector`, que sorteia falhas com semente, as dispara via HTTP e grava `events.jsonl` e a métrica `chaos_fault_active`.
- **Para a fase 3:** o [contrato de dados](../contrato-de-dados.md), com formato, regras de rotulagem e armadilhas.

## Verificação: cada falha tem a assinatura prometida?

Testamos cada falha direto no app, com tráfego normal do Locust ao fundo, comparando com o normal:

| Cenário | Latência p50 | % 5xx | CPU (cores) | Memória (Δ) |
|---|---|---|---|---|
| normal | 32,5 ms | 2,2 | 0,07 | 0,1 MB |
| cpu_spike | **47,6 ms** | 1,3 | **0,89** | 0,0 |
| memory_leak | 32,8 ms | 3,2 | 0,07 | **+33,7 MB** |
| latency | **336 ms** | 0,0 | 0,03 | 0,0 |
| error_burst | **9,3 ms** | **52,3** | 0,07 | 0,0 |
| degradation | **433 ms** | **35,3** | 0,03 | 0,1 |

Bate com a tabela de assinaturas do Conceito. O resultado mais interessante: na rajada de erros, a latência **caiu** (9 ms), como previsto (falhar rápido é barato). Isso confirma que nenhum sinal sozinho detecta todas as falhas.

## Decisões e por quê

- **Falhas como *dependency*, não middleware.** Se o erro fosse devolvido no middleware, a resposta sairia antes do roteamento e o label `route` ficaria `unmatched`, estragando as métricas. Como dependency, a rota já foi resolvida.
- **Nenhuma métrica de "falha ativa" no app.** Seria colocar a resposta dentro das features. O ground truth vive no injetor, em outro job do Prometheus.
- **`events.jsonl` com linhas `start` e `end` separadas.** Se o injetor morrer no meio, a falha em curso continua registrada (`start` sem `end`), em vez de sumir.
- **Métricas `chaos_*` nascem em 0.** Evita repetir o problema de série ausente da fase 1.
- **O injetor só sobe com `make chaos-train` ou `make chaos-test` (profile).** Coletar dados com falhas é uma decisão consciente, não efeito colateral de `make up`.
- **Semente por modo** (`42-train`, `42-test`): reprodutível, e os dois modos geram sequências diferentes.
- **`DELETE /admin/fault`:** permite abortar com segurança ao desligar o injetor, liberando a memória retida.
- **Perfil `fast` do injetor.** O ritmo normal (~4 falhas/hora) levaria mais de um dia para juntar ~30 exemplos por tipo. Comprimimos o calendário (espaço e duração de 1,5-3 min), sem inventar dados: as falhas continuam reais, só mais frequentes e mais curtas. Trade-off: menos janelas de normal "puro" entre as falhas. A configuração de cada run fica no `run_start`.
- **Retenção do Prometheus de 7 para 30 dias.** Percebemos que os dados mais antigos (17/11) venceriam no dia seguinte. O baseline normal é exatamente o que o pipeline precisa.

## O que deu errado e o que aprendemos

??? bug "O leak de memória que não vazava"
    O primeiro desenho alocava com `bytearray(n)`. Esse tipo é zerado de forma preguiçosa pelo sistema operacional, então a memória é reservada mas não *usada*, e o RSS não sobe. **Solução:** `b"\x01" * n`, que preenche os bytes de verdade. **Aprendizado:** simular um fenômeno de infra exige conferir que ele aparece na métrica, não só que o código roda.

??? bug "Eu escondi o erro com `> /dev/null`"
    No teste do injetor, descartei a saída do `docker compose run` e o container não chegou a existir, mas só descobri depois, pelas mensagens seguintes. A causa: o primeiro `run` constrói a imagem, o que leva um tempo e estava silencioso. **Aprendizado:** não suprimir saída em comandos que ainda estão sendo validados.

??? bug "`make chaos-train` recriou o `target-app`"
    O compose recriou o app ao subir o injetor. Contadores e métricas de processo (CPU, memória) resetam. **Importa para o dataset:** reinícios criam descontinuidades nas séries. Registrado como armadilha no contrato de dados.

??? bug "`make` recriava o `target-app` toda vez"
    Cada `make chaos-*` recriava o app, porque o `docker compose up` do injetor também reconstruía a dependência. A cada vez, contadores e métricas de processo zeravam. **Solução:** `--no-deps` nos alvos do Makefile. O app foi recriado 3 vezes até percebermos; esses pontos de descontinuidade existem nos dados.

??? bug "`timeout` não existe no macOS"
    Um loop de espera que usei falhou por isso. Trocado por um laço com contador.

## Estado ao final da fase

- A coleta em modo `train` foi ligada. O `run_start` está em `events.jsonl`; a primeira falha só chega 10 min depois.
- A primeira falha real (`error_burst`, 171 s) foi registrada no `events.jsonl`, aparece no Prometheus (`chaos_fault_active == 1`) e a query da anotação devolve a série no Grafana. **A marca vermelha renderizada no gráfico não foi conferida visualmente.**
- A coleta em modo `train-fast` segue acumulando. Plano: ~6-7 h de `train` (~80-100 falhas) e depois ~3-4 h de `test` (inclui `degradation`).

## Pontos para você revisar

- [ ] A tabela de verificação reflete o que você esperava dos sinais?
- [ ] A decisão de manter o ground truth fora do app e em outro job faz sentido pra você?
- [ ] Algum tropeço que você sentiu e eu não registrei?
- [ ] Quanto tempo de coleta você quer antes de partir pra fase 3? (cada hora gera ~4 falhas)
