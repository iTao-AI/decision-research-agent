import { useEffect, useRef, useState } from "react";
import { WorkspaceDraft } from "../presentation/workspaceDraft";
import { WorkspaceNavigation } from "../presentation/workspaceNavigation";
import { WorkspaceReport } from "../presentation/workspaceReport";
import { WorkspaceTaskDetails } from "../presentation/workspaceTaskDetails";
import { STRUCTURED_RESEARCH_PROFILE, type ResearchQuestion } from "../researchFindings";
import { RESEARCH_QUESTIONS_MAX } from "../researchScope";
import type { LiveRunState } from "../useLiveRun";
import { workspaceStatus } from "../workspaceStatus";
import { fieldworkApi, type Evidence, type Project, type SupplementalResearch, type SupplementalRequest } from "./fieldworkClient";
import { affectedAreas } from "./projectApplicability";
import { returnToResearchAction } from "./researchRoutes";
import { researchStatus, useSupplementalResearch } from "./useSupplementalResearch";
import "./supplementalResearch.css";

const initialQuestions: readonly ResearchQuestion[] = [
  { question_id: "q1", text: "已有两份脱敏样本，现场接口暂不可用。怎样设计一场可以记录证据的售后走查？" },
  { question_id: "q2", text: "样本回放能验证哪些交接步骤？要记录哪些可观察结果？" },
  { question_id: "q3", text: "哪些结果必须现场观测实时告警？需要预先确认什么？" },
];
const reportLanguage = "zh-CN";

function draftKey(id: string) { return `dra.fieldwork.research.draft.${id}`; }

function readDraft(id: string): readonly ResearchQuestion[] {
  try {
    const rows: unknown = JSON.parse(window.sessionStorage.getItem(draftKey(id)) ?? "null");
    if (Array.isArray(rows) && rows.length > 0 && rows.length <= RESEARCH_QUESTIONS_MAX &&
        rows.every((row) => row && /^q[1-9]\d{0,3}$/.test(row.question_id) && typeof row.text === "string")) {
      return rows;
    }
  } catch { /* The editor still works without browser storage. */ }
  return initialQuestions;
}

function PublicRequest({ request, sent = false }: { request: SupplementalRequest; sent?: boolean }) {
  const title = sent ? "本次研究请求" : "即将发给研究服务的内容";
  return <section className="dw-supplement-outbound" aria-label={title}>
    <h2>{title}</h2>
    <dl>
      <div><dt>研究模式</dt><dd><code>{request.profile_id}</code></dd></div>
      <div><dt>报告语言</dt><dd><code>{request.scope.report_language}</code></dd></div>
      <div><dt>研究问题</dt><dd>{request.query || "尚未填写"}</dd></div>
    </dl>
    <p className="dw-supplement-preview-label">问题列表</p>
    <ol>{request.scope.questions.map(({ question_id, text }) => <li key={question_id}>
      <code>{question_id}</code><span>{text || "尚未填写"}</span>
    </li>)}</ol>
    {!sent && <p>请仅填写公开方法问题。检索词由研究服务在运行时生成。</p>}
  </section>;
}

function OriginalPassage({ evidence, proposal }: { evidence: Evidence; proposal: string | null }) {
  const [status, setStatus] = useState("");
  return <details className="dw-details">
    <summary>{evidence.title}</summary>
    <p>资料版本 {evidence.material_version ?? evidence.revision} · 第 {evidence.page_start} 页</p>
    <blockquote>{evidence.text}</blockquote>
    {proposal && evidence.producer_run_id !== "seed" && <button className="dw-outline" type="button"
      disabled={status === "正在核对原句…"} onClick={async () => {
        setStatus("正在核对原句…");
        try {
          const current = await fieldworkApi.liveEvidence(proposal, evidence.id);
          setStatus(current.status === "available" ? "当前回读与此冻结原句一致。" : "当前版本无法回读这条原句。");
        } catch {
          setStatus("当前版本无法回读这条原句。");
        }
      }}>核对当前回读</button>}
    {status && <p role="status">{status}</p>}
  </details>;
}

function observation(record: SupplementalResearch, readError: boolean): LiveRunState {
  const run = record.run ?? undefined;
  const report = record.findings && record.result ? record.result : undefined;
  const interrupted = readError || !run || record.connection !== "ready" ||
    (run.delivery_status === "ready" && !report && run.execution_status !== "failed");
  const ended = run && ["completed", "completed_with_fallback", "failed"].includes(run.execution_status);
  return {
    baseUrl: "", mode: "live", run, findings: report ? record.findings ?? undefined : undefined, result: report,
    status: report && !interrupted ? "result" : interrupted ? "observation_interrupted" : ended ? "terminal" : "polling",
  };
}

export function SupplementalResearchWorkspace({ id }: { id: string }) {
  const [questions, setQuestions] = useState(() => readDraft(id));
  const [project, setProject] = useState<Project>();
  const [finding] = useState(() => new URLSearchParams(window.location.search).get("finding") ?? undefined);
  const questionNumber = useRef(Math.max(...questions.map(({ question_id }) => Number(question_id.slice(1)))) + 1);
  const { record, busy, readError, writeError, read, change } = useSupplementalResearch(id);
  const publicQuestions = questions.map(({ question_id, text }) => ({ question_id, text: text.trim() }));
  const outbound: SupplementalRequest = {
    query: publicQuestions[0].text,
    profile_id: STRUCTURED_RESEARCH_PROFILE,
    scope: { questions: publicQuestions, report_language: reportLanguage },
  };
  const interviewPossible = project?.confirmed.items.some(({ area, state }) => area === "interview" && state === "proceed") &&
    !affectedAreas(project).has("interview");

  useEffect(() => {
    window.document.title = "DRA · 走查方法研究";
    const controller = new AbortController();
    void fieldworkApi.project(controller.signal).then((value) => {
      if (!controller.signal.aborted) setProject(value);
    }).catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    try {
      if (record?.status === "accepted" || record?.status === "uncertain") window.sessionStorage.removeItem(draftKey(id));
      else window.sessionStorage.setItem(draftKey(id), JSON.stringify(questions));
    } catch { /* The editor still works without browser storage. */ }
  }, [id, questions, record?.status]);

  const state = record?.status === "accepted" ? observation(record, readError) : undefined;
  const available = Boolean(record?.applicable && record.connection === "ready" && !readError && !busy);
  return <div className="dra-workspace dw-modular dw-paper dw-supplement">
    <header className="dw-header"><div className="dw-chrome">
      <WorkspaceNavigation active="research" />
      <a className="dw-outline dw-supplement-return" href={returnToResearchAction(id)}>返回原事项</a>
    </div></header>
    <main className="dw-supplement-content">
      <div className="dw-supplement-heading">
        <p>来自售后走查</p>
        <h1>走查方法研究</h1>
        {record && <p role="status">{researchStatus(record, readError)}</p>}
      </div>
      {readError && <p role="alert">暂时无法读取这次项目研究。</p>}
      {writeError && <p role="alert">{writeError}</p>}
      {(readError || record?.connection === "unavailable" || record?.connection === "unconfigured") &&
        <button className="dw-outline" type="button" disabled={busy} onClick={() => void read()}>重新读取研究状态</button>}
      {!record && !readError && <p role="status">正在读取项目研究…</p>}
      {record && <>
        <div className="dw-supplement-grid">
          <section className="dw-supplement-local" aria-label="项目里供我参考的材料">
            <h2>项目里供我参考的材料</h2>
            <p>V{record.version} · 项目修订 {record.revision}</p>
            <p><strong>{record.action.action}</strong></p>
            <p>{record.action.reason}</p>
            {record.action.owner && <p>跟进人 · {record.action.owner}</p>}
            {record.action.question && <p>待核 · {record.action.question}</p>}
            {record.evidence.map((evidence) => <OriginalPassage key={evidence.id} evidence={evidence} proposal={record.proposal_id} />)}
          </section>
          <div className="dw-supplement-work">
            {!record.applicable && <p className="dw-supplement-notice">依据已经变化，当前适用性需重核。</p>}
            {record.status === "draft" && <WorkspaceDraft
              language="zh" profile={STRUCTURED_RESEARCH_PROFILE} questions={questions}
              connected={available} locked={busy || !record.applicable} canStartFresh={false} followUpRunning={false}
              unavailableHint={record.connection === "unconfigured" ? "独立研究服务尚未配置。草稿可以保留在本会话。" :
                "请核对专用于项目补充研究的服务，再发送这份草稿。"}
              submitLabel="发送这份研究请求" onStartFresh={() => {}}
              submissionPreview={<PublicRequest request={outbound} />}
              onEdit={(id, text) => setQuestions((rows) => rows.map((row) => row.question_id === id ? { ...row, text } : row))}
              onAdd={() => {
                const question_id = `q${questionNumber.current++}`;
                setQuestions((rows) => rows.length < RESEARCH_QUESTIONS_MAX ? [...rows, { question_id, text: "" }] : rows);
              }}
              onRemove={(id) => setQuestions((rows) => rows.length < 2 ? rows : rows.filter(({ question_id }) => id !== question_id))}
              onSubmit={() => void change(() => fieldworkApi.submitResearch(id, publicQuestions, reportLanguage))}
            />}
            {record.request && record.status !== "draft" && <PublicRequest request={record.request} sent />}
            {record.status === "uncertain" && <>
              <p>可能已经受理。核对沿用上次发送的内容和提交身份。</p>
              <button className="dw-outline" type="button" disabled={!available}
                onClick={() => void change(() => fieldworkApi.retryResearch(id))}>核对原研究请求</button>
            </>}
            {state && state.status !== "result" && <WorkspaceTaskDetails language="zh" state={state}
              phase={workspaceStatus(state, record.run_id ?? undefined)} runId={record.run_id ?? undefined}
              onCheckStatus={() => void read()} />}
            {interviewPossible && <p className="dw-supplement-notice">项目可按当前安排继续访谈。</p>}
          </div>
        </div>
        {state?.status === "result" && state.result && <section className="dw-supplement-report" aria-labelledby="supplement-report">
          <div className="dw-supplement-report-title">
            <h2 id="supplement-report">研究报告</h2>
          </div>
          <WorkspaceReport language="zh" result={state.result} findings={state.findings} run={state.run}
            initialView={finding ? "sources" : "report"} initialFindingId={finding} />
        </section>}
      </>}
    </main>
  </div>;
}
