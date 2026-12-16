# Fase 1 · 3. Registro — Infra e observabilidade

> Momento 3 de 3. **Rascunho para revisão.** Escrito a partir do que realmente aconteceu na execução.

## O que construímos

Um ambiente local de observabilidade, 100% recriável a partir do repositório:

| Peça | Papel | Onde está |
|---|---|---|
| Prometheus | Coleta (pull a cada 15s) e armazena as séries | `platform/observability/prometheus/prometheus.yml` |
| Grafana | Visualiza; datasource e dashboard provisionados por arquivo | `platform/observability/grafana/provisioning/` |
| target-app | App FastAPI que expõe os golden signals em `/metrics` | `labs/lab-1-anomaly-detection/apps/target-app/` |
| Locust | Gera tráfego com ciclo diário comprimido (30 min) | `labs/lab-1-anomaly-detection/apps/load-generator/` |
| Compose | Orquestra tudo com `make up` | `platform/compose/docker-compose.yml` |

## Decisões e por quê

- **Provisioning em vez de clicar na UI.** Datasource e dashboard são arquivos versionados, então o ambiente sobe igual toda vez.
- **Label `route` com o template da rota** (`/items/{item_id}`), e `unmatched` quando nada casa, para limitar a cardinalidade.
- **Histogram de latência** em vez de média, para enxergar a cauda (p95/p99).
- **Ciclo de 30 min** em vez de 24h, para acumular vários "dias" de dados em poucas horas.
- **Versões fixas** das imagens e `uv.lock` nas dependências Python, para reprodutibilidade.
- **Portas presas em `127.0.0.1`** para Grafana e app, já que o Grafana roda com acesso anônimo de admin (aceitável só em lab local).

## O que deu errado e o que aprendemos

??? bug "Conflito de porta 8000"
    O portal (MkDocs) já usava a 8000, e o app alvo tentou a mesma no host. O container falhou ao subir com `address already in use`. **Solução:** o app ficou na **8001** no host. Dentro da rede do compose continua 8000, então o Prometheus não precisou mudar.

??? bug "Grafana abortou o boot ao fixar o `uid` do datasource"
    O datasource tinha sido criado sem `uid`; ao adicionar um `uid` fixo (necessário para o dashboard referenciá-lo), o provisioning falhou com `data source not found`, e o Grafana parou. **Solução:** bloco `deleteDatasources` no arquivo de provisioning, que remove o antigo e recria com o `uid` novo, sem apagar o volume. **Aprendizado:** o provisioning não consegue trocar o `uid` de um datasource existente. Em um ambiente novo, o problema nem aparece.

??? bug "Painel de erros ficou vazio"
    O Prometheus só cria a série `status="500"` quando o primeiro 500 acontece. Sem erros, a série **não existe**, e série ausente é diferente de série com valor 0. **Solução:** `sum(rate(...)) or vector(0)` na query. **Por que importa:** no dataset, ausência vira `NaN` e exige uma decisão consciente na fase 3.

??? bug "`/metrics` devolve 307"
    O ASGI montado em `/metrics` redireciona para `/metrics/`. O `curl` sem `-L` não mostra nada, mas o Prometheus segue o redirect sozinho, então é inofensivo.

## Perguntas que surgiram na execução

??? question "Por que o datasource do Grafana usa `prometheus:9090` e não `localhost:9090`?"
    Dentro do container do Grafana, `localhost` é o próprio Grafana. Na rede do compose, o **nome do serviço** funciona como DNS interno, então `prometheus` resolve para o container do Prometheus.

??? question "Por que uma requisição a `/nao-existe` aparece com `route=\"unmatched\"`?"
    Se o label usasse a URL crua, um scanner batendo em milhares de caminhos criaria milhares de séries (explosão de cardinalidade). O middleware usa o template da rota e, quando nenhuma casa, um valor fixo.

??? question "O painel de erros ficou vazio. Por quê, e como corrigir?"
    Série ausente ≠ série com valor 0. Correção: `or vector(0)`. Detalhes no bloco "O que deu errado" acima.

## Estado ao final da fase

- Os 4 containers sobem com `make up` e ficaram estáveis por dias (`Up 5 days`).
- O dashboard mostra os 4 golden signals; o tráfego desenha o ciclo diário simulado.
- Falta validar a recriação do zero em um clone limpo (`down -v` + `make up`) e publicar no GitHub.

## Pontos para você revisar

- [ ] O tom e o nível de detalhe estão bons para o seu objetivo?
- [ ] Faltou algum aprendizado seu que não é visível nos logs (algo que te confundiu ou clicou)?
- [ ] Alguma decisão acima não reflete o que você entendeu?
