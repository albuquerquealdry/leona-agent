"use client";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/api";
import type { Agent, Cost, Meta } from "@/lib/types";
import { Bowl, Cat } from "@/components/Cat";
import { PageHead } from "@/components/ui";
import { CatEditor } from "@/components/CatEditor";

const BLANK: Agent = {
  name: "", role: "", model: "", temperature: 0.2, max_tokens: 4000, budget_usd: 0.05, daily_budget_usd: 0.5, grants: [], profile: { template: "personalizado", tone: "direto", format: "resumo", rules: ["portugues"] },
  cat: { shape: "sitting", pattern: "none", accessory: "none" },
  system: "Você é um gatinho especialista em ...\n\nExplique aqui o que ele deve fazer, o formato da resposta e o que ele nunca deve fazer.",
};

export default function Gatinhos() {
  const ag = useApi<Agent[]>("/api/agents"), meta = useApi<Meta>("/api/meta"), models = useApi<string[]>("/api/models"), cost = useApi<Cost>("/api/cost");
  const [edit, setEdit] = useState<{ agent: Agent; isNew: boolean } | null>(null);
  useEffect(() => { // link direto: /gatinhos/#edit=dev-coder
    const name = new URLSearchParams(location.hash.slice(1)).get("edit"); const a = ag.data?.find((x) => x.name === name);
    if (a && !edit) setEdit({ agent: structuredClone(a), isNew: false });
  }, [ag.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const modelList = models.data ?? Array.from(new Set((ag.data ?? []).map((a) => a.model)));
  if (edit && meta.data)
    return <CatEditor initial={edit.agent} isNew={edit.isNew} meta={meta.data} models={modelList} offline={!!models.error} onBack={() => { setEdit(null); history.replaceState(null, "", location.pathname); ag.reload(); }} />;
  const budget = Object.fromEntries((cost.data?.budgets ?? []).map((b) => [b.agent, b]));
  return (
    <div className="page">
      <PageHead title="Gatinhos" lead="Cada agente é um gatinho com seu próprio modelo, instruções, ferramentas e ração diária. Adote um novo ou edite os que já moram aqui." cat={<Cat shape="round" pattern="spots" accessory="bell" mood="happy" size={64} className="alive" />} />
      {ag.error && <div className="callout"><span className="ic">!</span><span>{ag.error}</span></div>}
      <div className="gallery">
        {(ag.data ?? []).map((a) => (
          <div className="card hover catcard" key={a.name} role="button" tabIndex={0} onClick={() => setEdit({ agent: structuredClone(a), isNew: false })} onKeyDown={(e) => e.key === "Enter" && setEdit({ agent: structuredClone(a), isNew: false })} aria-label={`editar ${a.name}`}>
            <Cat {...a.cat} size={116} label={a.name} />
            <h3>{a.name}</h3><p>{a.role || "sem descrição"}</p><span className="tag mono">{a.model}</span>
            {budget[a.name] && <Bowl size={52} remaining={budget[a.name].max ? 1 - budget[a.name].spend / (budget[a.name].max as number) : 1} />}
          </div>
        ))}
        <div className="card hover catcard adopt" role="button" tabIndex={0} aria-label="adotar um novo gatinho"
          onClick={() => setEdit({ agent: { ...structuredClone(BLANK), model: modelList[0] ?? "gemini-flash" }, isNew: true })}
          onKeyDown={(e) => e.key === "Enter" && setEdit({ agent: { ...structuredClone(BLANK), model: modelList[0] ?? "gemini-flash" }, isNew: true })}>
          <span className="plus">+</span><h3>Adotar um gatinho</h3><p>crie um agente novo e escolha a cara dele</p>
        </div>
      </div>
    </div>
  );
}
