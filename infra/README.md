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

As credenciais ficam em `infra/.env` (ignorado pelo git). A chave do provider (`GEMINI_API_KEY`) entra no mesmo arquivo; depois `docker compose up -d litellm`. Mudou só `gateway/config.yaml`? Use `docker compose restart litellm`, porque o `up -d` não recarrega arquivos montados.

## Decisões

- **Langfuse v4 só aceita traces por OpenTelemetry.** O callback `langfuse` do LiteLLM usa a API antiga e não funciona; usamos `langfuse_otel`. A consulta de traces pela API é `/api/public/v2/observations`.
- **Modelos pelo nome lógico** (`claude-sonnet`, `gpt`, `gemini`, `mock`) em `gateway/config.yaml`. Os agentes nunca citam o provider.
- **Portas só em 127.0.0.1.** Para acessar de outra máquina, colocar um proxy na frente (decisão para uma fase futura).
- Langfuse na 3100 para não colidir com o Grafana (3000) do `ai-get-knowledge`.
- **Só Gemini por enquanto.** Modelos: `gemini-flash` (2.5-flash) e `gemini-next` (3.8-flash). `gemini-2.5-pro` não está mais disponível para contas novas e os modelos pro de 3.x estouram a cota do plano gratuito. Modelos fixados por versão, sem aliases `latest`.
