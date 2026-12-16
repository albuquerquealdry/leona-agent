#!/bin/sh
# Gera o front (Next.js) em web/out, que o `leona panel` serve. Precisa de Node 20+.
set -eu
cd "$(dirname "$0")/../web"
npm ci --no-audit --no-fund
npm run build
echo "front gerado em web/out; rode: uv run leona panel"
