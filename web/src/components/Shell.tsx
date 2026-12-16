"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Cat } from "./Cat";
import { useApi } from "@/lib/api";

const icon = (d: string) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg>;
const MAIN = [
  { href: "/", label: "Escritório", d: "M3 21h18M5 21V8l7-4 7 4v13M9 21v-5h6v5M9 11h.01M15 11h.01" },
];
const NAV = [
  { href: "/historico/", label: "Histórico", d: "M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2" },
  { href: "/projetos/", label: "Projetos", d: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 11h18" },
  { href: "/diretrizes/", label: "Diretrizes", d: "M6 3h9l4 4v14H6zM14 3v5h5M9 12l2 2 4-4M9 17h6" },
  { href: "/ferramentas/", label: "Ferramentas", d: "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z" },
  { href: "/custo/", label: "Custo", d: "M12 3v18M16.5 7.5C15.8 6.4 14.1 6 12 6c-2.2 0-4 1-4 2.6 0 3.4 8.5 1.4 8.5 5C16.5 15.2 14.5 16 12 16c-2.2 0-4-.5-4.7-1.8" },
  { href: "/gatinhos/", label: "Gatinhos", d: "M5 11c0-3.4 2.7-6 7-6s7 2.6 7 6v3c0 2.8-3 5-7 5s-7-2.2-7-5zM5 8 4 4l4 2M19 8l1-4-4 2M9.5 12v1M14.5 12v1" },
  { href: "/fluxos/", label: "Fluxos", d: "M6 4v8a4 4 0 0 0 4 4h4M6 4a2 2 0 1 0 0 .01M18 16a2 2 0 1 0 0 .01M6 12h6" },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/";
  const git = useApi<string[]>("/api/git", 20000).data ?? [];
  const pending = (useApi<unknown[]>("/api/approvals", 10000).data ?? []).length;
  const on = (href: string) => (href === "/" ? path === "/" : path.startsWith(href.replace(/\/$/, "")));
  return (
    <div className="app">
      <aside className="side">
        <div className="brand"><Cat shape="sitting" pattern="stripes" accessory="bow" mood="happy" size={34} /><div>Leona Agent<small>escritório dos gatos</small></div></div>
        {MAIN.map((n) => <Link key={n.href} href={n.href} className={`nav ${on(n.href) || path.startsWith("/sala") ? "on" : ""}`}>{icon(n.d)}{n.label}{pending > 0 && <span className="tag solid" style={{ marginLeft: "auto" }} title="ações esperando a sua aprovação">{pending}</span>}</Link>)}
        <div className="nav-group">Configurações</div>
        {NAV.map((n) => <Link key={n.href} href={n.href} className={`nav ${on(n.href) ? "on" : ""}`}>{icon(n.d)}{n.label}</Link>)}
        <div className="grow" />
      </aside>
      <main style={{ minWidth: 0 }}>
        {git.length > 0 && (
          <div className="page" style={{ paddingBottom: 0, paddingTop: 22, gap: 0 }}>
            <div className="callout"><span className="ic">i</span><span>Há arquivos de agentes ou fluxos alterados que ainda não foram commitados: <span className="mono">{git.join(", ")}</span>. Peça o commit ao Claude ou rode git commit e git push.</span></div>
          </div>
        )}
        {children}
      </main>
    </div>
  );
}
