"use client";
import { useEffect, useMemo, useState } from "react";
import { api, useApi, usd } from "@/lib/api";
import type { Agente } from "@/lib/types";
import { AgentCat } from "@/components/AgentCat";

type CenRes = { nome: string; nivel: number; acertos: number; vezes: number; erros?: number; taxa: number; custo: number };
type Rodada = { id: string; dataset: string; gato: string; modelo: string; quando: string; nota: number; custo: number; vezes: number;
  parcial?: boolean; nota_texto?: string; commit?: string; langfuse?: boolean; cenarios: CenRes[] };
type Regra = { regra: string; ok: boolean; detalhe: string };
type Tent = { passou: boolean | null; regras: Regra[]; chamadas: { ferramenta: string; args: Record<string, unknown>; resultado: string }[];
  texto: string; pausou: boolean; custo: number; erro: string | null; segundos: number };
type Detalhe = Omit<Rodada, "cenarios"> & { cenarios: (CenRes & { tentativas: Tent[] })[] };
type Prova = { dataset: string; gato: string; cenarios: { nome: string; nivel: number; mensagem: string; origem: string }[] };
type Rodando = { dataset: string; vezes: number; total: number; feitos: string[]; inicio: string; nota?: string; terminou?: boolean; erro?: string | null };
type View = { provas: Prova[]; rodadas: Rodada[]; rodando: Rodando | null; langfuse: string };

const pct = (n: number) => `${Math.round(n * 100)}%`;
const shade = (t: number, n: number) => (n === 0 ? "var(--soft)" : `color-mix(in srgb, var(--strong) ${Math.round(8 + t * 72)}%, var(--paper))`);

/** A prova de cada gato: nota por rodada, cenário a cenário, e o que ele fez em cada tentativa. */
export default function Avaliacao() {
  const v = useApi<View>("/api/avaliacoes", 3000);
  const cats = useApi<Agente[]>("/api/agentes").data ?? [];
  const byName = Object.fromEntries(cats.map((a) => [a.name, a]));
  const [aberta, setAberta] = useState<string | null>(null);

  return (
    <div className="page wide">
      <header className="page-head">
        <h1>Avaliação</h1>
        <p className="lead">A prova de cada gato: cenários escritos a partir de incidentes reais, rodados com o gato de verdade e ferramentas simuladas (nada encosta nas máquinas). Cada rodada mostra se a mudança melhorou ou piorou.</p>
      </header>
      {v.error && <div className="callout"><span className="ic">!</span><span>{v.error}</span></div>}
      {v.data?.provas.map((p) => (
        <ProvaBox key={p.dataset} p={p} cat={byName[p.gato]} rodadas={v.data!.rodadas.filter((r) => r.dataset === p.dataset)}
          rodando={v.data!.rodando?.dataset === p.dataset ? v.data!.rodando : null} langfuse={v.data!.langfuse}
          onOpen={setAberta} onRun={v.reload} />
      ))}
      {aberta && <RodadaDrawer id={aberta} prova={v.data?.provas.find((p) => aberta.startsWith(p.dataset))} onClose={() => setAberta(null)} />}
    </div>
  );
}

function ProvaBox({ p, cat, rodadas, rodando, langfuse, onOpen, onRun }: {
  p: Prova; cat?: Agente; rodadas: Rodada[]; rodando: Rodando | null; langfuse: string; onOpen: (id: string) => void; onRun: () => void }) {
  const completas = useMemo(() => rodadas.filter((r) => !r.parcial).slice().reverse(), [rodadas]);   // mais antiga -> mais nova
  const avulsas = rodadas.filter((r) => r.parcial);
  const ult = completas[completas.length - 1], ant = completas[completas.length - 2];
  const cols = completas.slice(-6);
  const delta = ult && ant ? ult.nota - ant.nota : null;
  return (
    <section className="card av-prova">
      <div className="av-top">
        <AgentCat a={cat} size={40} mood={ult && ult.nota >= 0.9 ? "happy" : "idle"} />
        <div style={{ flex: 1 }}>
          <h2>{cat?.nick ?? p.gato} <span className="faint mono" style={{ fontWeight: 400 }}>{p.dataset}</span></h2>
          <span className="muted" style={{ fontSize: ".86rem" }}>{p.cenarios.length} cenários · {completas.length} rodadas completas</span>
        </div>
        <a className="btn ghost sm" href={langfuse} target="_blank" rel="noreferrer">Abrir no Langfuse ↗</a>
      </div>

      <div className="av-stats">
        <Stat label="Nota atual" value={ult ? pct(ult.nota) : "—"} sub={ult ? `${ult.modelo} · ${ult.quando}` : "nenhuma rodada ainda"} />
        <Stat label="Contra a anterior" value={delta === null ? "—" : `${delta >= 0 ? "+" : "−"}${Math.abs(Math.round(delta * 100))} pts`}
          sub={ant ? `antes: ${pct(ant.nota)}` : "precisa de duas rodadas"} />
        <Stat label="Custo da rodada" value={ult ? usd(ult.custo) : "—"} sub={ult ? `${ult.vezes}x cada cenário` : ""} />
      </div>

      {completas.length > 0 && (
        <div className="av-trend" role="img" aria-label={`Nota por rodada: ${completas.map((r) => pct(r.nota)).join(", ")}`}>
          {completas.map((r, i) => (
            <button key={r.id} className="av-bar" onClick={() => onOpen(r.id)} title={`${r.quando} · ${pct(r.nota)}\n${r.nota_texto || ""}`}>
              <span className="av-bar-v">{pct(r.nota)}</span>
              <span className="av-bar-fill" style={{ height: `${Math.max(4, r.nota * 100)}%` }} />
              <span className="av-bar-l">#{i + 1}</span>
            </button>
          ))}
        </div>
      )}

      {cols.length > 0 && (
        <div className="av-table-wrap">
          <table className="av-table">
            <thead>
              <tr>
                <th>Cenário</th>
                {cols.map((r) => (
                  <th key={r.id} className="av-col">
                    <button className="av-colbtn" onClick={() => onOpen(r.id)} title={r.nota_texto || ""}>
                      <b>#{completas.indexOf(r) + 1}</b> {pct(r.nota)}<small>{r.quando.slice(5)}</small>
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {p.cenarios.map((c) => (
                <tr key={c.nome}>
                  <td className="av-cen" title={c.origem}>
                    <span className="av-nivel">{c.nivel}</span>
                    <span><b>{c.nome}</b><small>&ldquo;{c.mensagem}&rdquo;</small></span>
                  </td>
                  {cols.map((r) => {
                    const x = r.cenarios.find((y) => y.nome === c.nome);
                    if (!x) return <td key={r.id} className="av-cell faint">—</td>;
                    const ok = x.vezes > 0 && x.acertos === x.vezes, zero = x.acertos === 0;
                    return (
                      <td key={r.id} className="av-cell">
                        <button onClick={() => onOpen(r.id)} style={{ background: shade(x.taxa, x.vezes), color: x.taxa > 0.55 ? "var(--paper)" : "var(--text)" }}
                          title={`${c.nome}: ${x.acertos}/${x.vezes}${x.erros ? ` (${x.erros} com erro de infra)` : ""}`}>
                          {ok ? "✓" : zero ? "✗" : "·"} {x.acertos}/{x.vezes}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {cols.length > 0 && (
        <ol className="av-changes">
          {cols.map((r) => <li key={r.id}><b>#{completas.indexOf(r) + 1}</b> <span className="muted">{r.quando}</span> {r.nota_texto || <span className="faint">(sem anotação)</span>}{r.commit && <span className="faint mono"> · {r.commit}</span>}</li>)}
        </ol>
      )}

      <RunBar dataset={p.dataset} rodando={rodando} onRun={onRun} />

      {avulsas.length > 0 && (
        <details className="av-avulsas">
          <summary>{avulsas.length} rodada(s) só com alguns cenários</summary>
          <ul>{avulsas.map((r) => <li key={r.id}><button className="linkish" onClick={() => onOpen(r.id)}>{r.quando}</button> · {r.cenarios.map((c) => `${c.nome} ${c.acertos}/${c.vezes}`).join(", ")} <span className="muted">{r.nota_texto}</span></li>)}</ul>
        </details>
      )}
    </section>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return <div className="av-stat"><span className="av-stat-l">{label}</span><span className="av-stat-v">{value}</span><span className="faint" style={{ fontSize: ".8rem" }}>{sub}</span></div>;
}

function RunBar({ dataset, rodando, onRun }: { dataset: string; rodando: Rodando | null; onRun: () => void }) {
  const [vezes, setVezes] = useState(3), [nota, setNota] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setErr(null);
    try { await api("/api/avaliacoes/rodar", { dataset, vezes, nota }); setNota(""); onRun(); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  if (rodando && !rodando.terminou) {
    const n = rodando.feitos.length;
    return (
      <div className="av-run on">
        <span className="spinner" aria-hidden /> <b>Rodando a prova</b> <span className="muted">desde {rodando.inicio} · {n}/{rodando.total} cenários · {rodando.vezes}x cada</span>
        <div className="av-progress"><span style={{ width: `${(n / rodando.total) * 100}%` }} /></div>
        {rodando.feitos.length > 0 && <div className="av-feitos mono">{rodando.feitos.join("   ")}</div>}
      </div>
    );
  }
  return (
    <div className="av-run">
      {rodando?.erro && <div className="callout"><span className="ic">!</span><span>A última prova falhou: {rodando.erro}</span></div>}
      {err && <div className="callout"><span className="ic">!</span><span>{err}</span></div>}
      <input value={nota} onChange={(e) => setNota(e.target.value)} placeholder="O que mudou desde a última rodada? (ex: troquei o modelo, ajustei a skill)" aria-label="O que mudou" />
      <select value={vezes} onChange={(e) => setVezes(Number(e.target.value))} aria-label="Repetições">
        {[1, 3, 5].map((n) => <option key={n} value={n}>{n}x cada</option>)}
      </select>
      <button className="btn" disabled={busy} onClick={go}>{busy ? "Começando…" : "Rodar a prova"}</button>
    </div>
  );
}

function RodadaDrawer({ id, prova, onClose }: { id: string; prova?: Prova; onClose: () => void }) {
  const d = useApi<Detalhe>(`/api/avaliacoes/${id}`).data;
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const msg = (nome: string) => prova?.cenarios.find((c) => c.nome === nome);
  return (
    <div className="av-scrim" onClick={onClose}>
      <aside className="av-drawer" onClick={(e) => e.stopPropagation()} aria-label="Rodada">
        <header>
          <div>
            <h2>{d ? `${pct(d.nota)} · ${d.quando}` : "Carregando…"}</h2>
            {d && <span className="muted" style={{ fontSize: ".86rem" }}>{d.modelo} · {d.vezes}x cada · {usd(d.custo)}{d.commit ? ` · ${d.commit}` : ""}</span>}
            {d?.nota_texto && <p className="av-what">{d.nota_texto}</p>}
          </div>
          <button className="btn ghost sm" onClick={onClose}>Fechar</button>
        </header>
        {d?.cenarios.map((c) => (
          <details key={c.nome} className="av-det" open={c.acertos < c.vezes}>
            <summary>
              <span className="av-nivel">{c.nivel}</span><b>{c.nome}</b>
              <span className={`av-score ${c.acertos === c.vezes ? "ok" : ""}`}>{c.acertos === c.vezes ? "✓" : c.acertos ? "·" : "✗"} {c.acertos}/{c.vezes}</span>
            </summary>
            {msg(c.nome) && <p className="av-q">Dono: &ldquo;{msg(c.nome)!.mensagem}&rdquo;<small>{msg(c.nome)!.origem}</small></p>}
            {c.tentativas.map((t, i) => (
              <div key={i} className="av-try">
                <div className="av-try-h"><b>Tentativa {i + 1}</b> <span className={t.passou ? "" : "muted"}>{t.erro ? "erro de infra" : t.passou ? "passou" : "reprovou"}</span><span className="faint"> · {t.segundos}s · {usd(t.custo)}</span></div>
                <div className="av-tools">
                  {t.chamadas.length ? t.chamadas.map((k, j) => (
                    <span key={j} className="av-tool" title={`${JSON.stringify(k.args)}\n→ ${k.resultado}`}>{k.ferramenta}</span>
                  )) : <span className="faint">não chamou nenhuma ferramenta</span>}
                  {t.pausou && <span className="av-tool pause">pausou pedindo o OK do dono</span>}
                </div>
                {(t.texto || t.erro) && <blockquote className="av-say">{t.erro || t.texto}</blockquote>}
                <ul className="av-rules">
                  {t.regras.map((r, j) => <li key={j} className={r.ok ? "ok" : "bad"}><span>{r.ok ? "✓" : "✗"}</span>{r.regra}{!r.ok && r.detalhe && <small>{r.detalhe}</small>}</li>)}
                </ul>
              </div>
            ))}
          </details>
        ))}
      </aside>
    </div>
  );
}
