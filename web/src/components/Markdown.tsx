"use client";
/** Markdown simples das skills (títulos, listas aninhadas, código, negrito). O texto é escapado antes de virar HTML. */

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const inline = (s: string) => esc(s)
  .replace(/`([^`]+)`/g, "<code>$1</code>")
  .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

export function toHtml(md: string): string {
  const out: string[] = [];
  const stack: { kind: "ul" | "ol"; indent: number }[] = [];   // listas abertas, da mais externa para a mais interna
  let code: string[] | null = null, para: string[] = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${inline(para.join(" "))}</p>`); para = []; } };
  const closeTo = (indent: number) => {
    while (stack.length && stack[stack.length - 1].indent > indent) out.push(`</li></${stack.pop()!.kind}>`);
  };
  const closeAll = () => closeTo(-1);
  for (const raw of (md || "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (code) {
      if (line.trim().startsWith("```")) { out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`); code = null; } else code.push(raw);
      continue;
    }
    if (line.trim().startsWith("```")) { flushPara(); closeAll(); code = []; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    const item = line.match(/^(\s*)([-*]|\d+[.)])\s+(.*)$/);
    if (h) { flushPara(); closeAll(); out.push(`<h${h[1].length + 2}>${inline(h[2])}</h${h[1].length + 2}>`); continue; }
    if (item) {
      flushPara();
      const indent = item[1].length, kind = /\d/.test(item[2]) ? "ol" : "ul";
      closeTo(indent);
      const top = stack[stack.length - 1];
      if (top && top.indent === indent && top.kind === kind) out.push("</li><li>");
      else {
        if (top && top.indent === indent) out.push(`</li></${stack.pop()!.kind}>`);   // mesmo nível, tipo diferente
        out.push(`<${kind}><li>`);
        stack.push({ kind, indent });
      }
      out.push(inline(item[3]));
      continue;
    }
    if (/^\s{2,}\S/.test(line) && stack.length) { out.push(" " + inline(line.trim())); continue; }   // continuação do item
    if (!line.trim()) { flushPara(); continue; }
    closeAll(); para.push(line.trim());
  }
  if (code) out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
  flushPara(); closeAll();
  return out.join("");
}

export default function Markdown({ text, className = "" }: { text: string; className?: string }) {
  return <div className={`md ${className}`} dangerouslySetInnerHTML={{ __html: toHtml(text) }} />;
}
