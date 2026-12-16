# leona-agent

Plataforma pessoal de desenvolvimento com agentes de IA, rodando no Mac mini.
Remoto: `git@github.com:albuquerquealdry/leona-agent.git` (SSH, branch `main`).
Arquitetura e fases: `docs/arquitetura.html`.

## Regras do repositório (obrigatórias)

1. **Tudo que for criado neste projeto é commitado e pushado para este repositório.** Código, config, docs, scripts, páginas HTML. Nada fica só na máquina.
2. **Commit a cada unidade lógica de trabalho, push logo em seguida.** Não acumular trabalho sem push no fim de uma sessão.
3. **Reproduzível pelo repo.** Configuração em arquivo versionado, versões de imagens e dependências fixas (sem `latest`).
4. **Nunca commitar segredos.** Chaves de API vão em `.env` (ignorado); o repo traz só `.env.example` com nomes de variáveis.
5. **Nunca commitar dados gerados, `.venv`, modelos ou datasets** (ver `.gitignore`).
6. **Mensagens de commit em PT-BR**, curtas, no formato `fase N: o que mudou`.
7. **Trabalho direto em `main`** por enquanto (projeto pessoal). Se passar a usar branches, atualizar esta regra.

## Idioma e tom

PT-BR, casual. O dono quer entender cada passo: explicar o conceito antes de executar e registrar o que foi feito.

## Estrutura

- `docs/` arquitetura e decisões
- `infra/` docker compose da fase 1 (LiteLLM, Langfuse, Postgres); ver `infra/README.md`
- `scripts/` `gen-env.sh` (gera `infra/.env`) e `smoke-test.sh`
- `agents/` um arquivo por agente (frontmatter com modelo, max_tokens, temperatura, budget_usd + prompt de sistema)
- `src/leona_agent/` loader de agentes, cliente do gateway, grafo LangGraph e CLI (`uv run leona run "tarefa"`)
- `src/leona_agent/workspace.py` worktree git isolado + ferramentas do modelo (só ler/escrever no worktree e `run_tests`; nunca comando livre)
- `src/leona_agent/dev.py` grafo Planner, Coder, Tester (pytest), Reviewer
- `src/leona_agent/{queue,worker,runner,github,notify}.py` fila SQLite, worker, execução de rodada, integração GitHub e avisos
- `flows/dev.yaml` fluxo em YAML (passos, tipos, rotas, limites); `uv run leona flow check` valida
- `src/leona_agent/{flow,keys,panel}.py`: motor de fluxo, chaves virtuais por agente (budget diário no gateway) e servidor do painel (`uv run leona panel`, porta 8088, serve a API e o front estático de `web/out`).
- `web/`: front em Next.js (TypeScript, export estático). `scripts/build-web.sh` gera `web/out`; `npm run dev` em `web/` abre em :3000 repassando `/api` ao painel. Identidade visual: interface clean monocromática estilo Notion, com gatinhos em linha preta fina (`web/src/components/Cat.tsx`). Nada de cores, fitas ou post-its. Formatos, padrões e acessórios válidos ficam em `panel.py` e precisam existir em `Cat.tsx` (há teste).
- Agente: frontmatter com `role`, `tools` e `cat` (shape, pattern, accessory) além de modelo e orçamentos. Passo genérico de fluxo: `type: agent` (ver docstring de `flow.py`).
- `projects/<nome>.yaml` + `src/leona_agent/projects.py`: PROJETOS. O cadastro (requisitos, porta do sandbox, autonomia) mora aqui; o código do app mora num repositório próprio em `~/leona-projects/<nome>` (nunca dentro do leona-agent). Autonomia: níveis 0 a 3 + ajuste fino por etapa (`plan`, `sandbox`, `deliver`); True = para e espera aprovação. Padrão: nível 1 (aprova plano e entrega). Entrega sem remoto = mescla a branch na main do projeto.
- `src/leona_agent/sandbox.py`: sobe o app do projeto em Docker (preso a 127.0.0.1, sem capacidades, 512 MB, sem pastas montadas) e confere GET / = 200. Passo de fluxo `type: sandbox`; fluxo padrão de projeto em `flows/projeto.yaml`. Recusa construir com menos de 1 GB de disco livre.
- FERRAMENTAS E PERMISSÕES (modelo das plataformas maduras): `toolkit.py` = catálogo (risco: leitura / escrita local / escrita externa, esquema, executores); `connections.py` = cofre de credenciais FORA do repo (`~/.config/leona-agent/connections.json`, 600; o segredo nunca sai por API nem chega ao modelo); `toolruntime.py` = quem decide e audita cada chamada. Permissões por agente no frontmatter (`grants`: tool, policy deny|ask|allow, connection, scope repos/domínios, limit_per_job); `tools: [...]` antigo vale como allow. Ordem de cada chamada: permissão (negar vence) -> argumentos -> escopo -> limite por job -> política. `ask` NÃO executa: grava em `pending` (runs/tools.db) e só o dono, aprovando no painel, dispara a execução com os argumentos guardados (agente propõe, dono executa). Resultados de terceiros (issues, páginas) vêm marcados como não confiáveis. `http_get` bloqueia http, redirect e rede privada (SSRF). Toda chamada vai para `tool_calls` (auditoria, sem segredos). Regra do repo: testes sempre isolam o cofre e o banco (tests/conftest.py).
- GITHUB: a conexão `github-pessoal` (tipo github, cadastrada pelo dono em Ferramentas > Conexões) é usada por (1) os gatinhos via grants (`escritor-de-issues` propõe issues, `codador-pr` lê a issue), (2) `github.publish`, que ao aprovar um job envia a branch por SSH e abre o PR pela API (sem a conexão ou se a API recusar, devolve o link de comparação), e (3) o intake de issues com o label `leona` do dono. Token fine-grained mínimo: Issues e Pull requests em Read and write, só nos repositórios usados. Fluxos: `ideia-para-issues` e `issue-para-pr`.
- GERENTE (orquestração hierárquica): passo `type: manager` (agent + team + max_rounds + max_tasks). `board.py` guarda o quadro por run (runs/board.db): o gerente usa só create_task / review_task / finish; o time executa as tarefas prontas (respeitando depends_on) com as ferramentas de cada um; review aceita ou manda refazer (3 tentativas e bloqueia). Fluxo exemplo `time-com-gerente`. Agente `gerente`. O painel mostra o quadro ao vivo no job (`/api/jobs/<id>/board`).
- CONSTRUTOR DE AGENTES por cliques (web/src/lib/agentTemplates.ts + CatEditor/ToolPicker): modelos prontos, ferramentas em cartões, "como ele trabalha" (objetivo, tom, formato, regras) que gera o prompt; o perfil fica no frontmatter `profile`. Agentes antigos aparecem em modo "instruções à mão" até o dono clicar em "Montar por cliques".
- EDITOR VISUAL DE FLUXOS (FlowBuilder): passos em lista + inspetor; salva como objeto (`/api/flow` com `doc`), o servidor gera o YAML. YAML só no "Avançado". O sucesso de um job depende do fluxo: só exige testes/revisor/sandbox/gerente se o fluxo tiver esses passos.
- DIRETRIZES (base da autonomia): `diretrizes/casa.md` (texto que TODO gatinho recebe junto da tarefa) + `diretrizes/casa.yaml` (definição de pronto checável). Cada projeto completa com `AGENTS.md` e sobrescreve limites com `diretrizes.yaml` na raiz do repo dele. `guidelines.py` monta o contexto e confere: testes passando, README, segredos nas linhas novas, código novo com teste, CHANGELOG (opcional), tamanho da mudança. Passo de fluxo `type: guardian` (Guardião, sem modelo) devolve o trabalho ao coder/gerente com a lista do que falta; entra nos fluxos dev, projeto, issue-para-pr e time-com-gerente. Diretriz só no prompt é sugestão: o que dá para checar vira trava.
- `src/leona_agent/suggest.py` + `agents/concierge.md`: depois de cada pausa ou resultado o gatinho concierge sugere o próximo passo (botões que preenchem a resposta). Falha dele nunca derruba o job. `actions.reply` tem 3 modos: ajustar o plano (replan), pedir mudança no resultado (revise, o coder retoma no mesmo código) e continuar o projeto (novo job); `actions.retry` tenta de novo um job que falhou.
- Erros passageiros do modelo (503 alta demanda, 429, timeout) são repetidos com espera em `llm._create` (LEONA_RETRY_WAITS); orçamento esgotado não. A chave virtual de cada agente permite o modelo dele E os fallbacks de `infra/gateway/config.yaml` (senão o gateway recusa o desvio); depois de mexer nos fallbacks rode `leona keys sync`.
- `src/leona_agent/actions.py`: aprovar/descartar/parar app, compartilhado por CLI e painel. Pausas (gates) salvam o estado em `runs/<id>/state.json` e o worker retoma depois da aprovação.
- `harnesses.yaml` + `src/leona_agent/harness.py`: harnesses externos que o passo `type: harness` pode chamar (OpenHands 1.16 instalado com `uv tool install openhands --python 3.12 --with authlib`, o pacote vem sem a dependência authlib; fluxo `flows/dev-openhands.yaml`). O OpenHands sai com código 0 mesmo falhando, por isso `fail_patterns` procura o erro na saída JSON. O gateway usa `drop_params: true` porque o OpenHands manda `prompt_cache_key`, que o Gemini recusa; só o que está listado roda, sem shell, com HOME vazio e ambiente mínimo
- TIME DO PROJETO (`team.py`): `projects/<nome>.yaml` tem `manager` e `team: [{papel, agente, area: [globs], motor: openhands|nativo}]`. Com time, o fluxo padrão é `flows/projeto-time.yaml` (planner -> gerente com `team: projeto` -> tester -> guardião -> sandbox -> revisor; falhas voltam ao gerente). A ÁREA é trava: foto dos arquivos antes da tarefa, e o que o membro mexer fora da área é desfeito (`team.enforce`) e avisado ao gerente; no motor nativo o `write_file` fora da área já é recusado. Gatinhos especialistas: `gato-front`, `gato-back`.
- OPENHANDS EM CONTAINER (motor padrão de quem codifica): harness `openhands-docker` em `harnesses.yaml`, imagem `infra/openhands` (`scripts/build-openhands.sh`, dependências congeladas em `requirements.txt` = freeze do OpenHands testado). O container roda na rede INTERNA `leona-agentes` (compose): só alcança `litellm` e o proxy `egress` (tinyproxy, allowlist em `infra/egress/allowlist.txt`: npm, PyPI, GitHub). Sem acesso ao host/painel nem à rede local (testado por IP). Só o worktree montado, `--cap-drop ALL`, usuário sem root, limites de memória/CPU/processos. A chave do gatinho vai por variável de ambiente (`-e NOME`), nunca na linha de comando. Saída inteira em `runs/<id>/harness-*.log`. O OpenHands leva ~45 s para iniciar (custo fixo por tarefa).
- Painel e worker rodam pelo binário do venv (`.venv/bin/leona`), NUNCA `uv run` de longa duração: o `uv run` segura a trava do cache do uv e trava qualquer outro comando uv. O cliente do modelo tem teto de `LEONA_LLM_TIMEOUT` (240 s) sem repetição interna; quem repete é `llm._create`.
- ESCRITÓRIO (a cara do produto, desde a fase 8): o painel abre no Escritório (`web/src/app/page.tsx`): uma caixa "o que o time faz agora?" (`POST /api/delegate`), as salas e o time. Cada job é uma SALA (`/sala/?id=N`): gatos ao redor da mesa, a reunião (transcript + falas ao vivo de `runs/<id>/ao-vivo.jsonl`, gravadas pelo gerente e pelo time na hora), quadro, computadores (containers com etiqueta `leona.agent`), travas e, no fim, a ENTREGA (app rodando num iframe, o que cada um fez, aprovar/ajustar/descartar). O dono fala na sala (`POST /api/rooms/<id>/say`): com a reunião rolando vira nota em `runs/<id>/notas-do-dono.jsonl` que entra em toda mensagem seguinte; parada, vira ajuste/continuação. `office.py` só lê o que o motor grava. Gatos têm `nick`, `personality` e `memory` no frontmatter; personalidade e memória entram no prompt (`llm.system_prompt`) e, no OpenHands, junto da tarefa. Fluxos, permissões, diretrizes etc. ficam em "Configurações". Protótipo de referência: `docs/prototipo-escritorio.html`.
- `evals/` casos (`cases.yaml`) e testes escondidos (`hidden/`, pasta reservada no worktree: o agente não lê); `uv run leona eval run|compare`; `tests/eval_reference/` são soluções corretas que provam que os testes escondidos são resolvíveis
- `scripts/deploy.sh` (gate + rollback), `restart-services.sh`, `smoke-panel.sh`, `.github/workflows/ci.yml`
- `infra/launchd/` e `scripts/install-service.sh` serviço do worker no macOS
- `examples/` projetos-alvo para os agentes trabalharem
- `tests/` testes sem chamar modelo (`uv run pytest`)
- `runs/` saída de cada rodada (ignorado pelo git). Cada `leona dev` também cria a branch local `leona/<id>`, que não é enviada ao remoto; descartar com o comando impresso no fim da rodada.
- `ai-get-knowledge/` plataforma IDP + Lab 1 de detecção de anomalias (importado do repo original, tem `CLAUDE.md` próprio)

## Credenciais

Segredos ficam só em `infra/.env` (ignorado). Um resumo de endereços e senhas fica em `~/Desktop/leona-agent-credenciais.txt`, fora do repo. Ao subir um serviço novo, atualizar esse arquivo.

## Painel e arquivos de configuração

O painel edita `agents/*.md` e `flows/*.yaml`. Essas mudanças são arquivos do repo: depois de salvar no painel, commitar e pushar (o painel mostra um aviso do que está pendente). Chaves virtuais dos agentes ficam em `runs/agent-keys.json` (ignorado).

## Deploy

No Mac mini: `scripts/deploy.sh` (ou `DEPLOY_INFRA=1 scripts/deploy.sh` para atualizar o Docker). Ele recusa se houver arquivo versionado alterado e só aceita avanço direto da main. Falha em qualquer etapa = rollback automático para o commit anterior.
