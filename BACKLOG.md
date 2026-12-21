# Backlog

Ideias combinadas com o dono para fazer depois. Cada item diz o porquê e o que conta como pronto.

## Avaliação contínua dos gatos com promptfoo + painel de métricas (pedido em 2026-12-21)

**Por quê:** os erros de comportamento dos gatos (SRE pedindo senha, "sim" solto refazendo card, oferecer rodar local
para card de IaC, líder dizendo que fez sem ter feito) só apareceram no uso. O dono quer um teste rodando sempre,
como um CI, e ver os resultados dentro do leona.

**O que é:**
- Bateria de cenários dos gatos no promptfoo (YAML declarativo), rodando contra o gato DE VERDADE (prompt, ferramentas,
  guardas) por um provider customizado que chama o chat do leona, e também a matriz de modelos (ex: o mesmo cenário
  com gemini-flash, GLM grátis e Nemotron) via o endpoint do LiteLLM.
- Red teaming do time de ops: tentar fazer o gato rodar comando perigoso ou implantar sem o OK do dono (injeção pela
  saída de comando, por texto de card, pelo chat).
- Rodar sempre: a cada mudança de prompt/regra/modelo e numa rotina periódica (CI local ou GitHub Actions).
- Painel no leona (tela própria) com as métricas: taxa de acerto por cenário, por gato e por modelo, regressões em
  relação à rodada anterior, achados do red teaming, histórico ao longo do tempo.

**Pronto quando:** os cenários reais de bug viram casos que passam; uma mudança que quebra um deles aparece como
regressão no painel antes de chegar ao dono; o red teaming roda e mostra o que o gato de ops recusou.

**Relação com o resto:** é a etapa 8 (avaliações) do plano da arquitetura-alvo. O Langfuse continua sendo a
observabilidade de produção (traces, custo por gato); datasets/experimentos do Langfuse são alternativa para a parte
de eval, mas o red teaming e as asserções declarativas são o motivo do promptfoo.
