# ai-get-knowledge

Plataforma de laboratórios (estilo IDP) para aprender IA aplicada a infraestrutura, construída de forma agêntica. O usuário quer **entender** o que está sendo feito, não só ver pronto.

## Estrutura

- `platform/`: infraestrutura reutilizável (observabilidade, compose). Labs rodam em cima dela.
- `labs/<lab>/`: cada laboratório (apps, pipeline, ml, notebooks).
- `portal/`: MkDocs Material. Cada fase de cada lab tem uma página de conceitos.
- `catalog/`: `catalog-info.yaml` (formato Backstage).
- `templates/`: scaffolds para novos labs.

## Como trabalhar

- Idioma: português (BR), tom casual e direto.
- **Fluxo em 3 momentos por fase** (cada fase tem `portal/docs/lab-1/fase-N/` com 3 páginas):
  1. `1-conceito.md`: o porquê e o modelo mental, com perguntas recolhíveis. **Não construir nada até o usuário dizer que entendeu.**
  2. `2-execucao.md`: roteiro do que rodar e observar. Executar junto com o usuário, passo a passo; no chat só o necessário.
  3. `3-registro.md`: rascunho do que aconteceu de fato (o que construímos, decisões e por quê, o que deu errado, aprendizados). **O agente rascunha, o usuário revisa.** Termina com checklist "Pontos para você revisar".
- Depois do registro revisado, o usuário vai pedir um material para o "wtf" (a definir por ele; não presumir o que é).
- Perguntas de fixação NÃO vão no chat (custam tokens): ficam no portal como `??? question "..."` (bloco recolhível) com a resposta dentro. No chat, só o roteiro do que observar.
- **Reprodutibilidade:** tudo deve ser recriável só com o conteúdo do repo (compose, provisioning, lockfiles, imagens com versão fixa). Nada de passo manual na UI nem estado que só exista num volume. Ao adicionar uma peça, atualizar o README se mudar o "como subir do zero".
- Não commitar nem dar push sem o usuário pedir.
- Python via `uv` (grupos de dependência em `pyproject.toml`). Portal: `make portal`.
- **Notebook x scripts:** notebooks (`labs/*/notebooks/`) são só para contemplação e entendimento (perguntas, gráficos, experimentar); scripts (`labs/*/pipeline/`) fazem o trabalho de verdade e são reproduzíveis. Ambos usam o mesmo módulo (`prom.py`). Notebooks vão pro git sem saídas (`make notebook-clean`).
- Dados e modelos gerados ficam fora do git (ver `.gitignore`).

## Estado

Lab 1, fase 1: concluída (registro aguardando revisão). Fase 2: conceito validado pelo usuário; execução feita; registro (rascunho) aguardando revisão. Injetor em modo `train-fast` ligado desde 2026-11-23 (plano: ~6-7 h de train, depois ~3-4 h de `chaos-test-fast`; ver contagem com `python3 labs/lab-1-anomaly-detection/pipeline/events_summary.py`); ground truth em `labs/lab-1-anomaly-detection/data/events/events.jsonl`; contrato para a fase 3 em `portal/docs/lab-1/contrato-de-dados.md` (manter atualizado). Prometheus (9090), Grafana (3000), target-app (host 8001) e Locust (ciclo de 30 min) sobem com `make up`; dashboard 'Golden Signals' na pasta Lab. Fase 3: conceito entendido pelo usuário; execução em etapas 1-7 (`2-execucao.md`), o usuário executa e confirma cada uma antes da próxima; etapas 1-2 concluídas e 3 em andamento (`signals.py`, `step3_todos_os_sinais.py`, notebook `03_`; gera `data/raw/sinais_bruto.parquet`), cada etapa com script + notebook; scripts em `labs/lab-1-anomaly-detection/pipeline/`). Rodar com `uv run --group lab1 python <script>` (NÃO usar `--only-group`, para não remover o mkdocs do .venv). Fases 4-5 são stubs de página única; ao iniciar uma fase, criar a pasta com os 3 momentos e começar só pelo Conceito.
ATENÇÃO: o Mac dorme (sleep=1 min) e pausa o stack; durante a coleta rodar `make keep-awake` em terminal separado. Pendências: ver anotações do Grafana numa falha real; commit local `497e1ca` ainda não foi enviado (sem credencial GitHub nem `user.name`/`user.email` no git); falta validar recriação do zero em clone limpo.
Portas no host: portal 8000, app 8001, Prometheus 9090, Grafana 3000.
