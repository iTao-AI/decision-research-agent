import { useState } from "react";

import type { Citation, Project, Proposal } from "./diagnosisClient";
import { diagnosisApi, DiagnosisRequestError, type RunIntent } from "./diagnosisClient";
import type { Mutate } from "./diagnosisEvidence";

type Append = (text: string, sourceIds?: string[], proposalId?: string) => void;

export const activeDiagnosis = new Set(["running", "queued", "pending"]);
export const omissionLabels: Record<string, string> = {
  not_authorized: "本轮未授权", selection_limit: "超出本轮材料上限", draft_not_authorized: "工作稿未进入本轮分析",
  prior_context_not_authorized: "上次建议的输入授权不再完整", uninspected: "未逐条读取", rows_summarized: "包含未逐行查读的记录，另见计算回读",
};
export const runErrors: Record<string, string> = {
  diagnosis_failed: "诊断执行失败。", diagnosis_timeout: "本轮诊断已超时。",
  diagnosis_output_limit: "本轮模型回复达到长度上限。已保存的工作稿可以继续编辑。",
  diagnosis_model_limit: "已达本轮模型调用上限。", diagnosis_tool_limit: "已达本轮工具调用上限。",
  diagnosis_proposal_invalid: "模型回复未形成可用建议。", diagnosis_citation_unobserved: "部分引用没有匹配实际回读。",
  diagnosis_citation_missing: "模型回复缺少可核对引用。", diagnosis_private_debug_enabled: "当前调试配置不允许发送项目材料。",
  access_revoked: "输入授权已撤回。", operator_cancelled: "操作员已取消。",
  service_interrupted: "本地服务已中断。", service_restarted: "本地服务已重启。",
};
export const runStatus: Record<string, string> = {
  queued: "已排队", pending: "待运行", running: "诊断进行中", ready: "建议已生成", failed: "诊断未完成",
  cancelled: "已取消", interrupted: "已中断",
};

export function DiagnosisRun({ project, dirty, busy, mutate }: {
  project: Project; dirty: boolean; busy: boolean; mutate: Mutate;
}) {
  const [question, setQuestion] = useState("");
  const [intent, setIntent] = useState<RunIntent | null>(null);
  const [retryNeeded, setRetryNeeded] = useState(false);
  const current = project.runs.filter((run) => activeDiagnosis.has(run.status));
  const contextCount = project.materials.filter((material) => material.granted).length;
  const historicalCount = project.materials.filter((material) => material.granted && !material.active).length;
  const possible = contextCount > 0;
  const destination = project.destination;

  async function start(snapshot: RunIntent) {
    setIntent(snapshot);
    setRetryNeeded(false);
    await mutate(async () => {
      try {
        await diagnosisApi.run(project.id, snapshot);
        setIntent(null);
      } catch (error) {
        if (error instanceof DiagnosisRequestError && error.status < 500) setIntent(null);
        else setRetryNeeded(true);
        throw error;
      }
    }, "已收到启动回执。可以继续编辑工作稿。");
  }

  return <section className="fd-card" id="fd-diagnosis" aria-labelledby="fd-run-title">
    <div className="fd-section-head"><h2 id="fd-run-title">机会诊断</h2></div>
    <form className="fd-form" onSubmit={(event) => {
      event.preventDefault();
      if (!intent && destination && possible && question.trim() && current.length === 0 && !busy) {
        void start({ key: crypto.randomUUID(), question, destination });
      }
    }}>
      {destination ? <div className="fd-context">
        <span>诊断目的地 <strong>{destination}</strong></span>
        <span>{contextCount} 份材料已授权{historicalCount > 0 && `（含 ${historicalCount} 份旧版）`} · {project.draft.granted ? "已授权当前已保存稿" : "无已授权稿"}</span>
      </div> : <p className="fd-muted">诊断模型未配置。仍可编辑、保存和复制工作稿。</p>}
      {destination && !possible && <p className="fd-muted">授权至少一份材料后，可启动诊断。你也可另外授权已保存的工作稿。</p>}
      {dirty && project.draft.granted && <p className="fd-muted">诊断使用已保存且获准的稿件版本。此处的未保存编辑仍留在浏览器。</p>}
      <label>这次要判断什么？<textarea rows={3} value={question} disabled={!!intent || busy} maxLength={4096}
        onChange={(event) => setQuestion(event.target.value)} placeholder="例如，客户交接出现返工，这周应先验证哪项改进？" /></label>
      <div className="fd-actions">
        <button type="submit" disabled={busy || !destination || !possible || !question.trim() || !!intent || current.length > 0}>{project.latest_proposal ? "运行新一轮诊断" : "启动诊断"}</button>
      </div>
      {retryNeeded && intent && <div className="fd-error" role="alert">
        <p>启动回执不完整。可以用原请求恢复状态。</p>
        <div className="fd-actions">
          <button type="button" className="fd-secondary" disabled={busy || destination !== intent.destination}
            onClick={() => void start(intent)}>按原请求恢复</button>
          <button type="button" className="fd-secondary" disabled={busy}
            onClick={() => { setIntent(null); setRetryNeeded(false); }}>清除待确认请求</button>
        </div>
      </div>}
    </form>
    {project.runs.length > 0 && <ul className="fd-run-list" aria-label="诊断运行记录">
      {project.runs.map((run) => <li key={run.id} className="fd-row">
        <div><strong>{runStatus[run.status] ?? run.status}</strong>{run.question && <p>{run.question}</p>}
          {run.error && <p className="fd-muted">{runErrors[run.error] ?? run.error}</p>}</div>
        {activeDiagnosis.has(run.status) && <button type="button" className="fd-secondary" disabled={busy}
          onClick={() => void mutate(() => diagnosisApi.cancel(project.id, run.id), "取消请求已处理。")}>取消诊断</button>}
      </li>)}
    </ul>}
  </section>;
}

export function DiagnosisProposals({ project, busy, onRead, append }: {
  project: Project; busy: boolean; onRead: (citation: Citation) => void; append: Append;
}) {
  const [compareId, setCompareId] = useState("");
  const latest = project.latest_proposal;
  const prior = project.proposals.filter((proposal) => proposal.id !== latest?.id);
  const compare = prior.find((proposal) => proposal.id === compareId);
  return <section className="fd-card" aria-labelledby="fd-proposal-title" id="fd-proposals">
    <div className="fd-section-head"><h2 id="fd-proposal-title">诊断建议</h2>{latest && <span>待人工判断</span>}</div>
    {!latest && <p className="fd-muted">一轮诊断结束后，可回读支持建议的记录，并选择要带入人稿的内容。</p>}
    {prior.length > 0 && <label className="fd-comparison-select">对照历史建议<select value={compareId} onChange={(event) => setCompareId(event.target.value)}>
      <option value="">仅看最新建议</option>
      {prior.map((proposal) => <option key={proposal.id} value={proposal.id}>{proposal.recommendation.slice(0, 80)}</option>)}
    </select></label>}
    {latest && <div className={compare ? "fd-comparison" : undefined}>
      <ProposalContent proposal={latest} title="最新建议" project={project} busy={busy} onRead={onRead} append={append} />
      {compare && <ProposalContent proposal={compare} title="历史建议" project={project} busy={busy} onRead={onRead} append={append} />}
    </div>}
  </section>;
}

function ProposalContent({ proposal, title, project, busy, append, onRead }: {
  proposal: Proposal; title: string; project: Project; busy: boolean; append: Append; onRead: (citation: Citation) => void;
}) {
  const sources = proposal.source_material_ids ?? [...new Set(proposal.citations.map((citation) => citation.material_id))];
  const changed = project.materials.some((material) => sources.includes(material.id) && (!material.active || !material.granted));
  const citationLabels = proposal.citations.map((citation) => citationLabel(project, citation));
  const draftChanged = !!proposal.draft_revision && proposal.draft_revision !== project.draft.revision;
  const fields = [
    ["建议优先验证", proposal.recommendation], ["判断依据", proposal.rationale],
    ["备选方案", proposal.alternatives], ["验证方式", proposal.test], ["这轮变化与冲突", proposal.change_notes],
  ];
  return <article className="fd-proposal" aria-label={title}>
    <h3>{title}</h3>
    {proposal.question && <p className="fd-muted fd-text">{proposal.question}</p>}
    {proposal.draft_revision && <p className="fd-muted fd-text">启动时的已保存工作稿 · 修订 {proposal.draft_revision}</p>}
    {draftChanged
      ? <p className="fd-context fd-text">当前已保存稿已更新（修订 {project.draft.revision}）。请对照两版后决定是否采用建议。</p>
      : proposal.draft_revision && <p className="fd-muted">与当前已保存稿是同一修订。</p>}
    {proposal.draft_in_model_context !== undefined && <p className="fd-muted">
      {proposal.draft_in_model_context ? "该版工作稿正文已作为本轮模型输入。" : "该版工作稿正文未进入本轮模型输入。"}
    </p>}
    {changed && <p className="fd-context">部分来源已经替换或撤权，请核对当前状态后再使用此建议。</p>}
    {fields.map(([label, text]) => text && <div className="fd-proposal-field" key={label}>
      <h4>{label}</h4><p className="fd-text">{text}</p>
      <button type="button" className="fd-plain" disabled={busy} onClick={() => append(label === "判断依据" && citationLabels.length > 0
        ? `${text}\n\n引用\n${citationLabels.join("\n")}` : text, sources, proposal.id)}>将{label}加入工作稿</button>
    </div>)}
    <section className="fd-proposal-field" aria-label="引用与核算">
      <h4>引用与核算</h4>
      {proposal.citations.length ? <DiagnosisCitationList citations={proposal.citations} project={project} onRead={onRead} />
        : <p className="fd-muted">本建议无来源引用可打开。</p>}
    </section>
    <details className="fd-disclosure">
      <summary>实际读取、计算与省略</summary>
      {proposal.read_log.length ? <DiagnosisCitationList citations={proposal.read_log} project={project} onRead={onRead} />
        : <p className="fd-muted">没有记录到来源读取。</p>}
      {proposal.omitted.length > 0 && <ul className="fd-list">{proposal.omitted.map((item, index) => <li key={index}>
        {item.title ?? project.materials.find((material) => material.id === item.material_id)?.title ?? "材料"} · {omissionLabels[item.reason] ?? item.reason}
        {item.count !== undefined && `（${item.count}）`}</li>)}</ul>}
    </details>
  </article>;
}

export function DiagnosisCitationList({ citations, project, onRead }: {
  citations: Citation[]; project: Project; onRead: (citation: Citation) => void;
}) {
  return <ul className="fd-citations">{citations.map((citation, index) => (
    <li key={`${citation.material_id}:${citation.anchor}:${index}`}><button type="button" className="fd-secondary"
      onClick={() => onRead(citation)}>{citationLabel(project, citation)}</button></li>
  ))}</ul>;
}

function citationLabel(project: Project, citation: Citation) {
  const material = project.materials.find((item) => item.id === citation.material_id);
  return `${material?.title ?? citation.material_id} · ${citation.anchor}${material ? ` · 第 ${material.version} 版` : ""}`;
}
