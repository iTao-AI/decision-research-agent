import { localBackendOrigin, validateLiveRunId } from "./apiClient";
import { STRUCTURED_RESEARCH_PROFILE, type LiveResearchProfile, type ResearchQuestion } from "./researchFindings";
import { RESEARCH_QUESTIONS_MAX } from "./researchScope";

type Draft = { questions: readonly ResearchQuestion[]; profile: LiveResearchProfile };
type AcceptedDraft = Draft & { origin: string; runId: string; startedAt: number };

const draftKey = "dra.workspace.session.draft";
const acceptedKey = "dra.workspace.session.accepted";

function isDraft(value: unknown): value is Draft {
  if (!value || typeof value !== "object") return false;
  const row = value as Draft;
  return (row.profile === "generic" || row.profile === STRUCTURED_RESEARCH_PROFILE) &&
    Array.isArray(row.questions) && row.questions.length > 0 && row.questions.length <= RESEARCH_QUESTIONS_MAX &&
    row.questions.every((question) => question && typeof question.question_id === "string" &&
      /^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(question.question_id) && typeof question.text === "string");
}

function read(key: string): unknown {
  try {
    return JSON.parse(window.sessionStorage.getItem(key) ?? "null");
  } catch {
    return null;
  }
}

export function workspaceSession() {
  const draft = read(draftKey);
  const accepted = read(acceptedKey) as AcceptedDraft | null;
  const validRun = isDraft(accepted) && typeof accepted.runId === "string" && validateLiveRunId(accepted.runId).ok &&
    typeof accepted.origin === "string" && localBackendOrigin(accepted.origin) === accepted.origin && Number.isFinite(accepted.startedAt);
  return { draft: isDraft(draft) ? draft : undefined, accepted: validRun ? accepted : undefined };
}

function save(key: string, value: Draft | AcceptedDraft | undefined) {
  try {
    if (value) window.sessionStorage.setItem(key, JSON.stringify(value));
    else window.sessionStorage.removeItem(key);
  } catch { /* The workspace still works without session storage. */ }
}

export function saveWorkspaceDraft(value: Draft) {
  save(draftKey, value);
}

export function saveWorkspaceRun(value?: AcceptedDraft) {
  save(acceptedKey, value);
}
