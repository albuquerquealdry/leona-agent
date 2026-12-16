import type { Accessory, CatSpec, Pattern, Shape } from "@/components/Cat";

export type Agent = {
  name: string; model: string; max_tokens: number; temperature: number; budget_usd: number; daily_budget_usd: number;
  role: string; tools: string[]; cat: CatSpec; system: string;
};
export type Status = "queued" | "running" | "awaiting_gate" | "awaiting_approval" | "failed" | "rejected" | "pr_open" | "delivered";
export type Gate = "plan" | "sandbox" | "deliver";
export type Job = {
  id: number; source: string; ref: string | null; task: string; workdir: string; flow: string; status: Status;
  run_id: string | null; branch: string | null; cost_usd: number; pr_url: string | null; error: string | null;
  created_at: string; updated_at: string; project: string | null; gate: Gate | null; sandbox_url: string; plan: string; suggestions: { message: string; options: string[] } | null; progress: string; files: string[]; agents: string[]; tests_ok: boolean | null; review_ok: boolean | null;
};
export type ChatMsg = { step: number; agent: string; text: string; cost_usd: number; tokens_in: number; tokens_out: number };
export type CostRow = { name: string; usd: number; calls: number };
export type Budget = { agent: string; spend: number; max: number | null };
export type Cost = {
  total: number; calls: number; by_agent: CostRow[]; by_model: CostRow[]; by_provider: CostRow[]; by_day: CostRow[]; by_run: CostRow[]; budgets: Budget[];
};
export type FlowInfo = { name: string; steps: number; ok: boolean; erro?: string };
export type Step = {
  type: "plan" | "code" | "tests" | "review" | "agent" | "harness" | "sandbox"; harness?: string; agent?: string; next?: string; on_pass?: string; on_fail?: string;
  on_approve?: string; on_reject?: string; verdict?: boolean; include?: string[]; output?: string; instruction?: string;
};
export type FlowYaml = { name?: string; start: string; limits?: { max_iterations?: number; max_cost_usd?: number; max_steps?: number }; steps: Record<string, Step> };
export type FlowDoc = { name: string; raw: string; steps: FlowYaml };
export type Meta = { shapes: Shape[]; patterns: Pattern[]; accessories: Accessory[]; tools: string[] };

export type Requirement = { id?: string; text: string; accept: string };
export type Project = {
  name: string; description: string; path: string; port: number; level: number; overrides: Partial<Record<Gate, boolean>>; flow: string;
  remote: string | null; requirements: Requirement[]; gates: Record<Gate, boolean>; level_label: string;
  app: { running: boolean; url: string | null; docker: boolean }; jobs: number[];
};
export type ProjectsMeta = { levels: Record<string, { label: string; gates: Record<Gate, boolean> }>; gate_labels: Record<Gate, string> };
