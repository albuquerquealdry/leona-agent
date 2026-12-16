# Fase 3 · 1. Conceito — Pipeline de dados

> Momento 1 de 3. Leia antes de construir. Quando fizer sentido, a gente parte pra [Execução](2-execucao.md). Fontes e formatos estão no [contrato de dados](../contrato-de-dados.md).

## O que vamos fazer e por quê

Transformar as séries do Prometheus e o log de falhas em **um dataset rotulado**: uma tabela em que cada linha é uma janela de tempo, as colunas são features, e uma coluna diz se a janela é normal ou anômala. É a ponte entre "observabilidade" e "machine learning", e é onde a maior parte do trabalho (e dos erros) acontece.

```mermaid
flowchart LR
    P[(Prometheus)] -- query_range --> E[Extração]
    E --> T[Transformação<br/>alinhar, tratar buracos]
    T --> F[Features<br/>por janela]
    EV[(events.jsonl)] --> L[Labeling]
    F --> L
    L --> S[Split temporal]
    S --> D[(Parquet)]
```

## Extração: `query_range`

A API devolve uma série amostrada em passos fixos (`start`, `end`, `step`). Três coisas a entender:

- **Limite de pontos por consulta.** O Prometheus recusa respostas com mais de ~11 mil pontos por série. Para períodos longos, a extração precisa ser feita em **fatias de tempo** e depois costurada.
- **O `step` define a resolução.** Mais fino que o intervalo de scrape (15s) não cria informação nova, só repete pontos.
- **`rate()` precisa de uma janela com pelo menos ~4 amostras** (1 min com scrape de 15s) para ser confiável.

## Transformação: o dado real é sujo

| Problema | Origem no nosso lab | Decisão necessária |
|---|---|---|
| Série ausente | `status="500"` só existe após o 1º erro | Preencher com 0 (e saber que isso é uma escolha) |
| Reset de contador/processo | `target-app` reiniciado | `rate()` já trata counters; gauges (memória) têm uma queda artificial |
| Buracos de scrape | Prometheus ou app fora do ar | Não interpolar sem olhar; descartar ou marcar |
| `NaN` de divisão | Taxa de erro com tráfego zero | Preencher, descartar ou manter e deixar o modelo lidar |

## Features por janela

O modelo não enxerga "um ponto no tempo"; enxerga **janelas** (ex.: 5 minutos). Para cada janela e cada sinal, calculamos resumos que capturam a *forma* do comportamento:

- **Nível:** média, mediana, máximo.
- **Variabilidade:** desvio padrão, amplitude.
- **Tendência:** inclinação (taxa de variação). É o que distingue um *memory leak* (rampa) de um pico.
- **Razões:** erros sobre o total, p95 sobre p50.

!!! tip "Por que isso importa"
    Um leak e um pico de CPU podem ter o **mesmo valor máximo** numa janela. O que os separa é a forma: um sobe devagar e constante, o outro salta. Sem features de tendência, o modelo não os distingue.

## Labeling: onde o dado vira aprendizado

Para cada janela, a pergunta é: **ela é anômala?** A resposta vem de cruzar a janela com os intervalos `[start, end]` do `events.jsonl`. O difícil é a borda:

- Uma janela que cobre 30% de uma falha é anômala? Regras possíveis: *qualquer sobreposição*, *maioria da janela*, *ou o instante final da janela cair dentro da falha*.
- Cada regra muda o desbalanceamento e o tipo de erro que o modelo aprende.
- **Atraso do efeito:** o leak só fica visível minutos depois do `start`; a memória despenca no `end`.

## Split temporal e vazamento de dados

O split precisa respeitar o tempo e o campo `split` do evento:

- **Treino no passado, teste no futuro.** Embaralhar janelas aleatoriamente deixa janelas vizinhas, quase idênticas por sobreposição, caírem dos dois lados, e o modelo "acerta" por ter visto quase o mesmo dado.
- **O tipo reservado (`degradation`) só pode aparecer no teste.**
- **Janelas com sobreposição** vazam informação entre treino e teste na fronteira. Convém deixar um espaço (*gap*) entre os dois conjuntos.

## Quanto dado é suficiente?

Não existe número mágico, mas dá pra raciocinar com o que o nosso calendário produz:

| | Perfil normal | Perfil `fast` |
|---|---|---|
| Falhas/hora | ~4 | ~13 |
| Por tipo (4 tipos no `train`) | ~1/hora | ~3,3/hora |
| Para ~20 exemplos por tipo | ~20 h | **~6 h** |

O que já temos: **~130 h de normal limpo** (útil para o Isolation Forest, que treina só com normal). O que falta é volume de **falhas**, e é isso que o perfil `fast` acelera.

!!! warning "Trade-off do perfil `fast`"
    Com falhas ocupando ~50% do tempo, sobram menos janelas de normal "puro" entre elas, e as janelas de 5 min frequentemente pegam uma falha só parcialmente. Isso torna a regra de labeling ainda mais importante.

## Parquet

Formato colunar e tipado: lê só as colunas necessárias, preserva tipos e é muito menor que CSV. É o formato de saída do pipeline. Cada versão do dataset deve registrar: intervalo de tempo, regra de labeling, tamanho da janela e a versão do contrato de dados.

## Perguntas pra fixar

??? question "Por que não dá pra embaralhar as janelas aleatoriamente antes de dividir treino e teste?"
    Janelas consecutivas se sobrepõem e são quase idênticas. Num split aleatório, uma janela de treino e sua vizinha de teste contêm praticamente os mesmos pontos, então o modelo parece ótimo na avaliação só porque "já viu" aquilo. Em produção, o modelo sempre prevê o **futuro**, então o split precisa imitar isso: treino antes, teste depois.

??? question "Um leak e um pico de CPU podem ter o mesmo valor máximo em uma janela. Como o modelo os distingue?"
    Pela **forma**, não pelo nível. Features de tendência (inclinação) e de variabilidade capturam isso: o leak tem inclinação positiva constante e baixa variância; o pico tem salto brusco e alta variância. Por isso features só de média ou máximo não bastam.

??? question "Preencher a taxa de erro ausente com 0 é sempre correto?"
    Não. Se a série está ausente porque **ainda não houve nenhum erro**, 0 é correto. Mas se está ausente porque o app estava fora do ar ou o scrape falhou, 0 diz "tudo bem" quando na verdade **não sabemos**. A decisão depende de distinguir os dois casos, usando por exemplo a métrica `up` do alvo.

??? question "Qual o risco de uma janela rotulada como anômala só por tocar na borda da falha?"
    Ela pode conter quase só comportamento normal. O modelo aprende que "comportamento normal às vezes é anômalo" e fica confuso, o que derruba a precisão. Do outro lado, exigir maioria de sobreposição joga fora o início da falha, justamente o momento que mais interessa detectar cedo. Não há regra perfeita: é um compromisso entre precisão e detecção precoce.

## Antes de construir

Nenhum código do pipeline foi escrito. O que vem depois do seu "entendi":

1. Extração em fatias de tempo, do Prometheus para um DataFrame.
2. Transformação: alinhamento, tratamento de buracos e de série ausente.
3. Features por janela e labeling a partir do `events.jsonl`.
4. Split temporal e gravação em Parquet, com metadados da versão do dataset.
