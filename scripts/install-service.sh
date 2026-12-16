#!/bin/sh
# Instala (ou remove, com --uninstall) o worker como serviço do macOS (launchd), iniciando no login.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.leona.agent.plist"
if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$(id -u)/com.leona.agent" 2>/dev/null || true
  rm -f "$PLIST"; echo "serviço removido."; exit 0
fi
mkdir -p "$ROOT/runs"
sed -e "s#@ROOT@#$ROOT#g" -e "s#@UV@#$(command -v uv)#g" "$ROOT/infra/launchd/com.leona.agent.plist.template" > "$PLIST"
launchctl bootout "gui/$(id -u)/com.leona.agent" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "serviço instalado. Log: $ROOT/runs/serve.log"
