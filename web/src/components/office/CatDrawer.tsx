"use client";
import { useEffect } from "react";
import Link from "next/link";
import { useApi } from "@/lib/api";
import type { CatCard } from "@/lib/types";
import { OfficeCat } from "./OfficeCat";

/** Ficha do gato como um bot: personalidade, o que ele lembra, computador e últimos trabalhos. */
export function CatDrawer({ name, onClose }: { name: string; onClose: () => void }) {
  const { data: c, error } = useApi<CatCard>(`/api/cats/${name}`);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <>
      <div className="of-drawer-bg" onClick={onClose} />
      <aside className="of-drawer" role="dialog" aria-label={c?.nick ?? name}>
        <button className="btn ghost sm of-close" onClick={onClose}>Fechar</button>
        {error && <div className="callout"><span className="ic">!</span><span>{error}</span></div>}
        {c && <>
          <div className="of-hero"><OfficeCat card={c} mood="happy" size={96} /><div><h2 style={{ margin: 0 }}>{c.nick}</h2><div className="muted">{c.role}</div>
            {!c.system && <div className="mono faint" style={{ marginTop: 4 }}>{c.name}</div>}</div></div>
          {c.personality && <section><h3 className="of-label">Personalidade</h3><p style={{ margin: 0 }}>{c.personality}</p></section>}
          <section><h3 className="of-label">O que lembra</h3>
            {c.memory.length ? <ul className="of-list">{c.memory.map((m, i) => <li key={i}>{m}</li>)}</ul> : <p className="muted" style={{ margin: 0 }}>Nada ainda.</p>}</section>
          <section><h3 className="of-label">Computador</h3>
            <dl className="of-kv"><dt>máquina</dt><dd>{c.computer || "—"}</dd><dt>cérebro</dt><dd className="mono">{c.model}</dd></dl></section>
          <section><h3 className="of-label">Últimos trabalhos</h3>
            {c.history?.length ? <ul className="of-list">{c.history.map((h) => <li key={h.id}><Link href={`/sala/?id=${h.id}`}>{h.title}</Link> <span className="muted">· {h.project || "leona-agent"} · {h.status}</span></li>)}</ul>
              : <p className="muted" style={{ margin: 0 }}>Ainda não trabalhou.</p>}</section>
          {!c.system && <Link className="btn ghost sm" href="/gatinhos/" style={{ alignSelf: "flex-start" }}>Editar este gato</Link>}
        </>}
      </aside>
    </>
  );
}
