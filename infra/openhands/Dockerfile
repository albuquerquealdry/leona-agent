# Imagem onde o OpenHands trabalha: Python 3.12 + Node 22 + git + OpenHands 1.16.0 com todas as dependências fixas.
# Construir: scripts/build-openhands.sh   (gera leona-openhands:1.16.0)
#
# O container só enxerga o worktree do job (montado em /workspace). Ele não tem chave nenhuma além da chave
# virtual do gatinho e só fala com o gateway e com o proxy de saída (ver infra/egress).
FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS node

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates procps \
 && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# requirements.txt = freeze do OpenHands instalado e testado no host (uv pip freeze), para a imagem ser igual.
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/openhands \
 && /opt/openhands/bin/pip install --no-cache-dir -r /tmp/requirements.txt \
 && ln -s /opt/openhands/bin/openhands /usr/local/bin/openhands \
 && rm /tmp/requirements.txt

RUN useradd -m -u 1000 agente
USER agente
ENV HOME=/home/agente OPENHANDS_SUPPRESS_BANNER=1 PYTHONWARNINGS=ignore
WORKDIR /workspace
