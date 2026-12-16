"""Etapa 3: todos os sinais numa tabela só.

Aqui só JUNTAMOS e ENTENDEMOS. Nada é limpo ainda (isso é a etapa 4).
"""
import time
from pathlib import Path

from signals import SIGNALS, extract_wide

STEP = 15
DIAS = 6
RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "sinais_bruto.parquet"

agora = time.time()
t0 = time.time()
w = extract_wide(agora - DIAS * 86400, agora, STEP)
print(f"== 1. tabela ==  {w.shape[0]:,} linhas x {w.shape[1]} colunas | {time.time() - t0:.1f}s")
print(f"de {w.index[0]}  até  {w.index[-1]}\n")

print("== 2. NaN por coluna ==")
nan = w.isna().sum()
print(
    nan.to_frame("nan").assign(pct=(100 * nan / len(w)).round(2)).to_string(),
    "\n",
)

# Pontos centrais: o MESMO buraco visto por sinais diferentes
rate_cols = ["trafego_rps", "cpu_cores", "lat_p95"]
gauge_cols = ["mem_mb", "em_andamento"]
buraco_rate = w["trafego_rps"].isna()
print("== 3. o mesmo buraco, sinais discordando ==")
print(f"linhas em que o tráfego (rate) é NaN:                {int(buraco_rate.sum()):,}")
print(f"  ...e a memória (gauge) TEM valor mesmo assim:      {int((buraco_rate & w['mem_mb'].notna()).sum()):,}")
print(f"  ...e a concorrência (gauge) TEM valor mesmo assim: {int((buraco_rate & w['em_andamento'].notna()).sum()):,}")
print("Gauges são 'segurados' pelo Prometheus por até 5 min (lookback): ele repete o último valor.\n")

print("== 4. confiabilidade da janela do rate() (amostras_1m; o normal é 4) ==")
print(w["amostras_1m"].value_counts(dropna=False).sort_index().to_string(), "\n")

print("== 5. erros_rps ausente: zero de verdade ou buraco? ==")
erro_nan = w["erros_rps"].isna()
janela_ok = w["amostras_1m"] >= 4
print(f"erros_rps NaN com a janela completa (série sumiu: sem nenhum 5xx): {int((erro_nan & janela_ok).sum()):,}")
print(f"erros_rps NaN com janela incompleta/vazia (buraco ou borda):       {int((erro_nan & ~janela_ok).sum()):,}\n")

RAW.parent.mkdir(parents=True, exist_ok=True)
w.to_parquet(RAW)
print(f"== 6. salvo ==  {RAW}  ({RAW.stat().st_size / 1e6:.1f} MB, Parquet)")
