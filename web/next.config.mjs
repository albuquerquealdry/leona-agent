import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

/** Em produção vira arquivos estáticos (web/out) servidos pelo `leona panel`, sem Node rodando.
 *  Em desenvolvimento (`npm run dev`), /api/* é repassado ao painel Python na porta 8088. */
export default (phase) =>
  phase === PHASE_DEVELOPMENT_SERVER
    ? { async rewrites() { return [{ source: "/api/:path*", destination: "http://127.0.0.1:8088/api/:path*" }]; } }
    : { output: "export", trailingSlash: true, images: { unoptimized: true } };
