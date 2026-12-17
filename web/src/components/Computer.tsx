"use client";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

export type Passo = {
  t: string; tipo: "terminal" | "ler" | "criar" | "editar" | "pensar" | "fim" | "erro" | "outro"; titulo: string; erro: boolean;
  pensamento?: string; comando?: string; saida?: string; codigo_saida?: number | null; caminho?: string; codigo?: string; antes?: string; nota?: string;
};
type Atividade = { tentativa: number; status: string; inicio?: string; passos: Passo[] };

const ICON: Record<Passo["tipo"], string> = { terminal: "$", ler: "leu", criar: "novo", editar: "edit", pensar: "pensa", fim: "fim", erro: "erro", outro: "·" };

/** O computador do gato: o OpenHands trabalhando, passo a passo (pensamento, comando + saída, arquivo + código). */
export function Computer({ slug, card, live, nick, tentativa }: { slug: string; card: string; live: boolean; nick: string; tentativa?: number }) {
  const [data, setData] = useState<Atividade | null>(null);
  const [open, setOpen] = useState<Record<number, boolean>>({});
  const [follow, setFollow] = useState(true);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try { const d = await api<Atividade>(`/api/projetos/${slug}/cards/${card}/atividade${tentativa ? `?t=${tentativa}` : ""}`); if (alive) setData(d); } catch { /* tenta de novo no próximo ciclo */ }
    };
    load();
    if (!live) return () => { alive = false; };
    const t = setInterval(load, 2000);
    return () => { alive = false; clearInterval(t); };
  }, [slug, card, live, tentativa]);

  useEffect(() => { if (follow && box.current) box.current.scrollTop = box.current.scrollHeight; }, [data, follow]);

  const passos = data?.passos ?? [];
  const start = passos[0] ? new Date(passos[0].t).getTime() : 0;   // o container conta em UTC: mede a partir do 1º passo
  const rel = (t: string) => { const s = Math.max(0, Math.round((new Date(t).getTime() - start) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  const last = passos.length - 1;

  return (
    <div className="computer">
      <div className="computer-bar">
        <span className="lights"><i /><i /><i /></span>
        <span>computador de {nick}{data?.tentativa && data.tentativa > 1 ? ` · tentativa ${data.tentativa}` : ""}</span>
        <span className="grow" />
        {live && <span className="rec"><span className="dot spin" /> ao vivo</span>}
        <span className="faint">{passos.length} passos</span>
      </div>
      <div className="screen" ref={box} onScroll={(e) => { const el = e.currentTarget; setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 40); }}>
        {passos.length === 0 && <div className="step faint">{live ? "ligando o computador (o OpenHands leva uns 45 s)…" : "sem registro desta tentativa"}</div>}
        {passos.map((p, i) => {
          const isOpen = open[i] ?? (live && i === last) ?? false;
          const body = !!(p.pensamento || p.comando || p.saida || p.codigo || p.nota);
          return (
            <div key={i} className={`step t-${p.tipo} ${p.erro ? "bad" : ""} ${live && i === last ? "now" : ""}`}>
              <button type="button" className="step-head" onClick={() => body && setOpen({ ...open, [i]: !isOpen })} aria-expanded={isOpen}>
                <span className="ico">{ICON[p.tipo]}</span>
                <span className="ttl">{p.titulo}{p.caminho && p.tipo !== "terminal" && <span className="path"> {p.caminho}</span>}</span>
                {p.erro && <span className="err">{p.codigo_saida != null ? `saiu ${p.codigo_saida}` : "erro"}</span>}
                <span className="when">{rel(p.t)}</span>
              </button>
              {p.tipo === "terminal" && p.comando && <div className="cmd">$ {p.comando}</div>}
              {isOpen && (
                <div className="step-body">
                  {p.pensamento && <p className="thought">{p.pensamento}</p>}
                  {p.saida && <pre className="out">{p.saida}</pre>}
                  {p.antes && <pre className="code del">{p.antes}</pre>}
                  {p.codigo && <pre className="code">{p.codigo}</pre>}
                  {p.nota && <pre className="note">{p.nota}</pre>}
                </div>
              )}
            </div>
          );
        })}
        {live && <div className="cursor">▍</div>}
      </div>
    </div>
  );
}
