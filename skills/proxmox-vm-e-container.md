---
titulo: 'Proxmox: VM e container'
descricao: quando for criar ou mudar VM ou container LXC num Proxmox por OpenTofu
  (provider bpg/proxmox)
---

Aprendido na prática neste leona (Proxmox VE 9, provider bpg/proxmox 0.127.0, acesso só por token de API, SEM SSH no nó).

## VM a partir de imagem cloud (Ubuntu)
1. Baixe a imagem com `proxmox_virtual_environment_download_file`:
   - `content_type = "import"` e `datastore_id` = um storage que aceita conteúdo "import" (ex: `local`)
   - `file_name` terminando em `.qcow2` (a imagem cloud do Ubuntu é qcow2; ex: noble-server-cloudimg-amd64.img salvo como .qcow2)
2. No `disk` da VM use `import_from = proxmox_virtual_environment_download_file.<nome>.id`.
   - NUNCA `file_id` para isso: ele precisa de SSH no nó do Proxmox; a API cria a VM sem disco de boot e o apply falha.
3. `agent { enabled = false }`, a menos que você instale o qemu-guest-agent (a imagem cloud não vem com ele e o provider fica esperando).
4. IP fixo em `initialization { ip_config { ipv4 { address = "10.0.0.X/24", gateway = "..." } } }` e o usuário com a chave do leona em `initialization.user_account` (usuário `ubuntu` na imagem cloud).
5. Preparar a VM (Docker etc.): provisioner `remote-exec` conectando no IP fixo, com `cloud-init status --wait` primeiro.

## Container (LXC)
1. SEMPRE `unprivileged = true`. O padrão do provider é privilegiado, e o Proxmox só deixa o root LOGADO na tela criar container privilegiado com features: com token dá 403.
2. Docker dentro do container: `unprivileged = true` + `features { nesting = true, keyctl = true }`.
3. Use um template que EXISTA no alvo (a lista vem no contexto); se não existir, baixe com download_file `content_type = "vztmpl"`.
4. No container o argumento é `start_on_boot` (não `on_boot`).

## Sempre
- vmid livre (a lista de IDs em uso vem no contexto) e IP dentro da faixa que o dono deixou nas notas do alvo.
- Se o dono pediu "máquina"/VM, é VM; container só se ele pedir container.
