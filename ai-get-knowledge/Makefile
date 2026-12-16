.PHONY: help portal portal-build up down logs chaos-train chaos-test chaos-train-fast chaos-test-fast chaos-stop notebook notebook-clean keep-awake

COMPOSE = docker compose -f platform/compose/docker-compose.yml

help:
	@echo "Targets:"
	@echo "  up            Sobe a plataforma (Prometheus, ...)"
	@echo "  down          Derruba a plataforma (mantém os dados)"
	@echo "  logs          Segue os logs dos containers"
	@echo "  chaos-train   Liga o injetor de falhas (sem o tipo reservado)"
	@echo "  chaos-test    Liga o injetor de falhas (inclui o tipo reservado)"
	@echo "  chaos-train-fast  Como chaos-train, com calendário comprimido (~13 falhas/hora)"
	@echo "  chaos-test-fast   Como chaos-test, com calendário comprimido"
	@echo "  chaos-stop    Desliga o injetor (aborta a falha em curso)"
	@echo "  keep-awake    Impede o Mac de dormir (rodar num terminal separado durante a coleta)"
	@echo "  notebook      Abre o JupyterLab nos notebooks do lab 1"
	@echo "  notebook-clean Limpa as saídas dos notebooks (rodar antes de commitar)"
	@echo "  portal        Sobe o portal de conhecimento em http://localhost:8000"
	@echo "  portal-build  Gera o site estático em portal/site"

portal:
	uv run --only-group portal mkdocs serve -f portal/mkdocs.yml

portal-build:
	uv run --only-group portal mkdocs build -f portal/mkdocs.yml

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

chaos-train:
	MODE=train $(COMPOSE) --profile chaos up -d --build --no-deps fault-injector

chaos-test:
	MODE=test $(COMPOSE) --profile chaos up -d --build --no-deps fault-injector

chaos-stop:
	$(COMPOSE) --profile chaos stop fault-injector

# Calendário comprimido: espaço de 90-180s e duração de 90-180s entre falhas.
FAST = INITIAL_DELAY_S=120 GAP_MIN_S=90 GAP_MAX_S=180 DUR_MIN_S=90 DUR_MAX_S=180

chaos-train-fast:
	$(FAST) MODE=train $(COMPOSE) --profile chaos up -d --build --no-deps fault-injector

chaos-test-fast:
	$(FAST) MODE=test SEED=43 $(COMPOSE) --profile chaos up -d --build --no-deps fault-injector

notebook:
	uv run --group lab1 jupyter lab --notebook-dir labs/lab-1-anomaly-detection/notebooks

notebook-clean:
	uv run --group lab1 jupyter nbconvert --clear-output --inplace labs/lab-1-anomaly-detection/notebooks/*.ipynb

# O Mac dorme após 1 min ocioso e isso pausa os contêineres (buracos nos dados e labels
# desalinhados). Rode num terminal separado e deixe aberto; Ctrl+C para liberar.
keep-awake:
	caffeinate -ims
