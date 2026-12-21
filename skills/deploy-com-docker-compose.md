---
titulo: Deploy com docker compose
descricao: quando o card for preparar o projeto para implantar numa máquina com docker
  compose
---

O leona implanta assim: copia a MAIN aprovada para `~/apps/<projeto>` na máquina e roda `docker compose up -d --build` (sempre com o OK do dono).
- Tenha um `docker-compose.yml` na raiz do repo e um `Dockerfile` por serviço.
- Healthcheck em todo serviço; portas mínimas publicadas; nada de segredo no compose (use variável de ambiente com valor vindo de `.env`, que não vai para o git).
- O comando precisa ser repetível: rodar de novo não pode quebrar nada (volumes nomeados para dados, sem passos manuais).
- Usuário sem root dentro do container sempre que der.
- Depois de implantar, confira com `docker compose ps` e com uma chamada ao healthcheck.
