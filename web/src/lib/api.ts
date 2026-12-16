"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export async function api<T = unknown>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, body === undefined ? undefined : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j as { erro?: string }).erro ?? `erro ${r.status}`);
  return j as T;
}

/** Busca `path` ao montar e, se `pollMs`, de tempos em tempos (pausa enquanto o usuário digita num campo). */
export function useApi<T>(path: string | null, pollMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  const load = useCallback(async () => {
    if (!path) return;
    try { const d = await api<T>(path); if (alive.current) { setData(d); setError(null); } }
    catch (e) { if (alive.current) setError((e as Error).message); }
  }, [path]);
  useEffect(() => {
    alive.current = true; load();
    if (!pollMs) return () => { alive.current = false; };
    const t = setInterval(() => { const a = document.activeElement; if (!(a && a.matches("textarea,input,select"))) load(); }, pollMs);
    return () => { alive.current = false; clearInterval(t); };
  }, [load, pollMs]);
  return { data, error, reload: load, setData };
}

export const usd = (n: number | null | undefined) => "US$ " + Number(n ?? 0).toFixed(Number(n) < 0.1 ? 5 : 3);
