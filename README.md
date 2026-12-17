# leona-agent

Gatos (agentes de IA) que planejam projetos com você, falando só com o gateway LiteLLM. Roda num Mac mini.
Regras do repo: [`CLAUDE.md`](CLAUDE.md). A versão anterior está na tag `v0-escritorio`.

## O que tem hoje (parte 1)

1. **Gatos**: crie e configure agentes (apelido, papel líder ou time, especialidade, personalidade, modelo, memória, aparência).
2. **Projetos**: converse com um líder. Ele entende a ideia, divide em segmentos, vê quem do time cuida de cada um,
   monta os cards (responsável, critérios de aceite, dependências) e deixa tudo pronto para o time executar.

A execução dos cards é a próxima parte.

## Rodar

```sh
./scripts/gen-env.sh && (cd infra && docker compose up -d)   # gateway e rastreio
uv sync && scripts/build-web.sh                              # dependências e front
.venv/bin/leona keys sync                                    # chave com orçamento diário por gato
.venv/bin/leona panel                                        # http://localhost:8088
uv run pytest -q                                             # testes (sem chamar modelo)
```
