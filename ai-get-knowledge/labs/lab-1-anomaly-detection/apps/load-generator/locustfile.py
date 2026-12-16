import math
import os
import random

from locust import HttpUser, LoadTestShape, between, task

# Um "dia" comprimido: o ciclo completo (vale -> pico -> vale) dura PERIOD_SECONDS.
PERIOD_SECONDS = int(os.getenv("PERIOD_SECONDS", "1800"))
MIN_USERS = int(os.getenv("MIN_USERS", "3"))
MAX_USERS = int(os.getenv("MAX_USERS", "30"))
NOISE = float(os.getenv("NOISE", "0.10"))


class ApiUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(10)
    def get_item(self):
        # name= agrupa as URLs na estatística do Locust (evita uma linha por id).
        self.client.get(f"/items/{random.randint(1, 1000)}", name="/items/{item_id}")

    @task(2)
    def compute(self):
        self.client.get("/compute")

    @task(1)
    def root(self):
        self.client.get("/")


class DailyCycle(LoadTestShape):
    """Curva senoidal começando no vale, com ruído multiplicativo."""

    def tick(self):
        t = self.get_run_time()
        # 0 no vale, 1 no pico.
        phase = 0.5 - 0.5 * math.cos(2 * math.pi * t / PERIOD_SECONDS)
        users = MIN_USERS + (MAX_USERS - MIN_USERS) * phase
        users *= 1 + random.uniform(-NOISE, NOISE)
        return max(1, round(users)), 5
