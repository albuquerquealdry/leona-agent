import type { CatSpec } from "@/components/Cat";

export type Papel = "lider" | "time";
export type Agente = {
  name: string; nick: string; model: string; papel: Papel; especialidade: string; role: string; personality: string;
  system: string; memory: string[]; temperature: number; max_tokens: number; budget_usd: number; daily_budget_usd: number; cat: CatSpec; skills: string[]; capacidades?: string[]; capacidades_efetivas?: string[];
};
export type Capacidade = { id: string; label: string; resumo: string; perigosa: boolean };
export type Meta = { papeis: Papel[]; especialidades: string[]; etapas: Etapa[]; capacidades?: Capacidade[]; cat: { shapes: string[]; patterns: string[]; accessories: string[] } };
export type Etapa = "ideia" | "escopo" | "time" | "cards" | "pronto";
export type Segmento = { id: string; nome: string; objetivo: string; time: string[] };
export type Card = { id: string; segmento: string; titulo: string; descricao: string; criterios: string[]; responsavel: string; depende_de: string[]; tamanho: "P" | "M" | "G"; status: "rascunho" | "pronto" };
export type Acao = { ferramenta: string; resultado: string };
export type Fala = { quem: string; texto: string; em: string; acoes?: Acao[]; custo?: number; card?: string; url?: string; pergunta?: string; para?: string };
export type Projeto = {
  slug: string; nome: string; lider: string; etapa: Etapa; criado: string; atualizado: string; custo: number;
  resumo: { problema: string; objetivo: string; publico: string; stack: string; fora_do_escopo: string; notas: string };
  segmentos: Segmento[]; lacunas: { especialidade: string; motivo: string }[]; cards: Card[]; conversa: Fala[];
  problemas: string[]; ordem: string[]; execucao: Execucao; chat: Fala[]; app: { card: string; url: string | null; subindo?: boolean } | null; pensando?: string | null; ambiente?: { hosts: Host[] }; alvos?: Alvo[]; aprovacoes?: Aprovacao[];
};
export type ProjetoItem = { slug: string; nome: string; lider: string; etapa: Etapa; atualizado: string; custo: number; segmentos: number; cards: number; objetivo: string };

export type ExecStatus = "rascunho" | "pronto" | "fazendo" | "revisar" | "feito" | "falhou";
export type Tentativa = { tentativa: number; status: ExecStatus; resultado: string; feedback: string; custo: number; fim: string };
export type ExecCard = {
  status: ExecStatus; tentativa?: number; inicio?: string; fim?: string | null; resultado?: string; feedback?: string;
  arquivos?: { status: string; arquivo: string }[]; custo?: number; ao_vivo?: string[]; historico?: Tentativa[]; iac?: Plano | null;
};
export type Execucao = { repo: string; cards: Record<string, ExecCard>; proximo: string | null; rodando: string | null; passo?: string | null; feitos: number; total: number; custo: number };
export type Provider = { id: string; nome: string; chave: string; chave_ok: boolean; ajuda: string; onde: string; tem_catalogo: boolean };
export type Modelo = { nome: string; provider: string; id: string; gratis: boolean; em_uso: string[]; no_ar: boolean; reserva: string | null };
export type Provedores = { providers: Provider[]; modelos: Modelo[]; gateway_ok: boolean; pendente: boolean };
export type CatalogoItem = { id: string; nome: string; contexto: number | null; ferramentas: boolean; gratis: boolean; sugestao: string };
export type Host = { nome: string; endereco: string; porta: number; usuario: string; papel: string; notas: string; origem?: string };
export type OpsEntry = { em: string; quem: string; host: string; comando: string; classe: string; codigo?: number; recusado?: string; pendente?: string };
export type Skill = { id: string; titulo: string; descricao: string; corpo: string; gatos?: string[] };
export type Plano = { ok: boolean; texto: string; mudancas: Record<string, string[]>; destroi: boolean; sem_mudanca?: boolean; aplicado?: boolean; saida_apply?: string };
export type CampoAlvo = { id: string; label: string; tipo: "texto" | "segredo" | "sim_nao"; obrigatorio: boolean; exemplo: string; ajuda: string; padrao: string };
export type TipoAlvo = { id: string; nome: string; provider: string; como_preparar: string; campos: CampoAlvo[] };
export type Alvo = { nome: string; tipo: string; segredos_ok: Record<string, boolean>; origem?: string; [campo: string]: unknown };
export type Jeito = { id: string; label: string; resumo: string; texto: string };
export type Regra = { id: string; grupo: string; label: string; texto: string };
export type ModeloGato = { id: string; titulo: string; resumo: string; papel: Papel; especialidade: string; role: string; jeito: string; regras: string[]; temperature?: number; cat: CatSpec };
export type Catalogo = { nomes: string[]; jeitos: Jeito[]; regras: Regra[]; modelos: ModeloGato[] };
export type Aprovacao = { id: number; tipo: "card" | "apply" | "comando" | "deploy"; chave: string; pedido: Record<string, unknown>; quem_pediu: string; status: string; decidido_por: string; motivo: string; criado: string; decidido: string | null };
