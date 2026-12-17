"use client";
import { Cat, type Mood } from "./Cat";
import type { Agente } from "@/lib/types";

export function AgentCat({ a, size = 40, mood = "idle", className = "" }: { a?: Agente; size?: number; mood?: Mood; className?: string }) {
  const c = a?.cat ?? { shape: "sitting", pattern: "none", accessory: "none" };
  return <Cat shape={c.shape} pattern={c.pattern} accessory={c.accessory} mood={mood} size={size} label={a?.nick ?? "gato"} className={className} />;
}
export const byName = (list: Agente[] | null) => Object.fromEntries((list ?? []).map((a) => [a.name, a])) as Record<string, Agente>;
