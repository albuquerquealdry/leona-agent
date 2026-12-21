---
titulo: Diagnóstico de serviço Linux
descricao: quando o dono disser que algo caiu, está lento ou pedir para olhar uma
  máquina
---

Olhe antes de mexer e diga o que viu (saída real, nunca suposição):
1. `uptime; free -m; df -h /` (carga, memória, disco)
2. `systemctl --failed` e `systemctl status <serviço> --no-pager | head -20`
3. `journalctl -u <serviço> -n 50 --no-pager`
4. `ss -tlnp` (quem está escutando em qual porta)
5. Docker: `docker ps` e `docker logs --tail 50 <container>`
Manutenção que pode fazer direto: reiniciar o serviço com problema, limpar log velho. Reiniciar SSH, rede, firewall ou a máquina: só com o OK do dono.
Mudança estrutural (instalar, configurar, abrir porta): vira card de IaC.
