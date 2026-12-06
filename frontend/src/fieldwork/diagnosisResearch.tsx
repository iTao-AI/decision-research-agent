import { useEffect, useRef, useState } from "react";

import { safeHttpUrl } from "../presentation/resultReader";
import { STRUCTURED_RESEARCH_PROFILE } from "../researchFindings";
import { diagnosisApi, DiagnosisRequestError, diagnosisError, type Project, type Research, type ResearchIntent, type ResearchSummary } from "./diagnosisClient";

const statusLabels: Record<string, string> = {
  pending: "等待运行", running: "正在研究", ready: "发现已回到项目", failed: "研究未完成",
  uncertain: "提交回执待确认", accepted: "已有研究身份，成果待核对",
};
const connectionLabels: Record<string, string> = {
  unconfigured: "公开研究服务未配置。", unavailable: "暂时无法连接隔离研究服务。", changed: "研究目的地已变更，请核对原服务。",
};
const observationalStatuses = new Set(["pending", "running", "accepted"]);

function outbound(question: string) {
  return {
    query: question,
    profile_id: STRUCTURED_RESEARCH_PROFILE,
    scope: { questions: [{ question_id: "q1", text: question }], report_language: "zh-CN" },
  };
}

export function DiagnosisResearch({ project, busy, append }: {
  project: Project; busy: boolean; append: (text: string) => void;
}) {
  const [rows, setRows] = useState<ResearchSummary[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [selected, setSelected] = useState<Research | null>(null);
  const [question, setQuestion] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [pendingIntent, setPendingIntent] = useState<ResearchIntent | null>(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [observationError, setObservationError] = useState("");
  const locked = useRef(false);
  const outboundBlocked = busy || working;
  const destination = project.research_destination;
  const suggested = project.latest_proposal?.public_question;
  const revision = project.draft.revision;
  const outboundQuestion = question.trim();
  const fingerprint = JSON.stringify([revision, destination, outboundQuestion]);
  const confirmed = confirmation === fingerprint;
  const selectedId = selected?.id;
  const observing = !!selected && observationalStatuses.has(selected.status);

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.researchIndex(project.id, controller.signal).then(
      (result) => { if (!controller.signal.aborted) { setRows((current) => [...current, ...result.filter((row) => !current.some((entry) => entry.id === row.id))]); setObservationError(""); } },
      (failure: unknown) => { if (!controller.signal.aborted) setObservationError(diagnosisError(failure)); },
    );
    return () => controller.abort();
  }, [project.id, refresh]);

  useEffect(() => {
    if (!selectedId || !observing || working) return;
    const controller = new AbortController();
    let timer: number;
    async function observe() {
      try {
        const result = await diagnosisApi.research(project.id, selectedId!, controller.signal);
        if (controller.signal.aborted) return;
        setSelected(result);
        setObservationError("");
        if (observationalStatuses.has(result.status)) timer = window.setTimeout(() => void observe(), 2_000);
      } catch (failure) {
        if (controller.signal.aborted) return;
        setObservationError(diagnosisError(failure));
        timer = window.setTimeout(() => void observe(), 5_000);
      }
    }
    timer = window.setTimeout(() => void observe(), 2_000);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [project.id, observing, selectedId, working]);

  async function act(task: () => Promise<Research>) {
    if (locked.current) return;
    locked.current = true;
    setWorking(true);
    setError("");
    setObservationError("");
    try {
      const result = await task();
      setSelected(result);
      setRows((current) => [result, ...current.filter((row) => row.id !== result.id)]);
    } catch (failure) {
      setError(diagnosisError(failure));
    } finally {
      locked.current = false;
      setWorking(false);
    }
  }

  async function submit(intent: ResearchIntent) {
    await act(async () => {
      try {
        const result = await diagnosisApi.submitResearch(project.id, intent);
        setPendingIntent(null);
        setConfirmation("");
        return result;
      } catch (failure) {
        if (!(failure instanceof DiagnosisRequestError) || failure.status >= 500) setPendingIntent(intent);
        else setPendingIntent(null);
        throw failure;
      }
    });
  }

  return <section className="fd-card" aria-labelledby="fd-research-title" id="fd-public">
    <div className="fd-section-head"><h2 id="fd-research-title">公开研究</h2></div>
    {!destination && <p className="fd-muted">隔离研究服务未配置。仍可编辑和保存工作稿。</p>}
    {suggested && <div className="fd-context"><strong>建议核对的公开问题</strong><p className="fd-text">{suggested}</p>
      {destination && <button type="button" className="fd-secondary" disabled={outboundBlocked || !!pendingIntent}
        onClick={() => { setQuestion(suggested); setConfirmation(""); }}>使用建议的问题</button>}
    </div>}
    {destination && <form className="fd-form" onSubmit={(event) => {
      event.preventDefault();
      if (confirmed && outboundQuestion && !outboundBlocked && !pendingIntent) {
        void submit({ key: crypto.randomUUID(), revision, question: outboundQuestion, destination, confirmed: true });
      }
    }}>
      <label>准备公开研究问题<textarea value={question} rows={3} maxLength={4096} disabled={outboundBlocked || !!pendingIntent}
        onChange={(event) => { setQuestion(event.target.value); setConfirmation(""); }} /></label>
      <p className="fd-muted">仅发送下方公开请求。请移除其中的客户身份、项目材料和内部数据。</p>
      <section className="fd-outbound" aria-label="实际外发请求">
        <h3>实际外发请求</h3>
        <p><strong>{destination}</strong></p>
        <pre>{JSON.stringify(outbound(outboundQuestion), null, 2)}</pre>
      </section>
      <label className="fd-check"><input type="checkbox" checked={confirmed} disabled={outboundBlocked || !outboundQuestion || !!pendingIntent}
        onChange={(event) => setConfirmation(event.target.checked ? fingerprint : "")} />我已核对外发问题，确认发送</label>
      <div className="fd-actions"><button type="submit" disabled={outboundBlocked || !confirmed || !!pendingIntent}>提交公开研究</button></div>
    </form>}
    {error && <p role="alert" className="fd-error">{error}</p>}
    {pendingIntent && <div className="fd-context">
      <p>提交回执不完整。可用同一问题、关联修订和请求标识恢复。</p>
      <div className="fd-actions"><button type="button" className="fd-secondary" disabled={outboundBlocked || destination !== pendingIntent.destination}
        onClick={() => void submit(pendingIntent)}>恢复待确认的提交</button>
        <button type="button" className="fd-secondary" disabled={working}
          onClick={() => { setPendingIntent(null); setConfirmation(""); }}>清除待确认请求</button></div>
    </div>}
    {observationError && <div className="fd-error" role="alert"><p>研究记录读取失败。{observationError}</p>
      <button type="button" className="fd-secondary" disabled={working} onClick={() => {
        if (selectedId) void act(() => diagnosisApi.research(project.id, selectedId));
        else setRefresh((value) => value + 1);
      }}>重新读取研究</button></div>}
    {working && <p role="status">正在处理研究请求…</p>}
    {rows.length > 0 && <ul className="fd-research-list" aria-label="研究历史">
      {rows.map((row) => <li key={row.id}><button type="button" className="fd-plain" disabled={working}
        onClick={() => void act(() => diagnosisApi.research(project.id, row.id))}>{row.question}</button>
        <span>{statusLabels[row.id === selected?.id ? selected.status : row.status] ?? row.status}</span></li>)}
    </ul>}
    {selected && <ResearchResult key={selected.id} result={selected} revision={revision} disabled={busy || working} append={append}
      onRetry={() => void act(() => diagnosisApi.retryResearch(project.id, selected.id))}
      retryAllowed={!!destination && destination === selected.destination && selected.connection === "ready"} />}
  </section>;
}

function ResearchResult({ result, revision, disabled, retryAllowed, onRetry, append }: {
  result: Research; revision: string; disabled: boolean; retryAllowed: boolean; onRetry: () => void; append: (text: string) => void;
}) {
  const [applicability, setApplicability] = useState("");
  const report = result.findings?.report;
  return <article className="fd-research-result" aria-label="公开研究结果">
    <h3>{statusLabels[result.status] ?? result.status}</h3>
    <p className="fd-text">{result.question}</p>
    <p className="fd-muted">关联已保存的{result.revision === revision ? "当前工作稿" : "旧版工作稿"} · {result.destination}</p>
    {result.run_id && <details className="fd-disclosure"><summary>运行标识</summary>
      <p>{result.run_id} · 稿件修订 {result.revision}</p></details>}
    {connectionLabels[result.connection] && <p className="fd-muted">{connectionLabels[result.connection]}</p>}
    {result.status === "uncertain" && <button type="button" className="fd-secondary" disabled={disabled || !retryAllowed}
      onClick={onRetry}>按原问题安全恢复</button>}
    {report && <>
      {report.findings.map((finding) => <div className="fd-proposal-field" key={finding.finding_id}>
        <h4>发现 {finding.finding_id}</h4><p className="fd-text">{finding.statement}</p>
        <details className="fd-disclosure"><summary>公开来源与引文</summary><ul className="fd-list">
          {finding.references.map((reference, index) => {
            const url = safeHttpUrl(reference.source_url);
            return <li key={`${reference.evidence_id}:${index}`}>
              {url ? <a href={url} rel="noreferrer" target="_blank">{reference.source_url}</a> : <span>{reference.source_url}</span>}
              <blockquote className="fd-quote">{reference.excerpt}</blockquote>
            </li>;
          })}</ul></details>
        <button type="button" className="fd-plain" disabled={disabled} onClick={() => append([
          `公开研究发现 ${finding.finding_id}（运行 ${result.run_id ?? report.run_id}，关联稿修订 ${result.revision}）`, finding.statement,
          ...finding.references.map((reference) => `${reference.source_url}\n${reference.excerpt}`),
        ].join("\n"))}>将此发现与引文加入工作稿</button>
      </div>)}
      <ul className="fd-list">{[...report.dispositions.flatMap((item) => item.reason ? [item.reason] : []),
        ...report.reported_contradictions, ...report.limitations].map((text, index) => <li key={index}>{text}</li>)}</ul>
      <label>本项目适用性<textarea value={applicability} rows={3} disabled={disabled} onChange={(event) => setApplicability(event.target.value)}
        placeholder="记录哪些发现可借鉴、哪些仍需回到现场验证。" /></label>
      <button type="button" className="fd-secondary" disabled={disabled || !applicability.trim()}
        onClick={() => append(`公开研究适用性（运行 ${result.run_id ?? report.run_id}，关联稿修订 ${result.revision}）\n${applicability}`)}>将适用性加入工作稿</button>
    </>}
  </article>;
}
