import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import type { BoundFinding } from "../researchFindings";
import { fieldworkApi, type Evidence, type Project, type ResearchAssessment, type ResearchFollowUp, type SupplementalResearch } from "./fieldworkClient";
import { returnToResearchAction, supplementalResearchAddress } from "./researchRoutes";
import { researchStatus, useSupplementalResearch } from "./useSupplementalResearch";

type OpenEvidence = (evidence: Evidence, proposal: string | null, event: MouseEvent<HTMLButtonElement>) => void;

type PanelProps = {
  project: Project;
  requested?: string;
  onOpenEvidence: OpenEvidence;
  onReview: () => void;
  interviewPossible: boolean;
};

export function FieldworkResearchPanel(props: PanelProps) {
  const { project, requested } = props;
  const [index, setIndex] = useState<Awaited<ReturnType<typeof fieldworkApi.researchIndex>>>();
  useEffect(() => {
    const controller = new AbortController();
    void fieldworkApi.researchIndex(controller.signal).then((value) => {
      if (!controller.signal.aborted && Array.isArray(value.records)) setIndex(value);
    }).catch(() => {});
    return () => controller.abort();
  }, [project.id, project.revision, project.confirmed.version]);
  const active = index?.active_id;
  const id = requested ?? active ?? index?.records[0]?.id;
  if (!id) return null;

  return <div className="fw-research">
    <LinkedActionResearch key={id} {...props} id={id} />
    {index?.records.some((row) => row.id !== id) && <details className="fw-research-history">
      <summary>研究记录</summary>
      <ul>{index.records.filter((row) => row.id !== id).map((row) => <li key={row.id}>
        <a href={returnToResearchAction(row.id)}>V{row.version} · 项目修订 {row.revision} · {row.applicable ? "当前" : "需重核"}</a>
      </li>)}</ul>
    </details>}
  </div>;
}

function LinkedActionResearch({ project, requested, onOpenEvidence, onReview, interviewPossible, id }: PanelProps & { id: string }) {
  const { record, busy, readError, writeError, read, change } = useSupplementalResearch(id);
  const origin = useRef<HTMLHeadingElement>(null);
  const current = record?.applicable && project.revision === record.revision &&
    project.confirmed.version === record.version && project.intake?.state !== "pending";
  const selectable = current && record?.connection === "ready" && Boolean(record.findings && record.result) && !readError;
  const assessment = record?.assessment;
  const liveAccess = current && project.confirmed.items.find(({ area, state }) => area === "live_access" && state === "waiting");

  useLayoutEffect(() => {
    if (!requested) return;
    origin.current?.focus({ preventScroll: true });
    origin.current?.scrollIntoView?.({ block: "nearest" });
  }, [requested]);

  return <section className="fw-research-main" aria-label="走查方法研究">
    <div className="fw-research-head">
      <div>
        <h3 tabIndex={-1} ref={origin}>走查方法研究</h3>
        {record && <p role="status">{researchStatus(record, readError)}</p>}
      </div>
      {record && (record.status !== "draft" || current) &&
        <a className="fw-secondary" href={supplementalResearchAddress(record.id)}>
          {record.status === "draft" ? "研究走查方法" : record.findings && record.result ? "打开研究报告" : "查看研究任务"}
        </a>}
    </div>
    {!record && !readError && <p role="status">正在读取项目研究…</p>}
    {readError && <div>
      <p role="alert">暂时无法读取这次项目研究。</p>
      <button type="button" className="fw-secondary" onClick={() => void read()}>重新读取研究</button>
    </div>}
    {record && <>
      {!current && <p className="fw-research-stale">依据已经变化，当前适用性需重核。</p>}
      <div className="fw-research-layers">
        <section aria-label="通用研究发现">
          <h4>通用研究发现</h4>
          {record.findings && record.result
            ? <ResearchObservations record={record} selectable={Boolean(selectable && !assessment)}
                assessedIds={assessment?.finding_ids ?? []} />
            : <p>{record.run?.execution_status === "failed" ? "这次研究失败，暂无可采用的发现。" : "目前没有可核对的研究成果。"}</p>}
        </section>
        <section aria-label="项目事实与原句">
          <h4>项目事实与原句</h4>
          <p className="fw-muted">V{record.version} · 项目修订 {record.revision}</p>
          <p><strong>{record.action.action}</strong></p>
          <p>{record.action.reason}</p>
          {record.action.owner && <p>跟进人 · {record.action.owner}</p>}
          {record.action.question && <p>待核 · {record.action.question}</p>}
          {current && <p>已在项目中确认备样完成。</p>}
          {liveAccess && <p>实时告警读取仍待授权。{liveAccess.owner && `跟进人 · ${liveAccess.owner}`}</p>}
          {interviewPossible && <p>项目可按当前安排继续访谈。</p>}
          {record.evidence.map((entry) => <button key={entry.id} className="fw-citation" type="button"
            aria-label={`查看依据：${entry.title}`} onClick={(event) => onOpenEvidence(entry, record.proposal_id, event)}>
            <span aria-hidden="true">↳</span> {entry.title}
          </button>)}
        </section>
        <section aria-label="本项目适用判断">
          <h4>本项目适用判断</h4>
          {assessment ? <div className="fw-research-assessment">
            <strong>{assessment.decision === "keep" ? "维持原安排" : "业务待负责人核实"}</strong>
            <p>{assessment.note}</p>
            {assessment.owner && <p>负责角色 · {assessment.owner}</p>}
          </div> : selectable && record.findings
            ? <AssessmentForm busy={busy} onSave={(fields) => {
              const artifact = record.findings!.artifact;
              void change(() => fieldworkApi.assessResearch(record.id, {
                ...fields, revision: record.revision, artifact_id: artifact.artifact_id, content_hash: artifact.content_hash,
              }));
            }} />
            : !current && <p>请按当前安排与资料重新核实。</p>}
          {record.follow_up ? <div className="fw-research-assessment fw-research-follow-up">
            <strong>已记录待核事项</strong>
            <p>{record.follow_up.note}</p>
            <p>负责角色 · <span>{record.follow_up.owner}</span></p>
          </div> : current && !readError && <details className="fw-research-follow-up" open={!selectable}>
            <summary>记录待核事项</summary>
            <LocalFollowUpForm busy={busy} onSave={(fields) =>
              void change(() => fieldworkApi.recordResearchFollowUp(record.id, { revision: record.revision, ...fields }))} />
          </details>}
          {writeError && <p role="alert">{writeError}</p>}
          <button className="fw-text" type="button" onClick={onReview}>前往阶段评审</button>
        </section>
      </div>
    </>}
  </section>;
}

function ResearchObservations({ record, selectable, assessedIds }: {
  record: SupplementalResearch;
  selectable: boolean;
  assessedIds: readonly string[];
}) {
  const report = record.findings?.report;
  if (!report) return null;
  return <div className="fw-research-findings">
    {report.questions.map((question) => {
      const disposition = report.dispositions.find(({ question_id }) => question_id === question.question_id);
      return <div className="fw-research-question" key={question.question_id}>
        <p><strong>{question.text}</strong></p>
        {disposition?.status === "unresolved" ? <p>待查 · {disposition.reason}</p> :
          report.findings.filter(({ question_id }) => question_id === question.question_id).map((finding) =>
            <ResearchFinding key={finding.finding_id} finding={finding} id={record.id}
              selectable={selectable} adopted={assessedIds.includes(finding.finding_id)} />)}
      </div>;
    })}
  </div>;
}

function ResearchFinding({ finding, id, selectable, adopted }: {
  finding: BoundFinding; id: string; selectable: boolean; adopted: boolean;
}) {
  return <div className="fw-research-finding">
    {selectable ? <label>
      <input type="checkbox" name="finding" value={finding.finding_id} form="fw-research-assessment-form" />
      <span>{finding.statement}</span>
    </label> : <p>{finding.statement}{adopted && <small> · 已用于判断</small>}</p>}
    <a href={supplementalResearchAddress(id, finding.finding_id)}>核对公开引文</a>
  </div>;
}

function LocalFollowUpForm({ busy, onSave }: {
  busy: boolean;
  onSave: (followUp: ResearchFollowUp) => void;
}) {
  const [missing, setMissing] = useState(false);
  return <form className="fw-research-assessment" onSubmit={(event) => {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const note = String(fields.get("note")).trim();
    const owner = String(fields.get("owner")).trim();
    setMissing(!note || !owner);
    if (note && owner) onSave({ note, owner });
  }}>
    <label>请核实什么
      <textarea name="note" rows={2} required maxLength={2000} />
    </label>
    <label>请谁核实
      <input name="owner" required maxLength={160} />
    </label>
    <p className="fw-muted">仅保存到项目，可稍后研究或继续按已确认安排推进。</p>
    {missing && <p role="alert">请填写待核问题及负责角色。</p>}
    <button className="fw-secondary" type="submit" disabled={busy}>保存待核事项</button>
  </form>;
}

function AssessmentForm({ busy, onSave }: {
  busy: boolean;
  onSave: (fields: Omit<ResearchAssessment, "artifact_id" | "content_hash">) => void;
}) {
  const [decision, setDecision] = useState<ResearchAssessment["decision"]>("keep");
  const [missing, setMissing] = useState(false);
  return <form id="fw-research-assessment-form" className="fw-research-assessment" onSubmit={(event) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const finding_ids = fields.getAll("finding").map(String);
    setMissing(!finding_ids.length);
    if (busy || !finding_ids.length) return;
    onSave({ decision, finding_ids, note: String(fields.get("note")).trim(), owner: String(fields.get("owner")).trim() });
  }}>
    <label>判断
      <select value={decision} onChange={(event) => setDecision(event.target.value === "follow_up" ? "follow_up" : "keep")}>
        <option value="keep">维持原安排</option>
        <option value="follow_up">业务待负责人核实</option>
      </select>
    </label>
    <label>判断理由与下一步
      <textarea name="note" rows={3} required maxLength={2000} />
    </label>
    <label>负责角色{decision === "keep" ? "（可选）" : ""}
      <input name="owner" aria-label="负责角色" required={decision === "follow_up"} maxLength={160} />
    </label>
    <p className="fw-muted">先选一条或多条研究发现。已确认的安排仍由阶段评审更新。</p>
    {missing && <p role="alert">请选择用于本次判断的发现。</p>}
    <button className="fw-primary" type="submit" disabled={busy}>保存适用判断</button>
  </form>;
}
