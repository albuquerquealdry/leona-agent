"""Etapa 2: extração em fatias.

Pergunta: como pegar 6 dias de uma série se o Prometheus só devolve 11.000 pontos por consulta?
"""
import time

import pandas as pd
from pandas.testing import assert_frame_equal

from prom import MAX_POINTS, PrometheusError, align, query_range, query_range_chunked

STEP = 15
EXPR = 'sum(rate(http_requests_total{job="target-app"}[1m]))'
DIAS = 6

agora = time.time()
inicio = agora - DIAS * 86400

# 1) O jeito ingênuo: pedir tudo de uma vez
pontos = DIAS * 86400 // STEP
print("== 1. tudo de uma vez ==")
print(f"{DIAS} dias com step={STEP}s = {pontos:,} pontos (limite: {MAX_POINTS:,})")
try:
    query_range(EXPR, inicio, agora, STEP)
except PrometheusError as e:
    print(f"RECUSADO -> {e}\n")

# 2) Em fatias de 24h
print("== 2. em fatias de 24h ==")
t0 = time.time()
df = query_range_chunked(EXPR, inicio, agora, STEP, chunk_s=24 * 3600)
print(f"pontos: {len(df):,} | chamadas: {df.attrs['requests']} | tempo: {time.time() - t0:.1f}s")
print(f"de {df.index[0]} até {df.index[-1]}")
print(f"esperado se não houvesse buracos: ~{pontos:,} (os dados começam em 17/11)\n")

# 3) A grade: todos os instantes são múltiplos exatos de 15s?
# Atenção: o pandas 3 guarda tempo em microssegundos (datetime64[us]). Converter com
# astype("int64") // 10**9 assume nanossegundos e dá lixo. Use Timedelta, que é independente da unidade.
seg = (df.index - pd.Timestamp("1970-01-01", tz="UTC")).total_seconds()
print("== 3. grade alinhada ==")
print(f"instantes que NÃO são múltiplos de {STEP}s: {int((seg % STEP != 0).sum())}")
print(f"duplicatas no índice: {int(df.index.duplicated().sum())}\n")

# 4) Prova: fatiar e unir dá o mesmo resultado que uma consulta única (num período que cabe)
print("== 4. prova: fatias == consulta única? ==")
fim = align(agora, STEP)
ini = fim - 6 * 3600  # 6 h = 1.440 pontos, cabe em uma consulta só
unica = query_range(EXPR, ini, fim, STEP)
fatiada = query_range_chunked(EXPR, ini, fim, STEP, chunk_s=3600)  # 6 fatias de 1h
fatiada.attrs = {}
try:
    assert_frame_equal(unica, fatiada)
    print(f"IGUAIS: {len(unica)} pontos nos dois jeitos ({6} fatias de 1h)")
except AssertionError as e:
    print("DIFERENTES:", str(e)[:300])

# 5) Buracos no período todo
dist = df.index.to_series().diff()
buracos = dist[dist > pd.Timedelta(seconds=STEP * 1.5)]
span = (df.index[-1] - df.index[0]).total_seconds()
faltam = span / STEP + 1 - len(df)
print(f"\n== 5. buracos no período ({len(buracos)}) ==")
print(f"pontos faltando: {faltam:,.0f} de {span / STEP + 1:,.0f} ({100 * faltam / (span / STEP + 1):.1f}%)")
print("maiores buracos (instante em que o buraco TERMINA, em horário local -03:00):")
maiores = buracos.sort_values(ascending=False).head(8)
for ts, d in maiores.items():
    print(f"  {ts.tz_convert('America/Sao_Paulo'):%d/%m %H:%M} | duração {d}")
print("\nCompare com:  pmset -g log | grep -E 'Entering Sleep|DarkWake from|Wake from'")
