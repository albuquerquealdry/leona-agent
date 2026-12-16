# leona-agent

Fluxo de desenvolvimento assíncrono com agentes de IA (multi-provider, A2A, custo rastreado) rodando num Mac mini.

- Arquitetura e fases: [`docs/arquitetura.html`](docs/arquitetura.html)
- Regras do repo: [`CLAUDE.md`](CLAUDE.md)

## Rodar

```sh
./scripts/gen-env.sh && (cd infra && docker compose up -d)   # fase 1: gateway e rastreio
uv run leona run "Escreva uma função slugify(texto)..."      # fase 2: Coder <-> Reviewer
uv run leona dev "tarefa" --workdir examples/textutils      # fase 3: worktree + testes de verdade
uv run leona add "tarefa" --workdir examples/textutils      # fase 4: põe na fila
uv run leona serve                                           # worker em segundo plano (ou scripts/install-service.sh)
uv run leona jobs                                            # estado dos jobs
uv run leona approve 1                                       # aprova: envia a branch e abre o PR
uv run leona panel                                            # fase 5: painel em http://localhost:8088 (crie agentes e fluxos por lá)
scripts/build-web.sh                                         # gera o front Next.js (uma vez, ou depois de mexer em web/)
uv run leona keys sync                                       # chaves virtuais com budget diário por agente
uv run leona flow check                                      # valida flows/dev.yaml
uv run leona project create site-x --desc "..." --level 1 --req "requisito :: aceite"   # projeto com repositório próprio
uv run leona add --project site-x "tarefa"                   # o worker (leona serve) executa; pausa onde a autonomia pede
uv run leona add --flow ideia-para-issues "quero um filtro por preço"   # o gatinho propõe issues; você aprova na caixa de aprovações
uv run leona add --flow issue-para-pr "resolver a issue #12"        # programa, testa; ao aprovar abre o PR (precisa da conexão do GitHub)
uv run leona reply 7 "agora adicione X"                         # responde ao gatinho (ajusta plano, pede mudança ou continua o projeto)
uv run leona retry 7                                         # tenta de novo um job que falhou
uv run leona dev --flow dev-openhands "tarefa" --workdir examples/textutils   # OpenHands escreve o código
uv run leona eval run --label base                           # fase 6: avalia os agentes (precisa do gateway)
uv run leona eval compare base novo                          # trocar de modelo piorou?
scripts/deploy.sh                                            # fase 6: puxa a main, testa, builda, reinicia; rollback se falhar
uv run pytest                                                # testes sem chamar modelo
```

Agentes são arquivos em `agents/`. Para trocar o modelo ou o prompt de um agente, edite o arquivo. Os modelos disponíveis estão em `infra/gateway/config.yaml`.
