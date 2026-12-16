/* Gatinhos desenhados à mão (SVG). Cada agente tem cor + acessório + listras opcionais.
   O traço "tremido" vem do filtro #wobble (feTurbulence + feDisplacementMap) definido no index.html. */
const INK = "#2b2b33";
const COLORS = {
  peach:  { f: "#f7cfa8", d: "#e0a979" }, ginger: { f: "#f4a860", d: "#d9822f" }, grey: { f: "#cfd4db", d: "#9ea6b2" },
  white:  { f: "#fffdf8", d: "#d9d3c4" }, black:  { f: "#5a5968", d: "#3a3946" }, cream: { f: "#f3e4c2", d: "#d6c291" },
  lilac:  { f: "#d9c9f2", d: "#b49fdc" }, mint:   { f: "#c8ebdc", d: "#8fcfb4" }, sky:   { f: "#c5e0f5", d: "#8dbfe6" },
};
const ACCESSORIES = {
  none: "nenhum", glasses: "óculos", headphones: "fones", magnifier: "lupa", monocle: "monóculo",
  hat: "chapéu", bow: "laço", scarf: "cachecol", bell: "guizo", star: "estrela",
};
const TESTER_CAT = { color: "mint", accessory: "magnifier", stripes: false };

function starPoints(cx, cy, r) {
  let p = [];
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / 5, rr = i % 2 ? r * 0.45 : r;
    p.push((cx + rr * Math.cos(a)).toFixed(1) + "," + (cy + rr * Math.sin(a)).toFixed(1));
  }
  return p.join(" ");
}

function accessorySVG(acc) {
  const s = `stroke="${INK}" stroke-linecap="round" stroke-linejoin="round"`;
  switch (acc) {
    case "glasses":
      return `<g ${s} stroke-width="2.6" fill="rgba(255,255,255,.35)"><circle cx="47" cy="56" r="11"/><circle cx="73" cy="56" r="11"/>
        <path d="M58 55 Q60 52 62 55" fill="none"/><path d="M36 55 L29 52 M84 55 L91 52" fill="none"/></g>`;
    case "headphones":
      return `<g ${s}><path d="M27 54 Q24 14 60 14 Q96 14 93 54" fill="none" stroke-width="5"/>
        <rect x="19" y="46" width="14" height="24" rx="6" fill="#ff7a6b" stroke-width="2.6"/>
        <rect x="87" y="46" width="14" height="24" rx="6" fill="#ff7a6b" stroke-width="2.6"/></g>`;
    case "magnifier":
      return `<g ${s}><path d="M92 124 L80 102" stroke-width="7"/><path d="M92 124 L80 102" stroke="#c98d4a" stroke-width="3.5"/>
        <circle cx="74" cy="92" r="15" fill="rgba(190,230,255,.55)" stroke-width="3"/><path d="M66 88 Q69 82 75 82" fill="none" stroke="#fff" stroke-width="2"/></g>`;
    case "monocle":
      return `<g stroke-linecap="round"><circle cx="73" cy="56" r="12" fill="rgba(255,255,255,.3)" stroke="#d1a02f" stroke-width="3"/>
        <path d="M82 64 Q94 84 86 104" fill="none" stroke="#d1a02f" stroke-width="1.8"/></g>
        <g ${s} stroke-width="2.4"><path d="M60 90 L44 82 L44 98 Z M60 90 L76 82 L76 98 Z" fill="#ff6f91"/><circle cx="60" cy="90" r="4.5" fill="#ff6f91"/></g>`;
    case "hat":
      return `<g ${s} stroke-width="3"><path d="M38 31 L60 -8 L82 31 Z" fill="#7c5cd6"/><ellipse cx="60" cy="31" rx="27" ry="6" fill="#6a49c4"/>
        <polygon points="${starPoints(58, 14, 6)}" fill="#ffd84d" stroke-width="1.8"/></g>`;
    case "bow":
      return `<g ${s} stroke-width="2.6" fill="#ff8fb1"><path d="M36 24 L20 14 L20 34 Z M36 24 L52 14 L52 34 Z"/><circle cx="36" cy="24" r="5"/></g>`;
    case "scarf":
      return `<g ${s} stroke-width="2.6"><path d="M34 86 Q60 102 86 86 L84 98 Q60 114 36 98 Z" fill="#ff7a6b"/>
        <path d="M70 102 L76 126 L64 124 L62 106 Z" fill="#ff7a6b"/><path d="M42 94 L44 104 M54 99 L55 109 M66 99 L66 108" stroke-width="2" fill="none"/></g>`;
    case "bell":
      return `<g ${s}><path d="M38 88 Q60 102 82 88" fill="none" stroke="#ff7a6b" stroke-width="6"/>
        <circle cx="60" cy="100" r="6" fill="#ffd84d" stroke-width="2.4"/><path d="M57 101 L63 101" stroke-width="1.6"/></g>`;
    case "star":
      return `<polygon points="${starPoints(60, 38, 9)}" fill="#ffd84d" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round"/>`;
    default:
      return "";
  }
}

function eyesSVG(mood, dark, line) {
  const eye = (x, dx = 0, dy = 0) => dark
    ? `<ellipse cx="${x}" cy="56" rx="5.8" ry="6.6" fill="#ffe27a" stroke="${INK}" stroke-width="2"/><ellipse cx="${x + dx}" cy="${56 + dy}" rx="2.2" ry="4.6" fill="${INK}"/>`
    : `<ellipse cx="${x + dx}" cy="${56 + dy}" rx="4.6" ry="6.2" fill="${INK}"/><circle cx="${x + dx + 1.6}" cy="${53.5 + dy}" r="1.7" fill="#fff"/>`;
  const arc = (x, up) => `<path d="M${x - 5} ${up ? 58 : 55} Q${x} ${up ? 49 : 62} ${x + 5} ${up ? 58 : 55}" fill="none" stroke="${line}" stroke-width="3" stroke-linecap="round"/>`;
  switch (mood) {
    case "happy": return arc(47, true) + arc(73, true);
    case "sleep": return arc(47, false) + arc(73, false) + `<text x="92" y="26" font-size="15" fill="${INK}" font-family="Caveat,cursive" font-weight="700">z</text><text x="100" y="14" font-size="11" fill="${INK}" font-family="Caveat,cursive" font-weight="700">z</text>`;
    case "sad": return eye(47) + eye(73) + `<path d="M41 47 L52 43 M68 43 L79 47" stroke="${line}" stroke-width="2.6" stroke-linecap="round" fill="none"/><path d="M53 66 Q51 72 53 74 Q56 72 53 66Z" fill="#8ec9f0" stroke="${INK}" stroke-width="1.4"/>`;
    case "angry": return eye(47, 0, 1) + eye(73, 0, 1) + `<path d="M40 44 L54 50 M66 50 L80 44" stroke="${line}" stroke-width="3.2" stroke-linecap="round" fill="none"/>`;
    case "think": return eye(47, 3, -2) + eye(73, 3, -2);
    default: return eye(47) + eye(73);
  }
}

function mouthSVG(mood, line) {
  const open = (w = 8, h = 11) => `<path d="M${60 - w} 72 Q60 ${72 + h} ${60 + w} 72 Q60 70 ${60 - w} 72Z" fill="#8a3345" stroke="${INK}" stroke-width="2.4" stroke-linejoin="round"/><ellipse cx="60" cy="${72 + h * 0.62}" rx="3.6" ry="2.4" fill="#ff8fa3"/>`;
  switch (mood) {
    case "talk": return open(7, 9);
    case "happy": return open(9, 12);
    case "sad": return `<path d="M52 76 Q60 69 68 76" fill="none" stroke="${line}" stroke-width="2.6" stroke-linecap="round"/>`;
    case "angry": return `<path d="M53 75 L67 75" stroke="${line}" stroke-width="2.8" stroke-linecap="round"/>`;
    default: return `<path d="M60 69 Q56 76 50 73 M60 69 Q64 76 70 73" fill="none" stroke="${line}" stroke-width="2.6" stroke-linecap="round"/>`;
  }
}

/* opts: {color, accessory, stripes, mood: idle|talk|happy|sad|angry|think|sleep, size, label} */
function catSVG(o = {}) {
  const c = COLORS[o.color] || COLORS.peach, dark = o.color === "black", line = dark ? "#f3efe6" : INK;
  const mood = o.mood || "idle", size = o.size || 96;
  const stripes = o.stripes ? `<path d="M60 30 L60 39 M51 32 L53 40 M69 32 L67 40" stroke="${c.d}" stroke-width="3.2" stroke-linecap="round" fill="none"/>` : "";
  const whisk = [[30, 62, 10, 58], [30, 67, 8, 68], [31, 72, 12, 79], [90, 62, 110, 58], [90, 67, 112, 68], [89, 72, 108, 79]]
    .map(([a, b, x, y]) => `<path d="M${a} ${b} L${x} ${y}" stroke="${line}" stroke-width="1.9" stroke-linecap="round"/>`).join("");
  const body = `<g filter="url(#wobble)" stroke-linejoin="round" stroke-linecap="round">
    <path d="M84 118 C114 122 120 90 104 78" fill="none" stroke="${INK}" stroke-width="14"/><path d="M84 118 C114 122 120 90 104 78" fill="none" stroke="${c.f}" stroke-width="8"/>
    <path d="M32 131 C28 100 38 86 60 86 C82 86 92 100 88 131 Z" fill="${c.f}" stroke="${INK}" stroke-width="3"/>
    <ellipse cx="60" cy="113" rx="14" ry="16" fill="#fffaf0" opacity=".55"/>
    <ellipse cx="45" cy="127" rx="11" ry="6" fill="${c.f}" stroke="${INK}" stroke-width="2.6"/><ellipse cx="75" cy="127" rx="11" ry="6" fill="${c.f}" stroke="${INK}" stroke-width="2.6"/>
    <path d="M27 48 L24 14 L54 31 Z" fill="${c.f}" stroke="${INK}" stroke-width="3"/><path d="M93 48 L96 14 L66 31 Z" fill="${c.f}" stroke="${INK}" stroke-width="3"/>
    <path d="M31 40 L30 22 L46 31 Z" fill="#ff9db4"/><path d="M89 40 L90 22 L74 31 Z" fill="#ff9db4"/>
    <ellipse cx="60" cy="58" rx="37" ry="30" fill="${c.f}" stroke="${INK}" stroke-width="3"/>
    ${stripes}
    <ellipse cx="38" cy="68" rx="6.5" ry="4.2" fill="#ff8fa3" opacity=".5"/><ellipse cx="82" cy="68" rx="6.5" ry="4.2" fill="#ff8fa3" opacity=".5"/>
    ${eyesSVG(mood, dark, line)}
    <path d="M56 63 Q60 61 64 63 Q62 68.5 60 68.5 Q58 68.5 56 63Z" fill="#ff7a96" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>
    ${mouthSVG(mood, line)}${whisk}
    ${accessorySVG(o.accessory)}
  </g>`;
  return `<svg class="cat mood-${mood}" viewBox="0 -12 120 146" width="${size}" height="${Math.round(size * 1.217)}" role="img" aria-label="${(o.label || "gatinho").replace(/"/g, "")}">${body}</svg>`;
}

/* Tigela de ração: quanto sobra do budget do dia (remaining 0..1). */
function bowlSVG(remaining, size = 84) {
  const r = Math.max(0, Math.min(1, remaining)), top = 30 - 24 * r;
  const kib = Array.from({ length: Math.round(4 + 10 * r) }, (_, i) =>
    `<circle cx="${16 + ((i * 17) % 48)}" cy="${28 - ((i * 7) % Math.max(4, 22 * r))}" r="3.2" fill="#b9824a" stroke="${INK}" stroke-width="1.2"/>`).join("");
  return `<svg class="bowl" viewBox="0 0 80 62" width="${size}" height="${Math.round(size * 0.78)}" role="img" aria-label="ração restante ${Math.round(r * 100)}%">
    <g filter="url(#wobble)" stroke-linejoin="round" stroke-linecap="round">
      ${r > 0.02 ? `<path d="M10 30 Q40 ${top} 70 30 Z" fill="#d4a068" stroke="${INK}" stroke-width="2.4"/>${kib}` : ""}
      <path d="M6 30 L74 30 Q72 56 40 56 Q8 56 6 30 Z" fill="#ff8fa3" stroke="${INK}" stroke-width="3"/>
      <path d="M16 38 Q18 46 28 49" fill="none" stroke="#fff" stroke-width="2.4" opacity=".7"/>
      <ellipse cx="40" cy="58" rx="22" ry="2.6" fill="${INK}" opacity=".18" stroke="none"/>
    </g></svg>`;
}
