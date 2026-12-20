import type { Etapa } from "./types";

export const ETAPA: Record<Etapa, { label: string; hint: string }> = {
  ideia: { label: "Ideia", hint: "o que é, para quem, o que fica de fora" },
  escopo: { label: "Segmentos", hint: "partes entregáveis do projeto" },
  time: { label: "Time", hint: "quem cuida de cada parte" },
  cards: { label: "Cards", hint: "tarefas com responsável e critério de aceite" },
  pronto: { label: "Pronto", hint: "o time pode executar" },
};
export const ETAPAS: Etapa[] = ["ideia", "escopo", "time", "cards", "pronto"];

export const ESPECIALIDADE: Record<string, string> = {
  produto: "produto", front: "front-end", back: "back-end", fullstack: "full-stack", mobile: "mobile",
  dados: "dados", infra: "infra", qa: "testes", design: "design", docs: "documentação", sre: "SRE / operações", redes: "redes",
};
export const PAPEL = { lider: "Líder", time: "Time" } as const;

export const EXEC: Record<string, string> = {
  rascunho: "rascunho", pronto: "na fila", fazendo: "fazendo", revisar: "sua revisão", feito: "feito", falhou: "falhou",
};
