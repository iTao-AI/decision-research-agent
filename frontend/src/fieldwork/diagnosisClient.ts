import type { ResearchFindingsReport } from "../researchFindings";

const base = "/api/fieldwork/diagnosis";
const part = encodeURIComponent;

export type ProjectSummary = { id: string; title: string };
export type ProjectIndex = { projects: ProjectSummary[]; destination: string | null; research_destination: string | null };
export type Material = {
  id: string; title: string; kind: "text" | "csv" | "pdf"; anchors: string[]; columns: string[];
  version: number; replaces: string | null; granted: boolean; active: boolean; grant_destination?: string | null;
};
export type Citation = { material_id: string; anchor: string };
export type Source = Citation & { title: string } & (
  | { kind: "text"; text: string; line_start: number; line_end: number }
  | { kind: "pdf"; text: string; page_start: number; page_end: number }
  | { kind: "csv"; row: number; cells: { column: string; value: string }[] }
  | { kind: "csv"; operation: string; column: string; value: number | string; sample_size: number; total_rows: number; rounded?: boolean;
      rows: { anchor: string; row: number; value: number | string }[]; empty_rows: number | number[] }
);
export type VisitWords = Record<"role" | "opening" | "alternative" | "stop_condition" | "keep" | "gap", string>;
type Locator = Citation & { version: number };
export type VisitQuestion = VisitWords & {
  origin: "local" | "model" | "inspection"; run_id: string | null;
  case: Locator; comparison: Locator | null; supplement?: Locator | null; limit: string;
  local_coverage?: VisitQuestion['coverage'];
  coverage: { material_id: string; version: number; kind: string; columns: string[]; total: number;
    inspected: string[]; calculations: string[] }[];
};
export type Selection = Record<string, string>;
export type VisitEdit = {
  words: VisitWords; scope: string; reason: string; observation: string; decision: "needed" | "deferred" | "cancelled" | "declined";
};
export type VisitNote = VisitQuestion & Omit<VisitEdit, "words"> & { revision: number; selection: Selection };
export type VisitPage = {
  revision: string; selection: Selection; suggestion: VisitQuestion | null; model: VisitQuestion | null;
  pair?: { comparable: string[]; different: string[]; excluded: string[] };
  why: string; records: (Source & { version: number })[]; options: { label: string; anchor: string }[];
  history: (VisitNote | { hidden: true; revision: number })[]; available: string[]; current: VisitNote | null;
  changed: boolean; serial: number; incoming: string[];
};
export type Proposal = {
  next_question?: VisitQuestion | null;
  id: string; recommendation: string; rationale: string; alternatives: string; test: string; change_notes: string;
  citations: Citation[]; public_question: string | null; read_log: Citation[];
  omitted: { material_id?: string; title?: string; reason: string; count?: number }[];
  source_material_ids?: string[];
  question?: string; draft_revision?: string; draft_in_model_context?: boolean; previous_proposal_id?: string | null;
};
export type Draft = {
  revision: string; text: string; granted: boolean; historical_grants?: boolean; grant_destination?: string | null;
  source_material_ids?: string[]; proposal_basis?: { id: string; citations: Citation[] }[];
};
export type DraftSummary = { revision: string; preview: string };
export type Run = { id: string; status: string; error?: string | null; question?: string };
export type Project = ProjectSummary & {
  visit_available?: boolean;
  materials: Material[]; draft: Draft; latest_proposal: Proposal | null; proposals: Proposal[]; runs: Run[];
  destination: string | null; research_destination: string | null; pdf_available: boolean;
};
export type RunIntent = { key: string; question: string; destination: string };
export type ResearchIntent = RunIntent & { revision: string; confirmed: true };
export type ResearchSummary = {
  id: string; project_id: string; revision: string; question: string; destination: string; status: string; run_id: string | null;
};
export type Research = ResearchSummary & {
  connection: string;
  findings: { report: ResearchFindingsReport; artifact: { artifact_id: string; content_hash: string } } | null;
};

export class DiagnosisRequestError extends Error {
  constructor(readonly status: number, error: string) {
    super(error);
  }
}

export function diagnosisError(error: unknown) {
  return error instanceof DiagnosisRequestError ? error.message : "暂时无法连接工作台。请重试读取。";
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${base}${path}`, { ...options, mode: "same-origin", redirect: "error", cache: "no-store" });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: { message?: string } | string; message?: string } | null;
    const detail = payload?.detail;
    const message = typeof detail === "string" ? detail : detail?.message ?? payload?.message;
    throw new DiagnosisRequestError(response.status, message || "工作台无法完成操作。请核对本地服务和当前项目状态。");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function send<T>(method: "POST" | "PUT", path: string, body: object) {
  return request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

function projectPath(id: string) {
  return `/projects/${part(id)}`;
}

export const diagnosisApi = {
  projects: (signal?: AbortSignal) => request<ProjectIndex>("/projects", { signal }),
  create: (title: string) => send<Project>("POST", "/projects", { title }),
  project: (id: string, signal?: AbortSignal) => request<Project>(projectPath(id), { signal }),
  visit: (id: string, selection: Selection, signal?: AbortSignal) => {
    const query = new URLSearchParams(selection).toString();
    return request<VisitPage>(projectPath(id) + "/visit" + (query ? "?" + query : ""), { signal });
  },
  saveVisit: (id: string, body: VisitEdit & { key: string; revision: string; selection: Selection }) =>
    send<{ revision: number }>("PUT", projectPath(id) + "/visit", body),
  previewVisit: (id: string, { revision, selection }: VisitPage, observation: string) =>
    send<VisitWords>("POST", projectPath(id) + "/visit/preview", { revision, selection, observation }),
  checkVisit: (id: string, { revision, selection }: VisitPage) =>
    send<{ revision: string }>("POST", projectPath(id) + "/visit/check", { revision, selection }),
  material: (id: string, payload: { title: string; kind: "text" | "csv"; content: string; replaces?: string }) =>
    send("POST", `${projectPath(id)}/materials`, payload),
  pdf: (id: string, file: File, title: string, replaces: string) => {
    const query = new URLSearchParams({ title, authorized: "true" });
    if (replaces) query.set("replaces", replaces);
    return request(`${projectPath(id)}/pdf?${query}`, {
      method: "POST", headers: { "Content-Type": "application/pdf" }, body: file,
    });
  },
  materialGrant: (id: string, material: string, destination: string | null, allowed: boolean) =>
    send("PUT", `${projectPath(id)}/materials/${part(material)}/grant`, { destination, allowed }),
  source: (id: string, citation: Citation, signal?: AbortSignal) => request<Source>(
    `${projectPath(id)}/materials/${part(citation.material_id)}/source?${new URLSearchParams({ anchor: citation.anchor })}`,
    { signal },
  ),
  draft: (id: string, revision: string, text: string, sourceIds: string[], proposalIds: string[]) => send<Draft>("PUT", `${projectPath(id)}/draft`, {
    revision, text, ...(sourceIds.length ? { source_material_ids: sourceIds } : {}),
    ...(proposalIds.length ? { proposal_ids: proposalIds } : {}),
  }),
  drafts: (id: string, signal?: AbortSignal) => request<DraftSummary[]>(`${projectPath(id)}/drafts`, { signal }),
  draftVersion: (id: string, revision: string, signal?: AbortSignal) =>
    request<Draft>(`${projectPath(id)}/drafts/${part(revision)}`, { signal }),
  draftGrant: (id: string, revision: string, destination: string | null, allowed: boolean) =>
    send("PUT", `${projectPath(id)}/draft/grant`, { revision, destination, allowed }),
  run: (id: string, intent: RunIntent) => send<Run>("POST", `${projectPath(id)}/runs`, intent),
  cancel: (id: string, run: string) => send<Run>("POST", `${projectPath(id)}/runs/${part(run)}/cancel`, {}),
  researchIndex: (id: string, signal?: AbortSignal) => request<ResearchSummary[] | { research: ResearchSummary[] }>(
    `${projectPath(id)}/research`, { signal },
  ).then((result) => Array.isArray(result) ? result : result.research),
  research: (id: string, research: string, signal?: AbortSignal) =>
    request<Research>(`${projectPath(id)}/research/${part(research)}`, { signal }),
  submitResearch: (id: string, intent: ResearchIntent) => send<Research>("POST", `${projectPath(id)}/research`, intent),
  retryResearch: (id: string, research: string) => send<Research>("POST", `${projectPath(id)}/research/${part(research)}/retry`, {}),
};
