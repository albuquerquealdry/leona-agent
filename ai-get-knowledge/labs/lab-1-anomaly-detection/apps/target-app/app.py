import asyncio
import random
import threading
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app
from pydantic import BaseModel, Field

app = FastAPI(title="target-app")

# Tráfego e erros: counter com labels de baixa cardinalidade (rota, método, status).
REQUESTS = Counter(
    "http_requests_total",
    "Total de requests HTTP",
    ["method", "route", "status"],
)

# Latência: histogram. Os buckets definem a resolução do histogram_quantile().
LATENCY = Histogram(
    "http_request_duration_seconds",
    "Latência das requests HTTP em segundos",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

# Saturação: quantas requests estão sendo atendidas agora.
IN_PROGRESS = Gauge(
    "http_requests_in_progress",
    "Requests em andamento",
)

# Process metrics (CPU, memória, fds) já vêm do registry default do prometheus_client.
# De propósito, NÃO existe nenhuma métrica aqui dizendo "há uma falha ativa": isso seria
# vazar o label para dentro das features. O ground truth vive no fault-injector.
app.mount("/metrics", make_asgi_app())


@app.middleware("http")
async def instrument(request: Request, call_next):
    if request.url.path.startswith("/metrics"):
        return await call_next(request)

    IN_PROGRESS.inc()
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Usa o template da rota ("/items/{item_id}"), não a URL real, para não
        # criar uma série nova por valor de parâmetro.
        route = request.scope.get("route")
        route_label = route.path if route else "unmatched"
        LATENCY.labels(request.method, route_label).observe(time.perf_counter() - start)
        REQUESTS.labels(request.method, route_label, str(status)).inc()
        IN_PROGRESS.dec()


# --- Injeção de falhas ------------------------------------------------------

FaultType = Literal["cpu_spike", "memory_leak", "latency", "error_burst", "degradation"]

# falhas ativas: tipo -> parâmetros. Lido a cada request em inject().
ACTIVE: dict[str, dict] = {}
TASKS: dict[str, asyncio.Task] = {}
# memória retida pelo memory_leak (liberada quando a falha termina).
_LEAK: list[bytes] = []


class FaultRequest(BaseModel):
    type: FaultType
    duration_s: float = Field(gt=0, le=3600)
    # cpu_spike: duty (0-1) | memory_leak: mb_per_min
    # latency: delay_ms | error_burst: error_rate (0-1) | degradation: delay_ms + error_rate
    params: dict = {}


async def inject():
    """Dependency aplicada às rotas de carga: atraso e erro injetados."""
    delay_ms = max((f.get("delay_ms", 0) for f in ACTIVE.values()), default=0)
    error_rate = max((f.get("error_rate", 0) for f in ACTIVE.values()), default=0)
    if delay_ms:
        await asyncio.sleep(delay_ms / 1000)
    if error_rate and random.random() < error_rate:
        raise HTTPException(status_code=500, detail="falha injetada")


def _burn_cpu(stop: threading.Event, duty: float) -> None:
    # Ciclos de 100ms: ocupa `duty` do ciclo e dorme o resto. Como a thread disputa o GIL
    # com o event loop, a CPU sobe e a latência das outras requests também.
    period = 0.1
    while not stop.is_set():
        end = time.perf_counter() + period * duty
        while time.perf_counter() < end:
            pass
        time.sleep(period * (1 - duty))


async def _leak_memory(mb_per_min: float, stop: asyncio.Event) -> None:
    chunk = int(mb_per_min * 1024 * 1024 / 60)  # bytes por segundo
    while not stop.is_set():
        # b"\x01" * n preenche a memória de fato (bytearray(n) seria zerado de forma
        # preguiçosa e o RSS não subiria).
        _LEAK.append(b"\x01" * chunk)
        await asyncio.sleep(1)


async def _run_fault(fault_id: str, req: FaultRequest) -> None:
    stop_async = asyncio.Event()
    stop_thread = threading.Event()
    p = req.params
    ACTIVE[req.type] = {"id": fault_id, **p}
    try:
        if req.type == "cpu_spike":
            threading.Thread(
                target=_burn_cpu, args=(stop_thread, float(p.get("duty", 0.7))), daemon=True
            ).start()
        elif req.type == "memory_leak":
            asyncio.create_task(_leak_memory(float(p.get("mb_per_min", 20)), stop_async))
        await asyncio.sleep(req.duration_s)
    finally:
        stop_async.set()
        stop_thread.set()
        ACTIVE.pop(req.type, None)
        TASKS.pop(req.type, None)
        if req.type == "memory_leak":
            _LEAK.clear()


admin = APIRouter(prefix="/admin")


@admin.post("/fault")
async def start_fault(req: FaultRequest):
    if req.type in ACTIVE:
        raise HTTPException(status_code=409, detail=f"{req.type} já está ativa")
    fault_id = uuid.uuid4().hex[:8]
    TASKS[req.type] = asyncio.create_task(_run_fault(fault_id, req))
    return {"id": fault_id, "type": req.type, "duration_s": req.duration_s}


@admin.get("/fault")
async def list_faults():
    return ACTIVE


@admin.delete("/fault")
async def abort_faults():
    """Cancela todas as falhas ativas (o finally de _run_fault libera os recursos)."""
    aborted = list(TASKS)
    for task in TASKS.values():
        task.cancel()
    return {"aborted": aborted}


# --- Rotas de carga ---------------------------------------------------------

work = APIRouter(dependencies=[Depends(inject)])


@work.get("/")
async def root():
    return {"status": "ok"}


@work.get("/items/{item_id}")
async def get_item(item_id: int):
    # Latência "normal": ~20ms com variação, e 1% de erro de base.
    await asyncio.sleep(random.gauss(0.02, 0.005))
    if random.random() < 0.01:
        raise HTTPException(status_code=500, detail="falha aleatória de base")
    return {"id": item_id}


@work.get("/compute")
async def compute():
    # Endpoint mais pesado: gasta um pouco de CPU de verdade.
    n = random.randint(20_000, 40_000)
    total = sum(i * i for i in range(n))
    await asyncio.sleep(random.gauss(0.05, 0.01))
    return {"n": n, "total": total}


app.include_router(work)
app.include_router(admin)
