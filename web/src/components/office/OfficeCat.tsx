"use client";
import { Cat, type Mood } from "@/components/Cat";
import type { CatCard } from "@/lib/types";

const FALLBACK = { shape: "sitting", pattern: "none", accessory: "none" } as const;

/** Um gato do escritório pelo cartão (apelido, desenho). */
export function OfficeCat({ card, mood = "idle", size = 64, className = "" }: { card?: CatCard; mood?: Mood; size?: number; className?: string }) {
  const c = card?.cat ?? FALLBACK;
  return <Cat shape={c.shape} pattern={c.pattern} accessory={c.accessory} mood={mood} size={size} label={card?.nick ?? "gatinho"} className={className} />;
}

export const nick = (cards: Record<string, CatCard>, name: string) => (name === "voce" ? "Você" : cards[name]?.nick ?? name);
export const byName = (cards: CatCard[]) => Object.fromEntries(cards.map((c) => [c.name, c])) as Record<string, CatCard>;
