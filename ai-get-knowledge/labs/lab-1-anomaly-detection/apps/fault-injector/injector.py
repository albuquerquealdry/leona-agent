"""Injeta falhas aleatórias no target-app e registra o ground truth.

Saídas:
  - EVENTS_PATH (JSONL): um registro por transição (run_start, start, end, error).
  - /metrics na porta 9101: chaos_fault_active{type} (1 durante a falha).

O ground truth NUNCA deve virar feature do modelo: serve só para rotular e para o Grafana.
"""
import json
import os
import random
import signal
import time
import urllib.error
import urllib.request

from prometheus_client import Counter, Gauge, start_http_server

MODE = os.environ.get("MODE", "train")  # train: sem o tipo reservado | test: com ele
SEED = int(os.environ.get("SEED", "42"))
TARGET = os.environ.get("TARGET", "http://target-app:8000")
EVENTS_PATH = os.environ.get("EVENTS_PATH", "/data/events/events.jsonl")
INITIAL_DELAY_S = float(os.environ.get("INITIAL_DELAY_S", "600"))  # normal antes da 1ª falha
GAP_S = (float(os.environ.get("GAP_MIN_S", "300")), float(os.environ.get("GAP_MAX_S", "900")))
DURATION_S = (float(os.environ.get("DUR_MIN_S", "120")), float(os.environ.get("DUR_MAX_S", "360")))
MAX_FAULTS = int(os.environ.get("MAX_FAULTS", "0"))  # 0 = sem limite

HELD_OUT = "degradation"  # só aparece no modo test
TRAIN_TYPES = ["cpu_spike", "memory_leak", "latency", "error_burst"]
ALL_TYPES = TRAIN_TYPES + [HELD_OUT]


def sample_params(rng: random.Random, fault_type: str) -> dict:
    if fault_type == "cpu_spike":
        return {"duty": round(rng.uniform(0.5, 0.95), 2)}
    if fault_type == "memory_leak":
        return {"mb_per_min": round(rng.uniform(10, 40), 1)}
    if fault_type == "latency":
        return {"delay_ms": round(rng.uniform(100, 500))}
    if fault_type == "error_burst":
        return {"error_rate": round(rng.uniform(0.2, 0.6), 2)}
    return {"delay_ms": round(rng.uniform(200, 600)), "error_rate": round(rng.uniform(0.1, 0.4), 2)}


FAULT_ACTIVE = Gauge("chaos_fault_active", "1 enquanto a falha está ativa", ["type"])
FAULTS_TOTAL = Counter("chaos_faults_total", "Falhas injetadas", ["type"])
for t in ALL_TYPES:  # inicializa em 0 para a série existir desde o começo (evita série ausente)
    FAULT_ACTIVE.labels(t).set(0)

_stop = False
_current: dict | None = None


def log_event(**fields) -> None:
    os.makedirs(os.path.dirname(EVENTS_PATH), exist_ok=True)
    with open(EVENTS_PATH, "a") as f:
        f.write(json.dumps({"ts": time.time(), **fields}) + "\n")


def call(method: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{TARGET}/admin/fault", data, {"Content-Type": "application/json"}, method=method
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def on_term(*_):
    global _stop
    _stop = True


def sleep_interruptible(seconds: float) -> None:
    end = time.time() + seconds
    while not _stop and time.time() < end:
        time.sleep(min(1.0, end - time.time()))


def main() -> None:
    global _current
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    rng = random.Random(f"{SEED}-{MODE}")
    types = ALL_TYPES if MODE == "test" else TRAIN_TYPES
    start_http_server(9101)

    log_event(
        event="run_start", mode=MODE, seed=SEED, types=types, held_out=HELD_OUT,
        gap_s=GAP_S, duration_s=DURATION_S, initial_delay_s=INITIAL_DELAY_S,
    )
    sleep_interruptible(INITIAL_DELAY_S)

    n = 0
    while not _stop and (MAX_FAULTS == 0 or n < MAX_FAULTS):
        fault_type = rng.choice(types)
        duration = round(rng.uniform(*DURATION_S))
        params = sample_params(rng, fault_type)
        try:
            resp = call("POST", {"type": fault_type, "duration_s": duration, "params": params})
        except (urllib.error.URLError, OSError) as e:
            log_event(event="error", type=fault_type, error=str(e))
            sleep_interruptible(30)
            continue

        fault_id = resp["id"]
        _current = {"id": fault_id, "type": fault_type}
        log_event(
            event="start", id=fault_id, type=fault_type, params=params,
            planned_duration_s=duration, split=MODE, held_out=fault_type == HELD_OUT,
        )
        FAULT_ACTIVE.labels(fault_type).set(1)
        FAULTS_TOTAL.labels(fault_type).inc()

        sleep_interruptible(duration)
        reason = "completed"
        if _stop:
            reason = "aborted"
            try:
                call("DELETE")
            except (urllib.error.URLError, OSError):
                pass
        log_event(event="end", id=fault_id, type=fault_type, reason=reason)
        FAULT_ACTIVE.labels(fault_type).set(0)
        _current = None
        n += 1
        sleep_interruptible(rng.uniform(*GAP_S))

    log_event(event="run_end", faults=n)


if __name__ == "__main__":
    main()
