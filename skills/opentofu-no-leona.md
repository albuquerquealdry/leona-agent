---
titulo: OpenTofu no leona
descricao: regras para escrever código de infraestrutura que o leona consegue planejar
  e aplicar
---

- Código só em `infra/` do repo do projeto. Providers com versão FIXA (a que vem no contexto).
- Nada de credencial, token ou endpoint no código: o provider lê do ambiente quando o leona roda. Provider vazio basta (`provider "proxmox" {}`).
- Não declare backend: o leona guarda o state. Não rode tofu/terraform: você não tem acesso à infraestrutura; o leona roda o plano e o dono aprova o apply.
- O código descreve a infraestrutura INTEIRA do projeto: apagar um recurso do código destrói ele de verdade. Mantenha o que já existe.
- Exponha cada máquina acessível por SSH no `output "leona_hosts"` (lista de {nome, endereco sem máscara, usuario}): assim ela entra no inventário e o time já consegue entrar.
- O `remote-exec` abre um terminal de verdade: comando que pagina ou espera tecla TRAVA O APPLY PARA SEMPRE. Sempre
  `systemctl --no-pager status ...`, `journalctl --no-pager ...`, `top -b -n1`; nunca `less`, `more`, `vim`, `nano`, `watch`.
  Na dúvida, comece a lista com `export SYSTEMD_PAGER=cat PAGER=cat`.
- Preparar a máquina nova: `remote-exec` com `connection { type = "ssh", host = <ip>, user = <usuario>, private_key = file("/keys/leona_ops") }`.
- Proibido (o leona recusa o plano): `local-exec`, `data "external"`, providers `external`/`local`, caminhos locais da máquina do leona.
- Se o plano falhar, o erro volta para você uma vez: leia o erro inteiro e mexa só no necessário.
