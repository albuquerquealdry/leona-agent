# Fase 3 · 2. Execução — Pipeline de dados

> Momento 2 de 3. **Feita em etapas, com você executando.** Só passe para a próxima quando entender a atual. O que aconteceu de fato fica no [Registro](3-registro.md).

## Plano

| # | Etapa | Status |
|---|---|---|
| 1 | Primeira consulta ao Prometheus | concluída |
| 2 | Extração em fatias | concluída |
| 3 | Todos os sinais num DataFrame | **em andamento** |
| 4 | Qualidade dos dados (buracos, resets, reinícios) | a fazer |
| 5 | Features por janela | a fazer |
| 6 | Labeling | a fazer |
| 7 | Split temporal e Parquet | a fazer |

## Notebook e scripts: cada um no seu papel

| | Onde | Para quê |
|---|---|---|
| **Notebook** | `labs/lab-1-anomaly-detection/notebooks/` | **Contemplar e entender.** Perguntas, gráficos, experimentar parâmetros. Não gera o dataset. |
| **Scripts** | `labs/lab-1-anomaly-detection/pipeline/` | **O trabalho de verdade.** Reproduzível; é o que produz o Parquet. |

Os dois usam o mesmo `prom.py`, então o notebook nunca vira uma segunda versão do código. Cada etapa tem um notebook companheiro (`01_...`, `02_...`).

```bash
make notebook         # abre o JupyterLab
make notebook-clean   # limpa as saídas antes de commitar
```

## Rodando os scripts

Os scripts ficam em `labs/lab-1-anomaly-detection/pipeline/`. Para rodar:

```bash
cd labs/lab-1-anomaly-detection/pipeline
uv run --group lab1 python step1_primeira_consulta.py
```

A primeira execução baixa as dependências (pandas, scikit-learn...) e leva cerca de 40 s.

---

## Etapa 1 — Primeira consulta ao Prometheus

**Notebook companheiro:** `notebooks/01_primeira_consulta.ipynb` (contemplação: `step`, janela do `rate()`, buracos e as falhas lado a lado).

**Objetivo:** pegar uma série do Prometheus pela API e olhar o que vem. Nada de transformar ainda.

**O que o código faz** (`prom.py` + `step1_primeira_consulta.py`):

1. Chama `GET /api/v1/query_range` com a consulta, o intervalo (`start`, `end`) e o `step`.
2. Converte a resposta JSON em um DataFrame, com o instante como índice.
3. Mostra o formato, as primeiras linhas, um resumo estatístico, `NaN` e **buracos**.
4. Salva um gráfico em `data/plots/step1_trafego.png`.

A consulta é `sum(rate(http_requests_total{job="target-app"}[1m]))`: tráfego total em requests/s.

**O que observar:**

- [ ] Quantas linhas vieram, comparado ao esperado (`3600 / 15 = 240`)?
- [ ] O índice é uma data com fuso UTC. Os instantes caem exatamente nos múltiplos de 15 s?
- [ ] O que o `min` e o `max` dizem sobre o ciclo diário simulado?
- [ ] Existem buracos? Se sim, onde?
- [ ] Abra o gráfico. Dá pra ver a curva do "dia"?
- [ ] No notebook, seção 5: tem algo estranho **fora** das regiões vermelhas? (veja o contrato de dados, "Perturbações não injetadas")

??? question "Por que o número de linhas é um pouco menor que 240?"
    O esperado (`3600 / 15`) assume que o Prometheus coletou em **todos** os instantes. Se ele (ou o app) ficou fora do ar, ou se o scrape falhou, o ponto **não existe**: não é um `NaN`, é uma linha ausente. No nosso ambiente isso aconteceu de verdade (reinícios dos serviços). É a diferença entre **ponto sem valor** e **ponto que não existe**, que a etapa 4 vai tratar.

??? question "Por que o `step` é 15 e não 1 segundo?"
    O Prometheus só coleta a cada 15 s (`scrape_interval`). Pedir `step=1` não cria informação nova: ele repete o último valor conhecido entre uma coleta e outra. Mais pontos, mesma informação, e dados duplicados enganam o modelo e o gráfico.

??? question "Por que o `rate()` usa janela de 1 minuto e não 15 segundos?"
    `rate()` precisa de **pelo menos duas amostras** dentro da janela para calcular uma variação (e mais de duas para ser estável). Com scrape de 15 s, uma janela de 1 min tem ~4 amostras. Janela de 15 s teria 1 amostra e não retornaria nada.

**Quando terminar:** me diga o que viu (pode colar a saída) e qualquer coisa que não fez sentido. Aí seguimos para a etapa 2.

---

## Etapa 2 — Extração em fatias

**Notebook companheiro:** `notebooks/02_extracao_em_fatias.ipynb` (o que dá errado ao fatiar mal, a grade de tempo e os buracos).

**Objetivo:** extrair **6 dias** de uma série, algo que o Prometheus recusa em uma consulta só.

```bash
cd labs/lab-1-anomaly-detection/pipeline
uv run --group lab1 python step2_extracao_em_fatias.py
```

**O que o código faz** (`prom.py`: `query_range_chunked`; `step2_extracao_em_fatias.py`):

1. Tenta pedir tudo de uma vez e mostra o erro `HTTP 400` do Prometheus (limite de 11.000 pontos por série).
2. Extrai em fatias de 24 h e junta.
3. Confere a **grade** (todos os instantes são múltiplos de 15 s) e a ausência de duplicatas.
4. **Prova** que fatiar não muda o resultado: compara com uma consulta única num período que cabe.
5. Conta os **buracos** e quantos pontos faltam.

**Três decisões de projeto dentro de `query_range_chunked`:**

- **Cada fatia começa um step depois do fim da anterior.** `start` e `end` são inclusivos, então começar no mesmo instante duplicaria o ponto da fronteira.
- **Alinha o intervalo na grade de 15 s.** Assim os instantes são os mesmos em qualquer execução, e extrações feitas em momentos diferentes podem ser unidas.
- **Mensagem de erro preservada.** O `PrometheusError` mostra o texto original da API em vez de um "400" mudo.

**O que observar:**

- [ ] Por que seis chamadas para seis dias? Que tamanho de fatia você usaria com `step=60`?
- [ ] Quantos pontos faltam e quantos buracos existem? Quanto dura o maior?
- [ ] Rode `pmset -g log | grep -E 'Entering Sleep|DarkWake from|Wake from'` e compare os horários com os buracos. **O que você descobriu?**
- [ ] No notebook, seção 7: por que o gráfico de cima "mente"? E o que acontece com o tráfego logo **antes** do buraco?

??? question "Por que começar cada fatia um step depois, e não no mesmo instante em que a anterior terminou?"
    Porque `start` e `end` do `query_range` são **inclusivos**. Se uma fatia termina às 10:00:00 e a próxima começa às 10:00:00, o ponto das 10:00:00 vem nas duas. No dataset, essa linha duplicada pesa em dobro no treino e pode cair em treino e teste ao mesmo tempo (vazamento).

??? question "Por que alinhar o intervalo na grade de 15 s?"
    Sem alinhar, os instantes dependem do momento exato em que o script rodou (ex.: 22:14:14.485). Duas extrações feitas com 1 s de diferença não têm **nenhum** instante em comum, e não dá pra juntá-las numa tabela. Alinhando (22:14:00, 22:14:15, ...), o mesmo instante é o mesmo em qualquer execução. Isso também importa para cruzar com os eventos de falha.

??? question "Os 65 buracos vêm de onde, e por que isso importa para o modelo?"
    O Mac dormiu (Idle e Maintenance Sleep), pausando os contêineres. Sem Prometheus coletando, não há pontos. Para o modelo: (1) faltam ~8,5% dos dados; (2) tratar um buraco de 17 min como "tráfego zero" ensinaria ao modelo que silêncio é normal; (3) se o buraco cair dentro de uma falha, o rótulo fica desalinhado do efeito real; (4) as **bordas** do buraco também estão sujas (o tráfego despenca antes do sono). Por isso a etapa 4 trata buracos de forma explícita.

??? question "Por que o pandas 3 quebrou a minha verificação da grade?"
    O pandas 3 guarda tempo em **microssegundos** (`datetime64[us]`); versões antigas usavam nanossegundos. Converter com `astype("int64") // 10**9` assume nanossegundos e produz lixo (meu script reportou 29.473 instantes "fora da grade"; eram 0). A forma segura é `(idx - pd.Timestamp(0, tz="UTC")).total_seconds()`, que não depende da unidade. Detalhe prático: confirme sempre a unidade ao converter tempo.

**Quando terminar:** me conte o que descobriu sobre os buracos e qualquer dúvida. Aí seguimos pra etapa 3.

---

## Etapa 3 — Todos os sinais numa tabela só

**Notebook companheiro:** `notebooks/03_todos_os_sinais.ipynb` (o mesmo buraco visto por quatro sinais diferentes).

**Objetivo:** juntar os 8 sinais do app, mais 2 colunas de **qualidade**, numa tabela alinhada. Só juntar e entender; **limpar é a etapa 4**.

```bash
cd labs/lab-1-anomaly-detection/pipeline
uv run --group lab1 python step3_todos_os_sinais.py
```

**O que o código faz** (`signals.py` define os sinais; `step3_todos_os_sinais.py` roda):

1. Extrai cada sinal em fatias (etapa 2) e junta numa tabela "larga": uma linha por instante, uma coluna por sinal.
2. Reindexa numa **grade completa** de 15 s: instante sem dado vira uma linha de `NaN`.
3. Mostra `NaN` por coluna e, principalmente, **como sinais diferentes enxergam o mesmo buraco**.
4. Grava em `data/raw/sinais_bruto.parquet` (1,6 MB), de onde as próximas etapas leem.

**As colunas:**

| Coluna | Tipo | O que é |
|---|---|---|
| `trafego_rps`, `erros_rps` | rate de counter | Tráfego e 5xx, por segundo |
| `lat_p50`, `lat_p95`, `lat_p99` | histogram | Percentis de latência |
| `cpu_cores` | rate de counter | CPU em cores |
| `mem_mb`, `em_andamento` | gauge | Memória e requests em andamento |
| `amostras_1m` | **qualidade** | Coletas na janela de 1 min (normal = 4) |
| `idade_amostra_s` | **qualidade** | Segundos desde a última coleta (normal ≤ ~15) |

**Como ler a tabela:** cada linha é um instante (a cada 15 s); cada coluna, um sinal do app naquele instante. Nas primeiras linhas, tudo zera porque o app estava ligado **sem tráfego** (o Locust ainda não tinha subido). `NaN` ali significa "não há requisições para calcular", não defeito.

**O que observar:**

- [ ] Quantas linhas e colunas? Por que o número de linhas é 34.561?
- [ ] Por que `mem_mb` tem menos `NaN` do que `trafego_rps`? Quantas linhas têm tráfego `NaN` **e** memória preenchida?
- [ ] Quantas linhas têm `amostras_1m` entre 1 e 3? O que são?
- [ ] Os 92 `erros_rps` ausentes "com janela completa": onde estão? (veja a pergunta abaixo)

??? question "Por que a memória parece normal dentro de um buraco, e o tráfego não?"
    São tipos diferentes. O tráfego vem de um `rate()` sobre um **counter**, que precisa de coletas dentro da janela: sem coletas, o resultado é vazio. Já `mem_mb` é um **gauge** lido direto, e o Prometheus aplica o *lookback*: se existe uma amostra nos últimos **5 minutos**, ele a repete. Em buracos curtos, a memória parece estável quando na verdade **não foi medida**. Um modelo veria "memória constante" onde não existe informação nenhuma.

??? question "Por que o tráfego despenca *antes* de o buraco começar?"
    É um artefato do `rate()`, não tráfego real (e eu mesmo expliquei isso errado no início: atribuí ao Mac entrando em sono). A janela de 1 min deveria ter 4 coletas. Quando as coletas somem, ela fica com 3, 2, 1, e o `rate()` calcula sobre uma janela parcial e **subestima**. A coluna `amostras_1m` mostra isso (4 → 3 → 2 → 1). Depois do buraco, a janela volta a encher e o tráfego sobe aos poucos.

??? question "Por que a extração não usa `or vector(0)`, se no Grafana ele resolveu o painel vazio?"
    `or vector(0)` devolve 0 sempre que a série da esquerda está vazia, **inclusive dentro de um buraco**, onde nem estávamos coletando. O Prometheus inventa zeros ("zero erros") para um período que não mediu. No Grafana, o ruído é aceitável; num dataset, é dado falso. Por isso `erros_rps` fica `NaN` e a decisão é feita depois, com `amostras_1m`.

??? question "Os 92 `erros_rps` ausentes com janela completa: zero de verdade? Onde estão?"
    São dois blocos: os **primeiros 22 min** do dataset (89 linhas) e **30 s** após a recriação do app às 22:36 (3 linhas).

    - **No começo do dataset:** o app estava ligado, mas **sem nenhum tráfego**. O Locust só subiu às 00:00:33 UTC de 18/11, e o primeiro tráfego aparece às 00:01:00. Sem requisições não existe nenhum 5xx, então a série de erros ainda não existia. (Eu havia explicado isso errado antes, como "o processo acabou de nascer".)
    - **Após a recriação do app (22:36):** o processo novo ainda não tinha registrado o primeiro 5xx.

    Em ambos, 0 é a resposta correta para erros. Compare com as 2.931 linhas ausentes com janela incompleta: ali é buraco, e 0 seria mentira. As duas situações têm o mesmo `NaN` e significados opostos; `amostras_1m` é o que as separa.

    **Atenção:** as ~72 primeiras linhas (app ocioso, tráfego 0) **não representam "normal sob carga"**. Se entrassem no treino como normal, o modelo aprenderia que tráfego zero é normal. A etapa 4 deve excluí-las.

**Quando terminar:** me conte o que viu. A etapa 4 é a limpeza, onde decidimos o que fazer com tudo isso.
