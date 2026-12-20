# Runner do OpenTofu do time de operações: roda plan/apply do código de IaC que o gato escreveu.
# Só o binário oficial (versão e checksum fixos) sobre o alpine; sem root.
FROM alpine:3.22
ARG TOFU_VERSION=1.13.12
ARG TOFU_SHA256=527353c62e14b9204064511e0b41edf01891e920f4ae916bf729513ac850ddc1
RUN apk add --no-cache ca-certificates git openssh-client \
 && wget -qO /tmp/tofu.tgz "https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}/tofu_${TOFU_VERSION}_linux_arm64.tar.gz" \
 && echo "${TOFU_SHA256}  /tmp/tofu.tgz" | sha256sum -c - \
 && tar -xzf /tmp/tofu.tgz -C /usr/local/bin tofu && rm /tmp/tofu.tgz \
 && adduser -D -u 1000 agente
USER agente
WORKDIR /work
ENTRYPOINT ["tofu"]
