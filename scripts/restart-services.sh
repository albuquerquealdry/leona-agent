#!/bin/sh
# Reinicia o que estiver instalado como serviço (launchd) e, com DEPLOY_INFRA=1, atualiza o Docker.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for label in com.leona.agent com.leona.panel; do
  if launchctl print "gui/$(id -u)/$label" >/dev/null 2>&1; then
    launchctl kickstart -k "gui/$(id -u)/$label" && echo "reiniciado: $label"
  else
    echo "serviço $label não instalado (scripts/install-service.sh), pulando"
  fi
done
if [ "${DEPLOY_INFRA:-0}" = "1" ]; then
  ( cd "$ROOT/infra" && docker compose pull && docker compose up -d ) || exit 1
fi
