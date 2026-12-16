#!/bin/sh
# Teste de fumaça do deploy: o painel (se estiver no ar) responde e os fluxos continuam válidos.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" && uv run leona flow check >/dev/null || { echo "fluxo inválido"; exit 1; }
if curl -s -m 3 -o /dev/null localhost:8088/api/meta; then
  for i in 1 2 3 4 5; do
    [ "$(curl -s -m 5 -o /dev/null -w '%{http_code}' localhost:8088/api/meta)" = "200" ] && { echo "painel ok"; exit 0; }
    sleep 2
  done
  echo "painel não respondeu 200"; exit 1
fi
echo "painel fora do ar (não instalado como serviço?), só o fluxo foi conferido"
