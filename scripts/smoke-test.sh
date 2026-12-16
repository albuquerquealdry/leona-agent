#!/bin/sh
# Teste de fumaça da fase 1: chama o gateway com o modelo "mock" e confere o trace no Langfuse.
set -eu
cd "$(dirname "$0")/../infra"
set -a; . ./.env; set +a
echo "1) gateway responde?"
curl -sf "localhost:${LITELLM_PORT}/v1/chat/completions" \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"mock","messages":[{"role":"user","content":"smoke test"}]}' \
  | python3 -c "import sys,json;print('   ',json.load(sys.stdin)['choices'][0]['message']['content'])"
echo "2) trace chegou no Langfuse? (aguardando 25s)"
sleep 25
curl -sf -u "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" "localhost:${LANGFUSE_PORT}/api/public/v2/observations?limit=1" \
  | python3 -c "import sys,json;d=json.load(sys.stdin)['data'];print('    ok:',d[0]['name']) if d else (print('    nenhum trace'),sys.exit(1))"
