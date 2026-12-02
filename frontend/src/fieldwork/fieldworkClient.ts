import type { ReportLanguage } from "../apiClient";
import { parseResearchFindings, type ResearchFindingsResponse, type ResearchQuestion } from "../researchFindings";
import { parseRunProjection, parseRunResult, type RunProjection, type RunResultResponse } from "../runProjection";

export type Mode = "replay" | "mke-replay" | "live";
export type Area = "demo" | "live_access" | "interview";
export type ProposalStatus = "pending" | "accepted" | "returned" | "superseded";

export interface Material {
  id: string;
  title: string;
  sha256: string;
  source_id: string;
  publication_id: string;
  revision: number;
  material_version?: number;
  producer_run_id: string;
  active: boolean;
}

export interface Evidence {
  id: string;
  material_id: string;
  title: string;
  source_id: string;
  publication_id: string;
  revision: number;
  material_version?: number;
  producer_run_id: string;
  consumer_run_id: string;
  page_start: number;
  page_end: number;
  text: string;
  sha256: string;
  byte_start: number;
  byte_end: number;
}

export interface Item {
  area: Area;
  state: "proceed" | "waiting";
  priority: "high" | "normal";
  action: string;
  owner: string;
  reason: string;
  question: string;
  evidence_ids: string[];
}

export interface Decision {
  headline: string;
  summary: string;
  items: Item[];
  evidence: Evidence[];
  case_review?: CaseReview;
  work_order_id?: string;
}

export interface DemoAuthorization {
  findings: {
    kind: "signer" | "time" | "scope" | "samples" | "restrictions" | "live_access" | "review_owner";
    value: string;
    citations: { evidence_id: string; quote: string }[];
  }[];
  gaps: string[];
  owner: string;
}

export interface CaseReview {
  determination: "batch_only" | "closable" | "blocked" | "authority_unknown" | "closed" | "pending";
  reason: string;
  next_owner: string;
  next_check: string;
  evidence_ids: string[];
  demo_authorization?: DemoAuthorization;
  demo_use: "customer" | "internal" | "pending";
  demo_scope: string;
  demo_approved_at: string;
  demo_evidence_ids: string[];
  samples: Sample[];
  signoff: {
    kind: "none" | "batch" | "final" | "withdrawn";
    actor: string; role: string; at: string; scope: string; authority_basis: string;
  };
  work_order: {
    handling_state: "completed" | "pending" | "unknown";
    verification_state: "passed" | "pending" | "unknown";
    verification_scope: string;
    critical_open: "yes" | "no" | "unknown";
    critical_detail: string;
    closed_at: string;
    closed_actor: string;
    closed_event: string;
  };
}

export interface Sample {
  sample_id: string;
  evidence_code: string;
}

export interface Confirmed extends Decision {
  version: number;
  proposal_id: string | null;
  correspondence_id?: string;
}

export interface Proposal extends Decision {
  id: string;
  dra_run_id: string;
  basis_revision: number;
  material_id: string;
  status: ProposalStatus;
  mode: Mode;
  feedback: string;
}

export interface Intake {
  title: string;
  replace: string | null;
  sha256: string;
  state: "pending" | "failed";
  error_code: string | null;
}

export interface Project {
  id: string;
  title: string;
  stage: string;
  revision: number;
  sample_prepared: boolean;
  mode: Mode;
  confirmed: Confirmed;
  proposal: Proposal | null;
  materials: Material[];
  intake?: Intake | null;
  deliverables: { version: number; sha256: string }[];
}

export interface History {
  confirmed: Pick<Confirmed, "version" | "proposal_id" | "headline">[];
  proposals: Pick<Proposal, "id" | "status" | "headline" | "material_id" | "feedback">[];
}

export interface LiveEvidence {
  status: "available" | "unavailable";
  frozen: Evidence;
  current: Evidence | null;
  reason?: string;
}

export interface ProviderReceipt {
  problem?: string | null;
  request_id?: string;
  provider_code?: number | null;
}

export interface WalkthroughView {
  connection: "enabled" | "disabled";
  kind: "feishu" | "sandbox" | null;
  target_key: string | null;
  preflight: (ProviderReceipt & {ok: boolean}) | null;
  local_preview?: { version: number; scope: string; approved_at: string; samples: Sample[] } | null;
  preview: {
    preview_id: string; target_key: string; version: number; scope: string; approved_at: string; fields: Record<string, string>;
  } | null;
  action: {
    action_id: string; target_key: string; version: number; state: "unknown" | "acknowledged" | "matched" | "completed";
    record_id: string | null; fields: Record<string, string>; expected_samples: Sample[];
    create_receipt: ProviderReceipt; search_receipt: ProviderReceipt | null;
    readback: {"任务状态": string; record_id: string; samples?: Sample[]} | null;
    readback_digest: string | null; applicable: boolean; progress_confirmed: boolean;
  } | null;
}

export type SupplementalRequest = {
  query: string;
  profile_id: "generic-evidence-report";
  scope: { questions: readonly ResearchQuestion[]; report_language: ReportLanguage };
};

export type ResearchAssessment = {
  decision: "keep" | "follow_up";
  note: string;
  owner: string;
  finding_ids: readonly string[];
  artifact_id: string;
  content_hash: string;
};

export type ResearchFollowUp = { note: string; owner: string };

type ResearchIndexRow = {
  id: string;
  version: number;
  revision: number;
  status: "draft" | "uncertain" | "accepted";
  applicable: boolean;
};

type ResearchIndex = { active_id: string | null; records: ResearchIndexRow[] };

export type SupplementalResearch = ResearchIndexRow & {
  action: Item;
  proposal_id: string | null;
  evidence: Evidence[];
  connection: "ready" | "unavailable" | "changed" | "unconfigured";
  request: SupplementalRequest | null;
  run_id: string | null;
  run: RunProjection | null;
  findings: ResearchFindingsResponse | null;
  result: RunResultResponse | null;
  assessment: ResearchAssessment | null;
  follow_up?: ResearchFollowUp | null;
};

type ResearchWire = Omit<SupplementalResearch, "run" | "findings" | "result"> & {
  run: unknown; findings: unknown; result: unknown;
};

function parseSupplementalResearch(value: ResearchWire): SupplementalResearch {
  const { run_id: id, run, findings, result } = value;
  return {
    ...value,
    run: id && run != null ? parseRunProjection(run, id) : null,
    findings: id && findings != null ? parseResearchFindings(findings, id) : null,
    result: id && result != null ? parseRunResult(result, id) : null,
  };
}

export class FieldworkRequestError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

const base = "/api/fieldwork/projects/northstar";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(base + path, { ...init, redirect: "error" });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: { message?: string } } | null;
    throw new FieldworkRequestError(payload?.detail?.message || "工作台暂时无法完成操作。", response.status);
  }
  return response.json() as Promise<T>;
}

function post<T = Project>(path: string, body: object) {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const fieldworkApi = {
  researchIndex: (signal?: AbortSignal) => request<ResearchIndex>("/research", { signal }),
  research: async (id: string, signal?: AbortSignal) =>
    parseSupplementalResearch(await request<ResearchWire>(`/research/${encodeURIComponent(id)}`, { signal })),
  submitResearch: async (id: string, questions: readonly ResearchQuestion[], report_language: ReportLanguage) =>
    parseSupplementalResearch(await post<ResearchWire>(`/research/${encodeURIComponent(id)}/submit`, { questions, report_language })),
  retryResearch: async (id: string) =>
    parseSupplementalResearch(await post<ResearchWire>(`/research/${encodeURIComponent(id)}/retry`, {})),
  assessResearch: async (id: string, value: ResearchAssessment & { revision: number }) =>
    parseSupplementalResearch(await post<ResearchWire>(`/research/${encodeURIComponent(id)}/assessment`, value)),
  recordResearchFollowUp: async (id: string, value: ResearchFollowUp & { revision: number }) =>
    parseSupplementalResearch(await post<ResearchWire>(`/research/${encodeURIComponent(id)}/follow-up`, value)),
  project: (signal?: AbortSignal) => request<Project>("", { signal }),
  history: () => request<History>("/history"),
  proposal: (id: string) => request<Proposal>(`/proposals/${encodeURIComponent(id)}`),
  upload: (file: File, title: string, predecessor: string) => {
    const params = new URLSearchParams({ title });
    if (predecessor) params.set("replace", predecessor);
    return request<Project>(`/materials?${params}`, {
      method: "POST",
      headers: { "Content-Type": "application/pdf" },
      body: file,
    });
  },
  analyze: (material_id: string, work_order_id?: string) => post("/analysis", { material_id, work_order_id }),
  review: (proposal_id: string, decision: "accept" | "return", feedback: string) =>
    post("/review", { proposal_id, decision, feedback }),
  progress: () => post("/progress", { sample_prepared: true }),
  liveEvidence: (proposal: string, evidence: string) =>
    request<LiveEvidence>(`/proposals/${encodeURIComponent(proposal)}/evidence/${encodeURIComponent(evidence)}/live`),
  export: (version: number, format: "md" | "json" | "html") => `${base}/exports/${version}.${format}`,
  walkthrough: () => request<WalkthroughView>("/walkthrough"),
  preflight: () => post<WalkthroughView>("/walkthrough/preflight", {}),
  authorize: (preview_id: string) => post<WalkthroughView>("/walkthrough/authorize", {preview_id, authorized: true}),
  reconcile: (action_id: string) => post<WalkthroughView>("/walkthrough/reconcile", {action_id}),
  confirmSamples: (action_id: string, readback_digest: string) =>
    post<WalkthroughView>("/walkthrough/confirm", {action_id, readback_digest, verified: true}),
};
