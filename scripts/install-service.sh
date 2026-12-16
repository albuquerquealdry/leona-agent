#!/bin/sh
# Instala (ou remove, com --uninstall) o worker e o painel como serviços do macOS (launchd), iniciando no login.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABELS="com.leona.agent com.leona.panel"
[ "${1:-}" = "--uninstall" ] || (cd "$ROOT" && uv sync -q)   # os serviços chamam .venv/bin/leona direto
for label in $LABELS; do
  PLIST="$HOME/Library/LaunchAgents/$label.plist"
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  if [ "${1:-}" = "--uninstall" ]; then rm -f "$PLIST"; echo "removido: $label"; continue; fi
  mkdir -p "$ROOT/runs"
  sed -e "s#@ROOT@#$ROOT#g" -e "s#@UV@#$(command -v uv)#g" "$ROOT/infra/launchd/$label.plist.template" > "$PLIST"
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "instalado: $label (log em $ROOT/runs)"
done
