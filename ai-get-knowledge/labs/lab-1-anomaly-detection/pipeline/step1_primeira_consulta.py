"""Etapa 1: primeira consulta ao Prometheus.

Pergunta: como estava o tráfego (requests/s) na última hora?
"""
import time
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # gera arquivo PNG, sem abrir janela
import matplotlib.pyplot as plt

from prom import query_range

STEP = 15  # segundos: igual ao intervalo de scrape, mais fino que isso não cria informação
EXPR = 'sum(rate(http_requests_total{job="target-app"}[1m]))'

end = time.time()
start = end - 3600  # última hora

df = query_range(EXPR, start, end, STEP)

print("== forma ==")
print(f"linhas: {len(df)}  colunas: {list(df.columns)}")
print(f"esperado: 3600s / {STEP}s = {3600 // STEP} pontos (+1)\n")

print("== primeiras linhas ==")
print(df.head(), "\n")

print("== resumo ==")
print(df["valor"].describe().round(3), "\n")
print(f"valores ausentes (NaN): {int(df['valor'].isna().sum())}\n")

# Buracos: pontos que simplesmente não existem (diferente de NaN, que é um ponto sem valor).
dist = df.index.to_series().diff()
buracos = dist[dist > pd.Timedelta(seconds=STEP * 1.5)]
print("== buracos (distância entre pontos maior que o step) ==")
print(buracos.to_string() if len(buracos) else "nenhum")

out = Path(__file__).resolve().parents[1] / "data" / "plots" / "step1_trafego.png"
out.parent.mkdir(parents=True, exist_ok=True)
ax = df["valor"].plot(figsize=(10, 3.5), title="Tráfego (req/s), última hora")
ax.set_ylabel("req/s")
plt.tight_layout()
plt.savefig(out)
print(f"\ngráfico salvo em: {out}")
