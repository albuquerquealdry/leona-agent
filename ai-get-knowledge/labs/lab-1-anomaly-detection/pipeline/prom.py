"""Cliente mínimo da API HTTP do Prometheus."""
import pandas as pd
import requests

PROM_URL = "http://localhost:9090"
MAX_POINTS = 11_000  # limite do Prometheus por série numa única query_range


class PrometheusError(RuntimeError):
    """Erro devolvido pela API, com a mensagem original do Prometheus."""


def query_range(expr: str, start: float, end: float, step: int = 15) -> pd.DataFrame:
    """Executa uma consulta PromQL num intervalo e devolve um DataFrame.

    - start/end: epoch em segundos (UTC), ambos INCLUSIVOS
    - step: distância em segundos entre os pontos
    - retorno: índice = instante (UTC), uma coluna por série devolvida
    """
    resp = requests.get(
        f"{PROM_URL}/api/v1/query_range",
        params={"query": expr, "start": start, "end": end, "step": step},
        timeout=60,
    )
    body = resp.json()
    if resp.status_code != 200 or body["status"] != "success":
        # a mensagem do Prometheus explica o problema; não jogue fora
        raise PrometheusError(f"HTTP {resp.status_code}: {body.get('error', body)}")

    series = {}
    for result in body["data"]["result"]:
        # o nome da coluna vem dos labels (ex.: "route=/compute,status=200")
        labels = {k: v for k, v in result["metric"].items() if k != "__name__"}
        name = ",".join(f"{k}={v}" for k, v in labels.items()) or "valor"
        timestamps, values = zip(*result["values"])
        series[name] = pd.Series(
            [float(v) for v in values],  # o Prometheus devolve os valores como texto
            index=pd.to_datetime(timestamps, unit="s", utc=True),
        )
    return pd.DataFrame(series)


def align(ts: float, step: int) -> int:
    """Arredonda para baixo, para o múltiplo de `step` mais próximo (a "grade")."""
    return int(ts // step * step)


def query_range_chunked(
    expr: str, start: float, end: float, step: int = 15, chunk_s: int = 24 * 3600
) -> pd.DataFrame:
    """Como query_range, mas em fatias de `chunk_s` segundos, para períodos longos.

    - Alinha start e end na grade de `step`: os instantes passam a ser múltiplos exatos
      de `step` (ex.: 22:14:15), independente de quando a consulta foi feita. Assim,
      extrações feitas em momentos diferentes caem nos mesmos instantes e podem ser unidas.
    - Cada fatia começa UM step depois do fim da anterior. Como start e end são inclusivos,
      começar no mesmo instante duplicaria o ponto da fronteira.
    - `df.attrs["requests"]` guarda quantas chamadas foram feitas.
    """
    if chunk_s % step:
        raise ValueError("chunk_s precisa ser múltiplo de step")
    if chunk_s // step + 1 > MAX_POINTS:
        raise ValueError(f"fatia grande demais: passa de {MAX_POINTS} pontos")

    start, end = align(start, step), align(end, step)
    frames, requests_made, s = [], 0, start
    while s <= end:
        e = min(s + chunk_s, end)
        frame = query_range(expr, s, e, step)
        requests_made += 1
        if not frame.empty:
            frames.append(frame)
        s = e + step

    df = pd.concat(frames).sort_index() if frames else pd.DataFrame()
    df.attrs["requests"] = requests_made
    return df
