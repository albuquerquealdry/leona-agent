#!/bin/sh
# Imagem do runner de IaC (OpenTofu) do time de operações.
set -e
cd "$(dirname "$0")/../infra/tofu"
docker build -t leona-tofu:1.13.12 .
