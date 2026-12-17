#!/usr/bin/env bash
# Constrói a imagem onde o OpenHands trabalha (leona-openhands:1.16.0) e sobe o proxy de saída + rede interna.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -t leona-openhands:1.16.0 infra/openhands
(cd infra && docker compose up -d --build egress litellm)
echo "pronto: harness openhands-docker disponível"
