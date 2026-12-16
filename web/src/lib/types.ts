import type { Accessory, CatSpec, Pattern, Shape } from "@/components/Cat";

export type Agent = {
  name: string; model: string; max_tokens: number; temperature: number; budget_usd: number; daily_budget_usd: number;
  role: string; grants: Grant[]; cat: CatSpec; system: string; profile: Profile;
};
export type Status = "queued" | "running" | "awaiting_gate" | "awaiting_approval" | "failed" | "rejected" | "pr_open" | "delivered";
export type Gate = "plan" | "sandbox" | "deliver";
export type Job = {
  id: number; source: string; ref: string | null; task: string; workdir: string; flow: string; status: Status;
  run_id: string | null; branch: string | null; cost_usd: number; pr_url: string | null; error: string | null;
  created_at: string; updated_at: string; project: string | null; gate: Gate | null; sandbox_url: string; plan: string; suggestions: { message: string; options: string[] } | null; progress: string; dod: { id: string; label: string; ok: boolean; detail: string }[] | null; files: string[]; agents: string[]; tests_ok: boolean | null; review_ok: boolean | null;
};
export type ChatMsg = { step: number; agent: string; text: string; cost_usd: number; tokens_in: number; tokens_out: number };
export type CostRow = { name: string; usd: number; calls: number };
export type Budget = { agent: string; spend: number; max: number | null };
export type Cost = {
  total: number; calls: number; by_agent: CostRow[]; by_model: CostRow[]; by_provider: CostRow[]; by_day: CostRow[]; by_run: CostRow[]; budgets: Budget[];
};
export type FlowInfo = { name: string; steps: number; ok: boolean; erro?: string };
export type Step = {
  type: "plan" | "code" | "tests" | "review" | "agent" | "harness" | "sandbox" | "manager" | "guardian"; harness?: string; agent?: string; next?: string; on_pass?: string; on_fail?: string;
  on_approve?: string; on_reject?: string; verdict?: boolean; include?: string[]; output?: string; instruction?: string;
  team?: string[]; max_rounds?: number; max_tasks?: number;
};
export type FlowYaml = { name?: string; start: string; limits?: { max_iterations?: number; max_cost_usd?: number; max_steps?: number }; steps: Record<string, Step> };
export type FlowDoc = { name: string; raw: string; steps: FlowYaml };
export type Meta = { shapes: Shape[]; patterns: Pattern[]; accessories: Accessory[]; tools: string[] };

export type Requirement = { id?: string; text: string; accept: string };
export type Project = {
  name: string; description: string; path: string; port: number; level: number; overrides: Partial<Record<Gate, boolean>>; flow: string;
  remote: string | null; requirements: Requirement[]; gates: Record<Gate, boolean>; level_label: string;
  app: { running: boolean; url: string | null; docker: boolean }; jobs: number[]; manager: string; team: TeamMember[];
};
export type Motor = "openhands" | "nativo";
export type TeamMember = { papel: string; agente: string; area: string[]; motor: Motor };
export type ProjectsMeta = { levels: Record<string, { label: string; gates: Record<Gate, boolean> }>; gate_labels: Record<Gate, string>; motors: Record<Motor, string> };

export type Policy = "deny" | "ask" | "allow";
export type Grant = { tool: string; policy: Policy; connection?: string | null; scope?: { repos?: string[]; domains?: string[] }; limit_per_job?: number | null };
export type ToolInfo = {
  name: string; label: string; description: string; risk: "read" | "write" | "external"; risk_label: string; kind: string;
  connection: string | null; scope: "repos" | "domains" | null; default_policy: Policy; params: Record<string, string>;
};
export type Connection = { name: string; type: string; hint: string; note: string; created: string };
export type Approval = { id: number; ts: string; run_id: string; agent: string; tool: string; label: string; risk: string; args: Record<string, unknown>; connection: string | null; job: number | null; project: string | null };
export type AuditRow = { id: number; ts: string; run_id: string; agent: string; tool: string; args: string; decision: string; status: string; summary: string; ms: number };

export type Profile = { template?: string; objective?: string; tone?: string; format?: string; rules?: string[]; extra?: string; manual?: boolean };
export type BoardTask = { num: number; title: string; description: string; assignee: string; status: "todo" | "doing" | "review" | "done" | "blocked";
  depends_on: number[]; result: string; feedback: string; attempts: number };

/* ---------- Escritório ---------- */
export type CatCard = {
  name: string; nick: string; role: string; cat: CatSpec; system: boolean; personality: string; memory: string[]; model: string; computer: string;
  busy?: boolean; history?: { id: number; title: string; project: string; status: string }[];
};
export type Tone = "wait" | "live" | "ask" | "ready" | "done" | "stop";
export type RoomCard = { id: number; title: string; project: string; status: Status; status_label: string; tone: Tone; people: string[]; speaking: string | null; progress: number; cost: number };
export type Office = { rooms: RoomCard[]; team: CatCard[]; spend_today: number; projects: string[] };
export type MsgKind = "say" | "action" | "block" | "ok" | "owner" | "start";
export type Msg = { who: string; kind: MsgKind; text: string; full: string; cost: number; step: number };
export type CheckState = "wait" | "ok" | "fixed" | "stop";
export type RoomCheck = { key: string; label: string; state: CheckState; note?: string; detail?: { label: string; ok: boolean }[] };
export type Question = { kind: string; text: string; detail: string; options: { label: string; action: "approve" | "reply" | "retry" | "reject" }[] };
export type Delivery = {
  sandbox_url: string; files: string[]; cost: number; minutes: number; tests_ok: boolean | null; reviewer_approved: boolean | null;
  by: { who: string; text: string }[]; pr_url: string; delivered: boolean;
};
export type Room = {
  id: number; title: string; task: string; project: string; status: Status; status_label: string; tone: Tone; minutes: number; cost: number;
  people: CatCard[]; speaking: string | null; messages: Msg[]; board: BoardTask[]; computers: { who: string; since: string; on: boolean }[];
  checks: RoomCheck[]; question: Question | null; delivery: Delivery | null; progress: number;
};
