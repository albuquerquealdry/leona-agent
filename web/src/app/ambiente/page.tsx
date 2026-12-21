"use client";
import { useApi } from "@/lib/api";
import type { Projeto } from "@/lib/types";
import Ambiente from "@/components/Ambiente";

/** Ambiente geral: alvos de IaC e máquinas que valem para todos os projetos (e para as tarefas avulsas). */
export default function AmbienteGeral() {
  const env = useApi<Projeto>("/api/ambiente");
  return (
    <div className="page">
      <header className="page-head">
        <h1>Ambiente</h1>
        <p className="lead">Onde os gatos de operações trabalham: cadastre aqui uma vez o seu Proxmox (ou outra infraestrutura) e as máquinas, e todos os projetos enxergam. Assim dá para pedir direto, por exemplo em Tarefas avulsas: "@jujuba sobe um grafana num container".</p>
      </header>
      {env.error && <div className="callout"><span className="ic">!</span><span>{env.error}</span></div>}
      {env.data && <Ambiente p={env.data} onChange={(p) => env.setData(p)} base="/api/ambiente" geral />}
    </div>
  );
}
