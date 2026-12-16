import { useId } from "react";

/* Gatinhos em linha preta, no estilo "how to draw cute cats": contorno fino, corpo gordinho,
   olhos de ponto, bigodes e manchas sólidas. Tudo monocromático: usa --ink (traço) e --paper (preenchimento). */

export type Shape = "sitting" | "round" | "box" | "pointy";
export type Pattern = "none" | "spots" | "stripes" | "patch";
export type Accessory = "none" | "glasses" | "headphones" | "magnifier" | "monocle" | "hat" | "bow" | "scarf" | "bell" | "star";
export type Mood = "idle" | "talk" | "happy" | "sad" | "angry" | "think" | "sleep";
export type CatSpec = { shape: Shape; pattern: Pattern; accessory: Accessory };

export const SHAPE_LABEL: Record<Shape, string> = { sitting: "sentadinho", round: "bolinha", box: "caixinha", pointy: "pontudo" };
export const PATTERN_LABEL: Record<Pattern, string> = { none: "liso", spots: "pintas", stripes: "listras", patch: "mancha" };
export const ACCESSORY_LABEL: Record<Accessory, string> = {
  none: "nenhum", glasses: "óculos", headphones: "fones", magnifier: "lupa", monocle: "monóculo",
  hat: "chapéu", bow: "gravata", scarf: "cachecol", bell: "guizo", star: "estrela",
};
export const TESTER_CAT: CatSpec = { shape: "box", pattern: "none", accessory: "magnifier" };
export const GUARDIAN_CAT: CatSpec = { shape: "box", pattern: "patch", accessory: "star" };
export const SANDBOX_CAT: CatSpec = { shape: "round", pattern: "none", accessory: "hat" };

type Geo = {
  behind: string[];            // atrás do corpo (cauda, orelhas, pernas)
  body: string;                // contorno principal
  front: string[];             // por cima do corpo (patas, braços)
  clip: string;                // área onde manchas aparecem
  fx: number; fy: number; dx: number; s: number; // rosto: centro, meia-distância dos olhos, escala
  top: number; hw: number; neck: number;         // topo da cabeça, meia-largura, altura do pescoço
  stripesFrom: number;         // a partir de que altura o corpo ganha listras
  dy: number;                  // ajuste vertical para centralizar
  bigEyes?: boolean;
};

const GEO: Record<Shape, Geo> = {
  sitting: {
    behind: ["M95 104 C118 106 121 80 108 73"],
    body: "M34 40 L33 14 L50 25 Q60 22 70 25 L87 14 L86 40 C86 54 98 68 98 90 C98 104 92 112 82 112 L38 112 C28 112 22 104 22 90 C22 68 34 54 34 40 Z",
    front: ["M51 112 V93 M69 112 V93", "M44 112 q3.5 6.5 7 0 q3.5 6.5 7 0 M62 112 q3.5 6.5 7 0 q3.5 6.5 7 0"],
    clip: "M34 40 L33 14 L50 25 Q60 22 70 25 L87 14 L86 40 C86 54 98 68 98 90 C98 104 92 112 82 112 L38 112 C28 112 22 104 22 90 C22 68 34 54 34 40 Z",
    fx: 60, fy: 45, dx: 13, s: 1, top: 14, hw: 27, neck: 64, stripesFrom: 62, dy: 2,
  },
  round: {
    behind: ["M24 92 C6 98 3 78 14 70", "M30 48 L29 20 L53 34 Z", "M90 48 L91 20 L67 34 Z"],
    body: "M20 70 a40 40 0 1 0 80 0 a40 40 0 1 0 -80 0 Z",
    front: ["M41 88 q-7 7 0 15 M79 88 q7 7 0 15", "M41 108 q5 7 10 0 M69 108 q5 7 10 0"],
    clip: "M20 70 a40 40 0 1 0 80 0 a40 40 0 1 0 -80 0 Z",
    fx: 60, fy: 64, dx: 15, s: 1.12, top: 30, hw: 34, neck: 96, stripesFrom: 84, dy: 0,
  },
  box: {
    behind: ["M24 34 L28 12 L46 34 Z", "M96 34 L92 12 L74 34 Z",
      "M40 82 V105 H52 V82 M68 82 V105 H80 V82", "M40 91 H52 M40 98 H52 M68 91 H80 M68 98 H80",
      "M36 105 H56 Q58 112 46 112 Q34 112 36 105 Z", "M64 105 H84 Q86 112 74 112 Q62 112 64 105 Z"],
    body: "M24 34 H96 V82 H24 Z",
    front: [],
    clip: "M24 34 H96 V82 H24 Z",
    fx: 60, fy: 57, dx: 17, s: 1.3, top: 34, hw: 36, neck: 84, stripesFrom: 999, dy: 2, bigEyes: true,
  },
  pointy: {
    behind: ["M101 104 C119 106 121 86 111 79"],
    body: "M16 112 C20 90 28 66 32 46 L35 8 L53 28 Q60 26 67 28 L85 8 L88 46 C92 66 100 90 104 112 Z",
    front: ["M52 112 V96 M68 112 V96", "M45 112 q3.5 6.5 7 0 q3.5 6.5 7 0 M61 112 q3.5 6.5 7 0 q3.5 6.5 7 0"],
    clip: "M16 112 C20 90 28 66 32 46 L35 8 L53 28 Q60 26 67 28 L85 8 L88 46 C92 66 100 90 104 112 Z",
    fx: 60, fy: 50, dx: 14, s: 1.05, top: 8, hw: 27, neck: 72, stripesFrom: 70, dy: 2,
  },
};

const f = (n: number) => +n.toFixed(1);

function Face({ g, mood }: { g: Geo; mood: Mood }) {
  const { fx, fy, dx, s } = g;
  const eyeY = fy, ex1 = fx - dx, ex2 = fx + dx, r = 2.7 * s;
  let eyes: React.ReactNode;
  const arc = (x: number, up: boolean) => <path key={x} d={`M${f(x - 4.5 * s)} ${f(eyeY + (up ? 1.5 : -1) * s)} Q${f(x)} ${f(eyeY + (up ? -6 : 5) * s)} ${f(x + 4.5 * s)} ${f(eyeY + (up ? 1.5 : -1) * s)}`} />;
  if (g.bigEyes) {
    const R = 8.5;
    const look = mood === "think" ? [3, -2] : mood === "sad" ? [0, 2] : [0, 0];
    eyes = <>{[ex1, ex2].map((x) => <g key={x}><circle cx={x} cy={eyeY} r={R} className="p" /><circle cx={x + look[0]} cy={eyeY + look[1]} r="3.4" className="s" /></g>)}
      {mood === "angry" && <path d={`M${ex1 - 10} ${eyeY - 14} L${ex1 + 8} ${eyeY - 8} M${ex2 + 10} ${eyeY - 14} L${ex2 - 8} ${eyeY - 8}`} />}
      {mood === "happy" && null}</>;
    if (mood === "happy") eyes = <>{arc(ex1, true)}{arc(ex2, true)}</>;
    if (mood === "sleep") eyes = <>{arc(ex1, false)}{arc(ex2, false)}</>;
  } else if (mood === "happy") eyes = <>{arc(ex1, true)}{arc(ex2, true)}</>;
  else if (mood === "sleep") eyes = <>{arc(ex1, false)}{arc(ex2, false)}</>;
  else {
    const look = mood === "think" ? [2.4 * s, -2 * s] : [0, 0];
    eyes = <>
      <circle cx={ex1 + look[0]} cy={eyeY + look[1]} r={r} className="s" /><circle cx={ex2 + look[0]} cy={eyeY + look[1]} r={r} className="s" />
      {mood === "angry" && <path d={`M${f(ex1 - 5 * s)} ${f(eyeY - 7 * s)} L${f(ex1 + 4 * s)} ${f(eyeY - 4 * s)} M${f(ex2 + 5 * s)} ${f(eyeY - 7 * s)} L${f(ex2 - 4 * s)} ${f(eyeY - 4 * s)}`} />}
      {mood === "sad" && <><path d={`M${f(ex1 - 5 * s)} ${f(eyeY - 5 * s)} L${f(ex1 + 4 * s)} ${f(eyeY - 8 * s)} M${f(ex2 + 5 * s)} ${f(eyeY - 5 * s)} L${f(ex2 - 4 * s)} ${f(eyeY - 8 * s)}`} />
        <path d={`M${f(ex2 + 1)} ${f(eyeY + 6 * s)} q-3 5 0 6.5 q3 -1.5 0 -6.5 Z`} className="p" /></>}
    </>;
  }
  const my = fy + 8 * s;
  let mouth: React.ReactNode;
  if (mood === "talk") mouth = <path d={`M${f(fx - 4.5 * s)} ${f(my + 2 * s)} Q${fx} ${f(my + 12 * s)} ${f(fx + 4.5 * s)} ${f(my + 2 * s)} Z`} className="p" />;
  else if (mood === "happy") mouth = <><path d={`M${f(fx - 6.5 * s)} ${f(my + 1.5 * s)} Q${fx} ${f(my + 15 * s)} ${f(fx + 6.5 * s)} ${f(my + 1.5 * s)} Z`} className="p" /><path d={`M${f(fx - 3 * s)} ${f(my + 8.5 * s)} Q${fx} ${f(my + 6 * s)} ${f(fx + 3 * s)} ${f(my + 8.5 * s)}`} /></>;
  else if (mood === "sad") mouth = <path d={`M${f(fx - 4.5 * s)} ${f(my + 5 * s)} Q${fx} ${f(my)} ${f(fx + 4.5 * s)} ${f(my + 5 * s)}`} />;
  else if (mood === "angry") mouth = <path d={`M${f(fx - 4 * s)} ${f(my + 4 * s)} H${f(fx + 4 * s)}`} />;
  else mouth = <path d={`M${f(fx - 5 * s)} ${f(my)} Q${f(fx - 2.5 * s)} ${f(my + 5 * s)} ${fx} ${f(my)} Q${f(fx + 2.5 * s)} ${f(my + 5 * s)} ${f(fx + 5 * s)} ${f(my)}`} />;
  const wx = dx + 6 * s;
  const whisk = [[0, -5], [5, 3], [10, 11]].map(([a, b], i) => <g key={i}>
    <path d={`M${f(fx - wx)} ${f(fy + (a + 1) * s)} L${f(fx - wx - 17 * s)} ${f(fy + (b + 1) * s)}`} />
    <path d={`M${f(fx + wx)} ${f(fy + (a + 1) * s)} L${f(fx + wx + 17 * s)} ${f(fy + (b + 1) * s)}`} /></g>);
  return <g>{eyes}<ellipse cx={fx} cy={f(fy + 4.5 * s)} rx={f(1.9 * s)} ry={f(1.4 * s)} className="s" />{mouth}{whisk}</g>;
}

function Pattern({ g, pattern, clipId }: { g: Geo; pattern: Pattern; clipId: string }) {
  if (pattern === "none") return null;
  const { fx, top, hw, fy } = g;
  let inner: React.ReactNode = null;
  if (pattern === "spots")
    inner = <>{[[42, 88, 6], [80, 82, 5], [64, 102, 6.5], [36, 104, 4], [88, 100, 4.5], [fx + 20, top + 11, 4.4]].map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r} className="s" />)}</>;
  if (pattern === "stripes") {
    const ys = [g.stripesFrom + 8, g.stripesFrom + 20, g.stripesFrom + 32];
    inner = <>
      {[-9, 0, 9].map((o) => <path key={o} d={`M${fx + o} ${top + 1} L${fx + o * 0.8} ${top + 11}`} strokeWidth="3.4" />)}
      {ys.map((y, i) => <path key={i} d={`M0 ${y} Q16 ${y - 5} ${40 - i * 2} ${y - 1} M120 ${y} Q104 ${y - 5} ${80 + i * 2} ${y - 1}`} strokeWidth="4.2" />)}
    </>;
  }
  if (pattern === "patch") inner = <><ellipse cx={fx + hw * 0.55} cy={top + 6} rx={hw * 0.55} ry="15" className="s" /><ellipse cx={fx - hw * 0.5} cy={g.neck + 28} rx="13" ry="10" className="s" /></>;
  return <g clipPath={`url(#${clipId})`}>{inner}</g>;
}

function AccessoryDraw({ g, accessory }: { g: Geo; accessory: Accessory }) {
  const { fx, fy, dx, s, top, hw, neck } = g;
  switch (accessory) {
    case "glasses": return <g><circle cx={fx - dx} cy={fy} r={f(8.5 * s)} className="p" fillOpacity=".25" /><circle cx={fx + dx} cy={fy} r={f(8.5 * s)} className="p" fillOpacity=".25" />
      <path d={`M${f(fx - dx + 8.5 * s)} ${fy} Q${fx} ${f(fy - 3)} ${f(fx + dx - 8.5 * s)} ${fy}`} /></g>;
    case "headphones": return <g><path d={`M${fx - hw - 1} ${top + 24} C${fx - hw - 1} ${top - 16} ${fx + hw + 1} ${top - 16} ${fx + hw + 1} ${top + 24}`} strokeWidth="3.4" />
      <rect x={fx - hw - 7} y={top + 18} width="9" height="17" rx="4" className="s" /><rect x={fx + hw - 2} y={top + 18} width="9" height="17" rx="4" className="s" /></g>;
    case "magnifier": return <g><circle cx="92" cy="90" r="13" className="p" fillOpacity=".3" /><path d="M85 86 q2 -5 7 -6" /><path d="M101.5 99.5 L112 110" strokeWidth="5" /></g>;
    case "monocle": return <g><circle cx={fx + dx} cy={fy} r={f(9.5 * s)} className="p" fillOpacity=".25" /><path d={`M${f(fx + dx + 7 * s)} ${f(fy + 7 * s)} Q${fx + dx + 18} ${fy + 30} ${fx + dx + 8} ${fy + 44}`} strokeWidth="1.4" /></g>;
    case "hat": return <g><path d={`M${fx - 14} ${top + 2} L${fx} ${top - 24} L${fx + 14} ${top + 2} Z`} className="p" /><circle cx={fx} cy={top - 26} r="3.2" className="s" />
      <path d={`M${fx - 8} ${top - 8} L${fx + 8} ${top - 8}`} /><circle cx={fx - 2} cy={top - 1} r="1.4" className="s" /></g>;
    case "bow": return <g><path d={`M${fx} ${neck} L${fx - 13} ${neck - 7} L${fx - 13} ${neck + 7} Z M${fx} ${neck} L${fx + 13} ${neck - 7} L${fx + 13} ${neck + 7} Z`} className="s" /><circle cx={fx} cy={neck} r="3.4" className="p" /></g>;
    case "scarf": return <g><path d={`M${fx - 24} ${neck - 4} Q${fx} ${neck + 10} ${fx + 24} ${neck - 4} L${fx + 23} ${neck + 6} Q${fx} ${neck + 20} ${fx - 23} ${neck + 6} Z`} className="p" />
      <path d={`M${fx + 8} ${neck + 14} L${fx + 12} ${neck + 32} L${fx + 2} ${neck + 31} L${fx} ${neck + 16}`} className="p" /><path d={`M${fx - 12} ${neck + 2} l1 8 M${fx} ${neck + 6} l0 9 M${fx + 12} ${neck + 2} l-1 8`} strokeWidth="1.4" /></g>;
    case "bell": return <g><path d={`M${fx - 22} ${neck - 3} Q${fx} ${neck + 9} ${fx + 22} ${neck - 3}`} strokeWidth="3.2" /><circle cx={fx} cy={neck + 8} r="5" className="p" /><path d={`M${fx - 2.5} ${neck + 9} H${fx + 2.5}`} strokeWidth="1.4" /></g>;
    case "star": return <path d={`M${fx} ${top + 6} l2.6 5.8 6.4 .6 -4.8 4.3 1.4 6.3 -5.6 -3.3 -5.6 3.3 1.4 -6.3 -4.8 -4.3 6.4 -.6 Z`} className="s" />;
    default: return null;
  }
}

type Props = { shape?: Shape; pattern?: Pattern; accessory?: Accessory; mood?: Mood; size?: number; label?: string; className?: string };

export function Cat({ shape = "sitting", pattern = "none", accessory = "none", mood = "idle", size = 100, label, className = "" }: Props) {
  const id = "c" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const g = GEO[shape] ?? GEO.sitting;
  const sw = Math.min(4, Math.max(2.1, 240 / size));
  return (
    <svg className={`cat ${className}`} viewBox="0 0 120 124" width={size} height={Math.round((size * 124) / 120)} role="img" aria-label={label ?? "gatinho"}>
      <defs><clipPath id={id}><path d={g.clip} /></clipPath></defs>
      <g filter="url(#pencil)" strokeWidth={sw} transform={`translate(0 ${g.dy})`}>
        {g.behind.map((d, i) => <path key={i} d={d} className="p" />)}
        <path d={g.body} className="p" />
        <Pattern g={g} pattern={pattern} clipId={id} />
        {g.front.map((d, i) => <path key={i} d={d} />)}
        {mood === "sleep" && <path d={`M${g.fx + 34} ${g.top - 12} h9 l-9 10 h9 M${g.fx + 48} ${g.top - 24} h6 l-6 7 h6`} strokeWidth={sw * 0.8} />}
        <Face g={g} mood={mood} />
        <AccessoryDraw g={g} accessory={accessory} />
      </g>
    </svg>
  );
}

/** Tigela de ração em linha: `remaining` de 0 a 1 é quanto sobra do budget do dia. */
export function Bowl({ remaining, size = 76 }: { remaining: number; size?: number }) {
  const r = Math.max(0, Math.min(1, remaining));
  const kibbles = Array.from({ length: Math.round(2 + 9 * r) }, (_, i) => ({ x: 20 + ((i * 13) % 42), y: 33 - ((i * 7) % Math.max(3, Math.round(16 * r))) }));
  return (
    <svg className="bowl" viewBox="0 0 80 60" width={size} height={Math.round(size * 0.75)} role="img" aria-label={`ração restante ${Math.round(r * 100)}%`}>
      <g filter="url(#pencil)" strokeWidth="2.4">
        {r > 0.03 && kibbles.map((k, i) => <circle key={i} cx={k.x} cy={k.y} r="3.4" className="p" />)}
        <path d="M8 34 H72 Q70 56 40 56 Q10 56 8 34 Z" className="p" />
        <path d="M18 42 Q20 48 28 50" strokeWidth="1.6" />
      </g>
    </svg>
  );
}
