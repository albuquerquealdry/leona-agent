#!/bin/sh
# Deploy no Mac mini: puxa a main, passa pelo gate (testes), gera o front, reinicia os serviços e confere
# se estão de pé. Se QUALQUER etapa falhar, volta para o commit anterior e reinicia de novo (rollback).
#
# Uso: scripts/deploy.sh            # só código e painel
#      DEPLOY_INFRA=1 scripts/deploy.sh   # também atualiza o Docker (gateway e Langfuse)
# Cada etapa é um comando trocável por variável (o teste usa isso): DEPLOY_GATE_CMD, DEPLOY_BUILD_CMD,
# DEPLOY_RESTART_CMD, DEPLOY_SMOKE_CMD.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
REMOTE="${DEPLOY_REMOTE:-origin}"; BRANCH="${DEPLOY_BRANCH:-main}"
GATE_CMD="${DEPLOY_GATE_CMD:-uv run pytest -q && uv run leona flow check}"
BUILD_CMD="${DEPLOY_BUILD_CMD:-./scripts/build-web.sh}"
RESTART_CMD="${DEPLOY_RESTART_CMD:-./scripts/restart-services.sh}"
SMOKE_CMD="${DEPLOY_SMOKE_CMD:-./scripts/smoke-panel.sh}"
LOG="$ROOT/runs/deploys.log"; mkdir -p "$ROOT/runs"
log() { printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$*" | tee -a "$LOG"; }

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  log "ABORTADO: há alterações não commitadas em arquivos versionados. Commite ou descarte antes do deploy."; exit 3
fi
PREV="$(git rev-parse HEAD)"
git fetch -q "$REMOTE" "$BRANCH" || { log "ABORTADO: não consegui buscar $REMOTE/$BRANCH"; exit 3; }
NEW="$(git rev-parse "$REMOTE/$BRANCH")"
if [ "$PREV" = "$NEW" ]; then log "nada a fazer: já está em $(git rev-parse --short HEAD)"; exit 0; fi
git merge -q --ff-only "$REMOTE/$BRANCH" || { log "ABORTADO: a main local divergiu de $REMOTE/$BRANCH (só aceito avanço direto)"; exit 3; }
log "deploy $(git rev-parse --short "$PREV") -> $(git rev-parse --short "$NEW")"

rollback() {
  log "FALHOU em: $1. Voltando para $(git rev-parse --short "$PREV")"
  git reset -q --hard "$PREV"
  if sh -c "$BUILD_CMD" && sh -c "$RESTART_CMD"; then log "rollback concluído, rodando a versão anterior"; exit 1; fi
  log "ROLLBACK TAMBÉM FALHOU: intervenção manual necessária (código já está em $(git rev-parse --short "$PREV"))"; exit 2
}
sh -c "$GATE_CMD"    || rollback "gate (testes)"
sh -c "$BUILD_CMD"   || rollback "build do front"
sh -c "$RESTART_CMD" || rollback "reinício dos serviços"
sh -c "$SMOKE_CMD"   || rollback "teste de fumaça"
log "deploy concluído em $(git rev-parse --short HEAD)"
