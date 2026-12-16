# Fase 2 · 1. Conceito — Caos

> Momento 1 de 3. Leia antes de construir. Quando fizer sentido, a gente parte pra [Execução](2-execucao.md).

## O que vamos fazer e por quê

Na fase 1 criamos o **normal**. Agora vamos quebrar o sistema **de propósito e de forma controlada**, anotando exatamente quando e como. Sem isso, o modelo de ML não tem o que aprender: dado real de incidente é raro, desbalanceado e quase nunca vem com o início e o fim anotados.

## Injeção de falhas (chaos engineering, versão mínima)

Chaos engineering parte de uma ideia: em vez de esperar o sistema falhar sozinho, você provoca falhas pequenas, em condições controladas, e observa como ele reage.

Aqui o objetivo é um pouco diferente do SRE clássico. Normalmente a pergunta é "o sistema aguenta?". Para nós, a pergunta é **"qual a assinatura dessa falha nas métricas?"**, porque é essa assinatura que o modelo vai tentar reconhecer.

## As falhas e suas assinaturas

Cada falha mexe em sinais diferentes. Entender isso é o coração da fase:

| Falha | O que fazemos no app | Sinais que mudam | Sinais que **não** mudam |
|---|---|---|---|
| Pico de CPU | Queima CPU no processo por alguns minutos | CPU sobe; latência sobe (o event loop fica ocupado) | Erros, memória |
| Memory leak | Retém memória a uma taxa constante | Memória sobe em **rampa** | Quase tudo o mais, até ficar grave |
| Latência artificial | Adiciona atraso às respostas | p95/p99 sobem; requests em andamento sobem | CPU, erros |
| Rajada de erros | Uma fração das respostas vira 5xx | % de erros sobe | Memória, CPU (a latência pode até cair: falhar rápido é barato) |

```mermaid
flowchart LR
    INJ[Fault injector] -- "POST /admin/fault" --> APP[target-app]
    INJ -- "append" --> LOG[(events.jsonl)]
    APP -- /metrics --> PROM[Prometheus]
    PROM --> GRAF[Grafana]
```

## Ground truth: o log de eventos

Toda injeção é gravada em `events.jsonl`, uma linha por evento:

```json
{"id": "e-0007", "type": "memory_leak", "start": 1763926800.0, "end": 1763927400.0, "params": {"mb_per_min": 20}}
```

Esse arquivo é a **verdade absoluta** do lab: sabemos exatamente o que foi injetado e quando. Na fase 3 ele vira o **label** de cada janela de tempo ("normal" ou "anômala").

!!! warning "O log não é igual ao que as métricas mostram"
    O evento "começa" às 10:00:00, mas o efeito nas métricas só aparece de verdade depois (um leak leva minutos pra ficar visível; o Prometheus só amostra a cada 15s). E o efeito costuma durar um pouco **depois** do fim da injeção. Decidir o que conta como "anômalo" nessa borda é um problema real de labeling, e vamos enfrentá-lo na fase 3.

## Decisões de projeto

- **Agendamento aleatório.** Falhas em horários, durações e intensidades sorteados, com uma semente (`seed`) registrada. Se fossem periódicas, o modelo poderia decorar o relógio em vez de aprender o comportamento.
- **Espaço entre falhas.** O sistema precisa voltar ao normal entre uma injeção e outra. Falhas coladas misturam assinaturas e estragam os labels.
- **Um tipo reservado só para o teste.** Reservamos uma falha combinada (latência alta **e** erros ao mesmo tempo, como uma dependência degradando) que o modelo supervisionado **nunca vê no treino**. Na fase 4, isso mostra o limite de um modelo que só reconhece o que já viu (drift).
- **O injetor fica fora do app.** O app só expõe um endpoint interno `/admin/fault`; quem decide quando e o que injetar é um processo separado. Assim o app continua sendo "o sistema" e o injetor continua sendo "o ambiente".

## Perguntas pra fixar

??? question "Por que as falhas precisam ser aleatórias, e não periódicas (ex.: um leak toda hora cheia)?"
    Um modelo aprende qualquer regularidade disponível, inclusive as erradas. Com falhas periódicas, ele poderia usar "hora do relógio" como pista, acertar no treino e falhar em produção, onde falhas não seguem horário. Aleatoriedade com semente registrada força o modelo a aprender a **assinatura nas métricas**, e a semente mantém o experimento reproduzível.

??? question "Por que a latência pode até cair numa rajada de erros?"
    Um erro devolvido cedo (falhar rápido) costuma ser mais barato que processar a requisição inteira. Se as respostas 5xx saem antes do trabalho pesado, a latência média cai enquanto os erros sobem. Por isso não dá pra detectar toda anomalia olhando um sinal só: erros e latência contam histórias diferentes.

??? question "O que é o ground truth, e por que ele é tão raro em incidentes reais?"
    É o registro exato de quando e o que causou a anomalia. Em produção quase nunca existe de forma limpa: incidentes são descobertos tarde, o início é incerto, e a causa raiz às vezes só aparece no post-mortem. Esse é um dos motivos pelos quais muitos times usam detecção não supervisionada, que não depende de labels. No nosso lab temos um ground truth artificialmente perfeito, o que nos deixa **medir** o quanto cada abordagem acerta ou erra.

??? question "Por que o injetor roda fora do app em vez de dentro dele?"
    Separação de papéis: o app representa o sistema sob observação e o injetor representa o mundo (cargas, falhas, acidentes). Se a lógica de "quando falhar" ficasse no app, o app estaria carregando um comportamento que não existe em produção, e o dataset ficaria menos parecido com um ambiente real.

## Antes de construir

Nenhum código foi escrito para esta fase. O que vem depois do seu "entendi":

1. O endpoint `/admin/fault` no `target-app` (os 4 tipos de falha).
2. O injetor em Python com agendamento aleatório e `events.jsonl`.
3. Os painéis do Grafana mostrando cada falha.
