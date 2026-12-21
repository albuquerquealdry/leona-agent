---
titulo: 'Proxmox: VM e container'
descricao: quando for criar ou mudar VM ou container LXC num Proxmox por OpenTofu
  (provider bpg/proxmox)
---

Aprendido na prática neste leona (Proxmox VE 9, provider bpg/proxmox 0.127.0, acesso só por token de API, SEM SSH no nó).

## VM a partir de imagem cloud (Ubuntu)
1. Baixe a imagem com `proxmox_virtual_environment_download_file`:
   - `content_type = "import"` e `datastore_id` = um storage que aceita conteúdo "import" (ex: `local`)
   - `url` = o endereço REAL publicado, que termina em `.img`:
     `https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img` (a URL com `.qcow2` NÃO existe: 404)
   - `file_name` = como salvar no Proxmox, terminando em `.qcow2` (ex: `ubuntu-24.04-cloudimg.qcow2`). Só o nome muda,
     o arquivo é o mesmo (a imagem cloud do Ubuntu já é qcow2 por dentro).
   - O recurso foi renomeado para `proxmox_download_file` (o nome antigo ainda funciona na 0.127, com aviso de deprecated).
2. No `disk` da VM use `import_from = proxmox_virtual_environment_download_file.<nome>.id`.
   - NUNCA `file_id` para isso: ele precisa de SSH no nó do Proxmox; a API cria a VM sem disco de boot e o apply falha.
3. `agent { enabled = false }`, a menos que você instale o qemu-guest-agent (a imagem cloud não vem com ele e o provider fica esperando).
4. IP fixo em `initialization { ip_config { ipv4 { address = "10.0.0.X/24", gateway = "..." } } }` e o usuário com a chave do leona em `initialization.user_account` (usuário `ubuntu` na imagem cloud).
5. Preparar a VM (Docker etc.): provisioner `remote-exec` conectando no IP fixo, com `cloud-init status --wait` primeiro.

## Container (LXC)
1. SEMPRE `unprivileged = true`. O padrão do provider é privilegiado, e com token o Proxmox recusa container privilegiado com features (403).
2. Com token de API, a ÚNICA feature permitida é `nesting`. `keyctl`, `fuse`, `mount` e outras dão 403 ("changing feature flags
   (except nesting) is only allowed for root@pam"). Então: `features { nesting = true }` e nada mais.
3. Serviço simples (Grafana, Prometheus, Nginx, banco): instale DIRETO no container pelo pacote oficial (apt), sem Docker.
   Não precisa de feature nenhuma e é mais leve.
4. Precisa mesmo de Docker? Prefira uma VM (receita acima). Docker em LXC só com `nesting` às vezes funciona, mas não é garantido.
5. Use um template que EXISTA no alvo (a lista vem no contexto); se não existir, baixe com download_file `content_type = "vztmpl"`.
6. No container o argumento é `start_on_boot` (não `on_boot`).

## Sempre
- Defina `initialization { hostname = "nome-valido" }` (letras minúsculas, números e hífen; ex: `grafana`). Sem isso o
  Proxmox põe um sozinho ("CT110") e qualquer mudança futura no recurso tenta apagar o hostname: a API recusa (400).
- vmid livre (a lista de IDs em uso vem no contexto) e IP dentro da faixa que o dono deixou nas notas do alvo.

## Mudar algo DENTRO de uma máquina que já existe
- `provisioner "remote-exec"` dentro do recurso da VM/container SÓ roda quando a máquina é criada. Mudar os comandos dele
  depois não faz nada na máquina que já existe.
- Para configurar/atualizar o que roda dentro dela por IaC, use um recurso à parte:
  `resource "terraform_data" "grafana_config" { triggers_replace = [<o que muda, ex: a versão ou o comando>] ... }` com o
  `provisioner "remote-exec"` e a `connection` nele. Quando o gatilho muda, ele roda de novo.
- Se for manutenção (reiniciar, olhar logs), não é IaC: faça pelo chat com rodar_comando.
- Se o dono pediu "máquina"/VM, é VM; container só se ele pedir container.
