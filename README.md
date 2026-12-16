# leona-agent

Fluxo de desenvolvimento assíncrono com agentes de IA (multi-provider, A2A, custo rastreado) rodando num Mac mini.

- Arquitetura e fases: [`docs/arquitetura.html`](docs/arquitetura.html)
- Regras do repo: [`CLAUDE.md`](CLAUDE.md)

## Rodar

```sh
./scripts/gen-env.sh && (cd infra && docker compose up -d)   # fase 1: gateway e rastreio
uv run leona run "Escreva uma função slugify(texto)..."      # fase 2: Coder <-> Reviewer
uv run leona dev "tarefa" --workdir examples/textutils      # fase 3: worktree + testes de verdade
uv run pytest                                                # testes sem chamar modelo
```

Agentes são arquivos em `agents/`. Para trocar o modelo ou o prompt de um agente, edite o arquivo. Os modelos disponíveis estão em `infra/gateway/config.yaml`.
