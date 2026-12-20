# leona-agent

Plataforma pessoal de agentes de IA ("gatos"), rodando no Mac mini.
Remoto: `git@github.com:albuquerquealdry/leona-agent.git` (SSH, branch `main`).

**Recomeço (fase 9):** a versão anterior (Escritório, fluxos, OpenHands, salas) está na tag `v0-escritorio`.
O produto agora cresce aos poucos, uma parte de cada vez. Parte 1 (fase 9): criar e configurar gatos + planejar um projeto
com um gato líder até os cards ficarem prontos. Parte 2 (fase 10): executar os cards com OpenHands, um por vez, com aprovação do dono.

## Regras do repositório (obrigatórias)

1. **Tudo que for criado neste projeto é commitado e pushado para este repositório.** Código, config, docs, scripts, páginas HTML. Nada fica só na máquina.
2. **Commit a cada unidade lógica de trabalho, push logo em seguida.**
3. **Reproduzível pelo repo.** Configuração em arquivo versionado, versões de imagens e dependências fixas (sem `latest`).
4. **Nunca commitar segredos.** Chaves de API vão em `.env` (ignorado); o repo traz só `.env.example` com nomes de variáveis.
5. **Nunca commitar dados gerados, `.venv`, modelos ou datasets** (ver `.gitignore`).
6. **Mensagens de commit em PT-BR**, curtas, no formato `fase N: o que mudou`.
7. **Trabalho direto em `main`** por enquanto.

## Idioma e tom

PT-BR, casual. O dono quer entender cada passo: explicar o conceito antes de executar e registrar o que foi feito.

## Estrutura

- `infra/` docker compose (LiteLLM, Langfuse, Postgres; também a imagem OpenHands e o proxy `egress` da versão antiga, sem uso por enquanto). Toda chamada de modelo passa pelo gateway LiteLLM (`infra/gateway/config.yaml`).
- `agents/<nome>.md`: um GATO por arquivo. Frontmatter: `nick`, `papel` (`lider` planeja com o dono | `time` executa cards), `especialidade`, `role`, `personality`, `memory`, `model`, `temperature`, `daily_budget_usd`, `cat` (shape/pattern/accessory). O corpo são instruções extras do dono. Editados pelo painel (tela Gatos) e versionados: depois de salvar, commitar.
- `src/leona_agent/agents.py` carregar/validar/salvar gatos. `keys.py` chave virtual por gato no gateway (orçamento diário); criada ao salvar no painel ou com `leona keys sync`.
- `src/leona_agent/projetos.py`: PROJETO EM PLANEJAMENTO, em `dados/projetos/<slug>.json` (ignorado pelo git). Etapas `ideia -> escopo -> time -> cards -> pronto`; resumo, segmentos (com o time de cada um), lacunas do time, cards (segmento, título, descrição, critérios de aceite, responsável, depende_de, tamanho P/M/G) e a conversa. As funções daqui são as únicas que mudam o projeto e validam tudo (responsável precisa estar no time, dependência existe, sem ciclo). `marcar_pronto` só passa sem `problemas()`; mexer em segmento/card depois de pronto volta para revisão.
- `src/leona_agent/planner.py`: o LÍDER. Cada mensagem do dono é um turno: prompt com as etapas + time disponível + estado do projeto + conversa; o líder usa ferramentas (`atualizar_resumo`, `definir_etapa`, `salvar_segmento`, `definir_lacunas`, `salvar_card`, `remover_*`, `marcar_pronto`) que salvam na hora (o painel acompanha ao vivo enquanto ele pensa). Erro de ferramenta volta para o líder corrigir; erro do modelo vira fala no chat.
- EXECUÇÃO (`execucao.py` + `openhands.py`): projeto pronto -> o dono executa um card de cada vez (`POST /api/projetos/<slug>/executar`). O código mora em `~/leona-projects/<slug>` (repo git próprio, criado com AGENTS.md gerado do plano). Cada card roda na branch `card/<id>`: o OpenHands do gato responsável recebe personalidade + projeto + card + critérios + o que já foi feito (+ ajuste pedido), o leona commita, e o card vai para `revisar`. Aprovar = merge --no-ff na main; pedir ajuste = apaga a branch e roda de novo com o feedback; descartar = volta para a fila. Só começa card cujas dependências estão `feito`. Estado em `dados/projetos/<slug>.exec.json` (separado do plano, para o líder poder conversar durante a execução); card fazendo/revisar/feito não pode ser editado no plano. Log inteiro em `dados/execucoes/<slug>/<card>-<n>.log`; o painel mostra as últimas ações (campo `summary` dos eventos) ao vivo. Painel reiniciado = card `fazendo` vira `falhou` e containers órfãos caem (`recover`). Custo do card = diferença do gasto da chave do gato no gateway.
- OPENHANDS EM CONTAINER: imagem `leona-openhands:1.16.0` (`scripts/build-openhands.sh`, `infra/openhands`), rede INTERNA `leona-agentes` (só `litellm` e o proxy `egress`, allowlist npm/PyPI/GitHub em `infra/egress/allowlist.txt`), só o repo do projeto montado, `--cap-drop ALL`, sem root, limites de memória/CPU/processos. A chave do gato vai por variável de ambiente pelo NOME (`-e K`), nunca na linha de comando. Leva ~45 s para ligar. Cota grátis do Gemini acaba rápido com OpenHands (muitas chamadas).
- CHAT COM O TIME (`chat.py` + `apps.py`): o chat do projeto mistura a conversa do líder (`p.conversa`) com as falas do time (`dados/projetos/<slug>.chat.jsonl`, só acrescenta). Ao pegar/terminar/falhar um card o gato avisa sozinho (`execucao._notify`); ao terminar ele pergunta se pode rodar local. Roteamento de `POST /mensagem` (`chat.route`): `@gato` (apelido ou nome, sem acento) fala com aquele gato; sem @ logo depois de uma pergunta de um gato vai para ele; senão, o líder. Cada gato responde com o próprio modelo, sabendo os cards dele e os últimos passos reais do OpenHands (`chat.situation`), e tem ferramentas: rodar_local, aprovar (SÓ se a mensagem do dono pedir explicitamente: regex APPROVE), pedir_ajuste, executar, parar_local. RODAR LOCAL (`apps.py`): `git archive` da branch do card (ou main) em `dados/apps/`, container da imagem do OpenHands com a cópia montada, sem capabilities, sem root, 1 GB, porta só em 127.0.0.1 (8900-8999), um app por projeto; detecta Next/Vite/npm, FastAPI/Flask ou site estático; sobe em segundo plano e o gato posta a URL no chat. Ele usa a rede bridge (precisa de internet para npm/pip).
- PROVIDERS E MODELOS (`provedores.py`, tela `/modelos/`): o catálogo do gateway continua em `infra/gateway/config.yaml`; o painel só reescreve o trecho entre `# >>> modelos` e `# <<< modelos` e "Aplicar" recria o container do LiteLLM (recusa com card rodando). Providers em `PROVIDERS` (Gemini, OpenRouter; somar outro = entrada lá + variável no compose e no `.env.example`). A chave o dono cola na própria tela: o painel confere no provider, grava em `infra/.env` (0600) e recria o gateway; a API nunca devolve o valor e não deixa remover chave de provider com modelo em uso. OpenRouter tem catálogo público: a tela lista os modelos grátis (`:free`) e marca quem tem tool calling (OpenHands e líder precisam). Não remove modelo em uso por gato ou nos fallbacks. Cada gato escolhe o modelo na tela Gatos, e vale para chat e OpenHands.
- TIME DE OPERAÇÕES (`ops.py`, fatia 1): gatos com especialidade `sre`/`redes` cuidam das máquinas do projeto. Inventário por projeto em `p["ambiente"]["hosts"]` (seção Ambiente da tela do projeto; LAN, Mac mini ou nuvem). Chave SSH própria do leona em `runs/ops/` (ed25519, 0600, fora do git; o dono instala a pública nas VMs); o ssh roda no host com `-F /dev/null`, `IdentitiesOnly`, sem agente SSH do dono, `known_hosts` próprio. Ferramenta `rodar_comando(maquina, comando)` só para o time de ops, com política (`ops.classify`): ler e manutenção rodam direto; ESTRUTURAL (instalar, criar usuário, /etc, porta, serviço novo, terraform/ansible) é recusado e vira card de IaC; PERIGOSO (rm -r, reboot, firewall, SSH/rede, $(...)) só roda depois do OK do dono no chat para aquele comando exato (vale uma vez, 15 min). Tudo auditado em `dados/ops/<slug>.jsonl`. Fatia 2 (a fazer): cards de IaC (Ansible) com `--check --diff` na revisão e aplicar ao aprovar; deploy dos apps nos ambientes.
- SKILLS (`skills.py`, tela `/skills/` e seção Skills na tela do gato): runbooks que o dono ensina, um por arquivo em `skills/<id>.md` (versionado; frontmatter titulo/descricao). O dono DÁ cada skill a gatos específicos (campo `skills` do gato, na tela Gatos, onde também dá para criar uma nova); skill em uso não pode ser apagada. No chat entram como texto no prompt do gato; no OpenHands viram skills NATIVAS (AgentSkills: `<id>/SKILL.md` com name/description) numa pasta temporária montada só leitura em `~/.openhands/skills` (o OpenHands lista nome+descrição e lê o arquivo quando precisa).
- `src/leona_agent/llm.py` cliente do gateway com laço de ferramentas (`chat`), repetição em erro passageiro e teto por mensagem (`budget_usd`).
- `src/leona_agent/panel.py` painel (stdlib, só 127.0.0.1, confere Host, POST só JSON) servindo a API e `web/out`. `leona panel` (porta 8088).
- `web/`: Next.js (export estático). Telas: Projetos (`/`), Gatos (`/gatos/`), Projeto (`/projeto/?p=slug`: chat com o líder à esquerda, o projeto se montando à direita, barra "deixar pronto"). Identidade visual: monocromático estilo Notion + gatos em linha (`web/src/components/Cat.tsx`; as opções de aparência em `agents.py` precisam existir lá, há teste). `scripts/build-web.sh` gera `web/out`.
- `tests/` sem chamar modelo (`uv run pytest`); `conftest.py` isola gatos, projetos e chaves numa pasta temporária.
- `ai-get-knowledge/` plataforma IDP + Lab 1 (tem `CLAUDE.md` próprio).

## Rodando

- Painel: `.venv/bin/leona panel` (NUNCA `uv run` de longa duração: segura a trava do cache do uv). Log em `runs/logs/panel.log`.
- Reiniciar o painel derruba card em andamento (`recover`). Só reinicie quando a API disser que nada está rodando (`execucao.rodando` vazio em todos os projetos). O painel pega a porta antes do `recover()`, então um segundo painel por engano morre sem mexer em nada.
- Depois de mexer no front: `cd web && npm run build` e reiniciar o painel.

## Credenciais

Segredos ficam só em `infra/.env` (ignorado). Um resumo de endereços e senhas fica em `~/Desktop/leona-agent-credenciais.txt`, fora do repo. Chaves virtuais dos gatos em `runs/agent-keys.json` (ignorado).
