#!/bin/sh
# Reinicia painel e worker do leona com segurança: recusa se algum card estiver rodando ou na fila
# (reiniciar o worker no meio de um card faz a tentativa recomeçar do passo interrompido).
# Uso: scripts/reiniciar.sh [painel|worker|mcp|tudo]   (padrão: tudo)
# mcp = servidor de ferramentas (leona mcp-ops): como o worker, só reinicia sem card rodando.
set -e
cd "$(dirname "$0")/.."
alvo="${1:-tudo}"
ocupado=$(.venv/bin/python - <<'PY'
from leona_agent import runtime
try:
    with runtime._connect() as c:
        rows = c.execute("select slug, card, tipo from runs where status in ('pendente','rodando')").fetchall()
    print(" ".join(f"{s}/{c}({t})" for s, c, t in rows))
except Exception as e:
    print(f"ERRO-BANCO:{type(e).__name__}")
PY
)
if [ -n "$ocupado" ] && [ "$alvo" != "painel" ]; then
  echo "não reiniciei: ocupado -> $ocupado"; exit 1
fi
mkdir -p runs/logs
if [ "$alvo" = "mcp" ] || [ "$alvo" = "tudo" ]; then
  pkill -f "leona mcp-ops" || true; sleep 1
  nohup .venv/bin/leona mcp-ops >> runs/logs/mcp-ops.log 2>&1 &
  sleep 2
fi
if [ "$alvo" = "worker" ] || [ "$alvo" = "tudo" ]; then
  pkill -f "leona worker" || true; sleep 1
  nohup .venv/bin/leona worker >> runs/logs/worker.log 2>&1 &
fi
if [ "$alvo" = "painel" ] || [ "$alvo" = "tudo" ]; then
  pkill -f "leona panel" || true; sleep 1
  nohup .venv/bin/leona panel >> runs/logs/panel.log 2>&1 &
fi
sleep 3; pgrep -fl "leona (panel|worker|mcp-ops)"
