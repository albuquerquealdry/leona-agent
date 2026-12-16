#!/bin/sh
# Gera infra/.env com segredos aleatórios.
# Não sobrescreve um .env existente (as senhas ficariam fora de sincronia com os volumes).
set -eu
cd "$(dirname "$0")/../infra"
[ -e .env ] && { echo "infra/.env já existe, nada a fazer."; exit 0; }
r() { openssl rand -hex "$1"; }
cat > .env <<ENV
ADMIN_EMAIL=${ADMIN_EMAIL:-admin@leona.local}
POSTGRES_PASSWORD=$(r 16)
REDIS_AUTH=$(r 16)
CLICKHOUSE_PASSWORD=$(r 16)
MINIO_ROOT_PASSWORD=$(r 16)
LANGFUSE_SALT=$(r 16)
LANGFUSE_ENCRYPTION_KEY=$(r 32)
LANGFUSE_NEXTAUTH_SECRET=$(r 32)
LANGFUSE_PUBLIC_KEY=pk-lf-$(r 12)
LANGFUSE_SECRET_KEY=sk-lf-$(r 16)
LANGFUSE_ADMIN_PASSWORD=$(r 12)
LITELLM_MASTER_KEY=sk-$(r 16)
LITELLM_SALT_KEY=sk-$(r 16)
LITELLM_UI_PASSWORD=$(r 12)
LANGFUSE_PORT=3100
LITELLM_PORT=4000
MINIO_PORT=9090
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
GEMINI_API_KEY=
ENV
chmod 600 .env
echo "infra/.env criado."
