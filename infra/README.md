# infra — fase 1: gateway e rastreio

| Serviço | Endereço local | Papel |
|---|---|---|
| LiteLLM | http://localhost:4000 (UI em `/ui`) | gateway único de modelos, chaves virtuais, custo |
| Langfuse | http://localhost:3100 | traces das chamadas e custo por trace |
| MinIO (console) | http://localhost:9091 | armazenamento de blobs do Langfuse |
| Postgres | localhost:5432 | bancos `langfuse` e `litellm` |

Redis e ClickHouse ficam só na rede interna do Docker.

## Subir

```sh
./scripts/gen-env.sh          # cria infra/.env com segredos aleatórios (uma vez)
cd infra && docker compose up -d
./scripts/smoke-test.sh       # chama o gateway e confere o trace
```

As credenciais ficam em `infra/.env` (ignorado pelo git). Chaves de providers (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`) entram no mesmo arquivo; depois `docker compose up -d litellm`.

## Decisões

- **Langfuse v4 só aceita traces por OpenTelemetry.** O callback `langfuse` do LiteLLM usa a API antiga e não funciona; usamos `langfuse_otel`. A consulta de traces pela API é `/api/public/v2/observations`.
- **Modelos pelo nome lógico** (`claude-sonnet`, `gpt`, `gemini`, `mock`) em `gateway/config.yaml`. Os agentes nunca citam o provider.
- **Portas só em 127.0.0.1.** Para acessar de outra máquina, colocar um proxy na frente (decisão para uma fase futura).
- Langfuse na 3100 para não colidir com o Grafana (3000) do `ai-get-knowledge`.
