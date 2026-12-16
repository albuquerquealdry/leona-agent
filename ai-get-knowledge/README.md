# ai-get-knowledge

Plataforma de laboratórios para aprender IA aplicada a infraestrutura, com um portal de conhecimento que documenta os conceitos de cada fase.

**Princípio:** tudo se recria a partir deste repositório. Configuração é arquivo versionado, nunca clique na UI.

## Pré-requisitos

- Docker (Docker Desktop ou similar) com o daemon rodando
- [`uv`](https://docs.astral.sh/uv/) (gerencia o Python e as dependências)
- `make`

## Como subir do zero

```bash
git clone https://github.com/albuquerquealdry/ai-get-knowledge.git
cd ai-get-knowledge

make up       # plataforma: Prometheus, Grafana, app alvo, gerador de carga
make portal   # portal de conhecimento (outro terminal)
```

| Serviço | URL |
|---|---|
| Portal | http://localhost:8000 |
| App alvo (Swagger) | http://localhost:8001/docs |
| Prometheus | http://localhost:9090 |
| Grafana (sem login) | http://localhost:3000 → Dashboards → Lab |

Para gerar falhas e coletar dados rotulados: `make chaos-train` (e `make chaos-stop` para parar). O ground truth fica em `labs/lab-1-anomaly-detection/data/events/events.jsonl`.

**Durante a coleta, o Mac não pode dormir** (pausa os contêineres e cria buracos nos dados): rode `make keep-awake` em um terminal separado.

Para derrubar: `make down`. Para apagar também os dados coletados: `docker compose -f platform/compose/docker-compose.yml down -v`.

## Laboratórios

- **Lab 1** — Detecção de anomalias em métricas de infra (Prometheus + scikit-learn). Ver `labs/lab-1-anomaly-detection/` e o portal.

## Estrutura

| Pasta | Papel |
|---|---|
| `platform/` | Infra reutilizável (compose, Prometheus, Grafana) |
| `labs/` | Laboratórios que rodam sobre a plataforma |
| `portal/` | Conceitos e aprendizados de cada fase |
| `catalog/` | Catálogo de componentes (formato Backstage) |
| `templates/` | Scaffolds para novos labs |
