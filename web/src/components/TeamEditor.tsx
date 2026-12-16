"use client";
import type { Agent, Motor, TeamMember } from "@/lib/types";
import { Cat } from "@/components/Cat";

/** Papéis prontos: um clique preenche papel + área sugerida. Tudo continua editável. */
const PRESETS: { papel: string; area: string; hint: string }[] = [
  { papel: "front", area: "web/**, static/**, templates/**", hint: "páginas, estilos, JS" },
  { papel: "back", area: "app/**, api/**, tests/**, Dockerfile, requirements.txt", hint: "API, regras, testes" },
  { papel: "qa", area: "tests/**", hint: "só testes" },
  { papel: "docs", area: "README.md, docs/**, CHANGELOG.md", hint: "documentação" },
];

export function TeamEditor({ team, setTeam, agents, motors, manager }: {
  team: TeamMember[]; setTeam: (t: TeamMember[]) => void; agents: Agent[]; motors: Record<string, string>; manager: string;
}) {
  const used = new Set(team.map((m) => m.agente));
  const free = agents.filter((a) => a.name !== manager && !used.has(a.name));
  const set = (i: number, patch: Partial<TeamMember>) => setTeam(team.map((m, j) => (j === i ? { ...m, ...patch } : m)));
  const add = (preset?: (typeof PRESETS)[number]) => {
    const pick = free.find((a) => preset && a.name.includes(preset.papel)) ?? free[0];
    if (!pick) return;
    setTeam([...team, { papel: preset?.papel ?? "", agente: pick.name, area: preset ? preset.area.split(/,\s*/) : [], motor: "openhands" }]);
  };
  const byName = Object.fromEntries(agents.map((a) => [a.name, a]));

  return (
    <div className="group"><b>Time do projeto</b>
      <span className="muted" style={{ fontSize: ".84rem" }}>
        O gerente <span className="mono">{manager}</span> divide cada pedido em tarefas e entrega para quem cuida daquela área.
        A área é trava: o que um gatinho mexer fora dela é desfeito. Sem time, o projeto usa um programador só.
      </span>
      {team.map((m, i) => {
        const a = byName[m.agente];
        return (
          <div key={i} className="team-row">
            {a && <Cat {...a.cat} size={44} />}
            <div className="team-fields">
              <div className="row" style={{ alignItems: "center" }}>
                <label className="field fit">Papel<input value={m.papel} onChange={(e) => set(i, { papel: e.target.value })} placeholder="ex: front" style={{ width: 110 }} /></label>
                <label className="field">Gatinho
                  <select value={m.agente} onChange={(e) => set(i, { agente: e.target.value })}>
                    {[a, ...free].filter(Boolean).map((x) => <option key={x!.name} value={x!.name}>{x!.name}{x!.role ? ` · ${x!.role.slice(0, 50)}` : ""}</option>)}
                  </select>
                </label>
                <button className="btn ghost sm fit" onClick={() => setTeam(team.filter((_, j) => j !== i))} aria-label={`tirar ${m.agente} do time`}>×</button>
              </div>
              <label className="field">Área (pastas e arquivos que ele pode alterar; vazio = projeto todo)
                <input className="mono" value={m.area.join(", ")} onChange={(e) => set(i, { area: e.target.value.split(/,\s*/).filter((x, k, arr) => x || k === arr.length - 1) })} placeholder="ex: web/**, static/**" />
              </label>
              <div className="seg" role="radiogroup" aria-label={`motor de ${m.agente}`}>
                {(Object.keys(motors) as Motor[]).map((k) => (
                  <button key={k} type="button" className={m.motor === k ? "on" : ""} aria-pressed={m.motor === k} onClick={() => set(i, { motor: k })} style={{ flexDirection: "row" }}>
                    {motors[k]}
                  </button>))}
              </div>
            </div>
          </div>
        );
      })}
      <div className="row" style={{ gap: 6, alignItems: "center" }}>
        <span className="muted fit" style={{ fontSize: ".84rem" }}>Adicionar:</span>
        {PRESETS.map((p) => <button key={p.papel} className="btn ghost sm fit" disabled={!free.length} onClick={() => add(p)} title={p.hint}>+ {p.papel}</button>)}
        <button className="btn ghost sm fit" disabled={!free.length} onClick={() => add()}>+ outro</button>
      </div>
    </div>
  );
}
