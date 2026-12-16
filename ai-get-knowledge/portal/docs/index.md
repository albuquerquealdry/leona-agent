# AI Get Knowledge

Portal de conhecimento de uma plataforma de laboratórios para aprender **IA aplicada a infraestrutura**, construída de forma agêntica: cada peça é montada junto com o agente, e o portal registra o **porquê** de cada decisão.

## Como o repositório está organizado

| Pasta | Papel |
|---|---|
| `platform/` | A plataforma: infraestrutura reutilizável por todos os labs (observabilidade, compose) |
| `labs/` | Os laboratórios: cada um roda em cima da plataforma |
| `portal/` | Este portal: conceitos e aprendizados de cada fase |
| `catalog/` | Catálogo de componentes (`catalog-info.yaml`), compatível com Backstage |
| `templates/` | Scaffolds para criar novos labs |

## Laboratórios

- [**Laboratório 1 — Detecção de anomalias em métricas de infra**](lab-1/index.md): Prometheus, falhas injetadas, pipeline de dados e modelos de ML (supervisionado vs Isolation Forest).

## Como cada fase funciona

```mermaid
flowchart LR
    A[Conceito no portal] --> B[Agente constrói a peça]
    B --> C[Você sobe e observa]
    C --> D[Discussão]
    D --> E[Aprendizados no portal]
```
