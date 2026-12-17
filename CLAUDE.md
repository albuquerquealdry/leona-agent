# leona-agent

Plataforma pessoal de agentes de IA ("gatos"), rodando no Mac mini.
Remoto: `git@github.com:albuquerquealdry/leona-agent.git` (SSH, branch `main`).

**Recomeço (fase 9):** a versão anterior (Escritório, fluxos, OpenHands, salas) está na tag `v0-escritorio`.
O produto agora cresce aos poucos, uma parte de cada vez. Parte 1: criar e configurar gatos + planejar um projeto
com um gato líder até os cards ficarem prontos para o time. A execução dos cards ainda NÃO existe.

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
- `src/leona_agent/llm.py` cliente do gateway com laço de ferramentas (`chat`), repetição em erro passageiro e teto por mensagem (`budget_usd`).
- `src/leona_agent/panel.py` painel (stdlib, só 127.0.0.1, confere Host, POST só JSON) servindo a API e `web/out`. `leona panel` (porta 8088).
- `web/`: Next.js (export estático). Telas: Projetos (`/`), Gatos (`/gatos/`), Projeto (`/projeto/?p=slug`: chat com o líder à esquerda, o projeto se montando à direita, barra "deixar pronto"). Identidade visual: monocromático estilo Notion + gatos em linha (`web/src/components/Cat.tsx`; as opções de aparência em `agents.py` precisam existir lá, há teste). `scripts/build-web.sh` gera `web/out`.
- `tests/` sem chamar modelo (`uv run pytest`); `conftest.py` isola gatos, projetos e chaves numa pasta temporária.
- `ai-get-knowledge/` plataforma IDP + Lab 1 (tem `CLAUDE.md` próprio).

## Rodando

- Painel: `.venv/bin/leona panel` (NUNCA `uv run` de longa duração: segura a trava do cache do uv). Log em `runs/logs/panel.log`.
- Depois de mexer no front: `cd web && npm run build` e reiniciar o painel.

## Credenciais

Segredos ficam só em `infra/.env` (ignorado). Um resumo de endereços e senhas fica em `~/Desktop/leona-agent-credenciais.txt`, fora do repo. Chaves virtuais dos gatos em `runs/agent-keys.json` (ignorado).
