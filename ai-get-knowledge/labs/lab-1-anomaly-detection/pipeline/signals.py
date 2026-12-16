"""Os sinais do target-app e a extração deles para uma tabela só (formato "largo")."""
import pandas as pd

from prom import align, query_range_chunked

JOB = 'job="target-app"'


def _quantil(q: float) -> str:
    return (
        f"histogram_quantile({q}, sum by (le) "
        f'(rate(http_request_duration_seconds_bucket{{{JOB}}}[1m])))'
    )


SIGNALS = {
    # Tráfego, erros e latência vêm de counters/histograms: precisam de rate() sobre uma janela.
    "trafego_rps": f"sum(rate(http_requests_total{{{JOB}}}[1m]))",
    # SEM `or vector(0)` de propósito: se não existe nenhum 5xx, a série some (NaN) e a
    # gente decide depois o que fazer. Com vector(0), o Prometheus inventa zeros até nos buracos.
    "erros_rps": f'sum(rate(http_requests_total{{{JOB},status=~"5.."}}[1m]))',
    "lat_p50": _quantil(0.5),
    "lat_p95": _quantil(0.95),
    "lat_p99": _quantil(0.99),
    # Saturação: CPU é counter (rate); memória e concorrência são gauges (valor direto).
    "cpu_cores": f"rate(process_cpu_seconds_total{{{JOB}}}[1m])",
    "mem_mb": f"process_resident_memory_bytes{{{JOB}}} / 1e6",
    "em_andamento": f"http_requests_in_progress{{{JOB}}}",
    # Colunas de QUALIDADE (não são features): dizem o quanto confiar nas demais.
    # Quantas coletas existem na janela de 1 min usada pelos rate()? O normal é 4.
    "amostras_1m": f"count_over_time(up{{{JOB}}}[1m])",
    # Há quantos segundos foi a última coleta? O normal é no máximo ~15.
    "idade_amostra_s": f"time() - timestamp(up{{{JOB}}})",
}


def extract_wide(start: float, end: float, step: int = 15, chunk_s: int = 24 * 3600) -> pd.DataFrame:
    """Extrai todos os SIGNALS e devolve UMA tabela na grade completa de `step` segundos.

    Instantes sem nenhum dado aparecem como linhas de NaN (a grade é completa).
    """
    colunas = {}
    for nome, expr in SIGNALS.items():
        df = query_range_chunked(expr, start, end, step, chunk_s)
        if df.empty:
            colunas[nome] = pd.Series(dtype="float64")
            continue
        if df.shape[1] != 1:
            raise ValueError(f"{nome}: esperava 1 série e vieram {df.shape[1]} ({list(df.columns)})")
        colunas[nome] = df.iloc[:, 0]

    wide = pd.DataFrame(colunas)
    grade = pd.date_range(
        pd.to_datetime(align(start, step), unit="s", utc=True),
        pd.to_datetime(align(end, step), unit="s", utc=True),
        freq=f"{step}s",
    )
    return wide.reindex(grade).rename_axis("ts")
