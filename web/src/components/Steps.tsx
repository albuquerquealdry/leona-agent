"use client";
import type { Projeto } from "@/lib/types";
import { ETAPA, ETAPAS } from "@/lib/labels";

export function Steps({ etapa }: { etapa: Projeto["etapa"] }) {
  const at = ETAPAS.indexOf(etapa);
  return (
    <span className="mini-steps" title={ETAPA[etapa].label}>
      {ETAPAS.map((e, i) => <i key={e} className={i < at ? "done" : i === at ? "on" : ""} />)}
      <span>{ETAPA[etapa].label}</span>
    </span>
  );
}
