"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Cat } from "./Cat";

const icon = (d: string) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg>;
const NAV = [
  { href: "/", label: "Projetos", d: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 11h18", match: ["/projeto"] },
  { href: "/gatos/", label: "Gatos", d: "M5 11c0-3.4 2.7-6 7-6s7 2.6 7 6v3c0 2.8-3 5-7 5s-7-2.2-7-5zM5 8 4 4l4 2M19 8l1-4-4 2M9.5 12v1M14.5 12v1", match: [] },
  { href: "/ambiente/", label: "Ambiente", d: "M4 6h16v5H4zM4 13h16v5H4zM8 8.5h.01M8 15.5h.01", match: [] },
  { href: "/modelos/", label: "Modelos", d: "M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3M6 6h12v12H6zM10 10h4v4h-4z", match: [] },
  { href: "/avaliacao/", label: "Avaliação", d: "M4 20V10M10 20V4M16 20v-7M22 20H2", match: [] },
  { href: "/skills/", label: "Skills", d: "M4 5a2 2 0 0 1 2-2h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM14 3v5h5M8 13h8M8 17h5", match: [] },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/";
  const on = (n: (typeof NAV)[number]) => (n.href === "/" ? path === "/" : path.startsWith(n.href.replace(/\/$/, ""))) || n.match.some((m) => path.startsWith(m));
  return (
    <div className="app">
      <aside className="side">
        <div className="brand"><Cat shape="sitting" pattern="stripes" accessory="bow" mood="happy" size={34} /><div>Leona Agent<small>gatos que planejam com você</small></div></div>
        {NAV.map((n) => <Link key={n.href} href={n.href} className={`nav ${on(n) ? "on" : ""}`}>{icon(n.d)}{n.label}</Link>)}
        <div className="grow" />
      </aside>
      <main style={{ minWidth: 0 }}>{children}</main>
    </div>
  );
}
