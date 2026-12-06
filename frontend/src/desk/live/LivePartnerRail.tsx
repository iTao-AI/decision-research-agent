import { useEffect, useRef, useState } from 'react';
import { IconClose, IconSparkles } from '../icons';
import { diagnosisApi, diagnosisError, type Source } from '../../fieldwork/diagnosisClient';
import { SourceContent } from '../../fieldwork/diagnosisEvidence';
import { activeDiagnosis, runErrors, runStatus } from '../../fieldwork/diagnosisProposals';
import { DiagnosisResearch } from '../../fieldwork/diagnosisResearch';
import { suggestDiagnosticQuestions } from './liveProactive';
import type { Citation, DiagnosisProject, Proposal, Run, RunIntent } from './liveTypes';

export type LiveRightTab = 'partner' | 'spotlight' | 'research';

interface LivePartnerRailProps {
  project: DiagnosisProject;
  activeTab: LiveRightTab;
  hidden: boolean;
  questionInput: string;
  busy: boolean;
  draftDirty: boolean;
  activeRun: Run | undefined;
  pendingIntent: RunIntent | null;
  discoveryPending: boolean;
  citation: Citation | null;
  onChangeTab: (tab: LiveRightTab) => void;
  onClose: () => void;
  onChangeQuestion: (question: string) => void;
  onStartRun: () => void;
  onRecoverRun: () => void;
  onClearRun: () => void;
  onCancelRun: (runId: string) => void;
  onInspectCitation: (citation: Citation) => void;
  onAdoptProposal: (proposal: Proposal) => void;
  onAdoptResearchText: (text: string) => void;
}

function LiveSource({ project, citation, onRead }: {
  project: DiagnosisProject;
  citation: Citation;
  onRead: (citation: Citation) => void;
}) {
  const { material_id, anchor } = citation;
  const material = project.materials.find((item) => item.id === material_id);
  const [source, setSource] = useState<Source | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.source(project.id, { material_id, anchor }, controller.signal).then(
      (value) => {
        if (controller.signal.aborted) return;
        if (value.material_id !== material_id || value.anchor !== anchor) {
          setError('服务返回了不同的材料或锚点。请重新回读。');
          return;
        }
        setSource(value);
      },
      (failure: unknown) => { if (!controller.signal.aborted) setError(diagnosisError(failure)); },
    );
    return () => controller.abort();
  }, [project.id, material_id, anchor, attempt]);

  return <section className="dra-card dra-live-source" aria-label="原文回读">
    <strong>{material?.title ?? material_id}</strong>
    <span className="dra-tabular">
      锚点 {anchor}{material && ` · 第 ${material.version} 版`}{material && !material.active && ' · 已替换'}
    </span>
    {material && <>
      <span>{material.granted ? '已授权给当前诊断目的地' : '仅本地回读或未授权给当前目的地'}</span>
      <label className="dra-live-actions">原文锚点
        <select value={anchor} onChange={(event) => onRead({ material_id, anchor: event.target.value })}>
          {!material.anchors.includes(anchor) && <option value={anchor}>{anchor}</option>}
          {material.anchors.map((value) => <option key={value}>{value}</option>)}
        </select>
      </label>
    </>}
    {error ? <div role="alert"><p>{error}</p><button type="button" className="dra-btn"
      onClick={() => { setError(''); setAttempt((value) => value + 1); }}>重新回读</button></div>
      : source ? <SourceContent source={source} onRead={onRead} />
      : <p role="status">正在从本地服务回读原文锚点…</p>}
  </section>;
}

export function LivePartnerRail({
  project, activeTab, hidden, questionInput, busy, draftDirty, activeRun, pendingIntent, discoveryPending, citation, onChangeTab, onClose,
  onChangeQuestion, onStartRun, onRecoverRun, onClearRun, onCancelRun, onInspectCitation, onAdoptProposal, onAdoptResearchText,
}: LivePartnerRailProps) {
  const granted = project.materials.filter((material) => material.granted);
  const oldGranted = granted.filter((material) => !material.active).length;
  const latest = project.latest_proposal;
  const [researchVisited, setResearchVisited] = useState(false);
  const rail = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!hidden && window.matchMedia?.('(max-width: 900px)').matches) rail.current?.focus();
  }, [hidden]);

  return (
    <aside className="dra-right-rail" ref={rail} tabIndex={-1} aria-label="真实协研、原文聚光与公开研究抽屉" hidden={hidden}
      onKeyDown={(event) => { if (event.key === 'Escape') onClose(); }}>
      <div className="dra-rtabs">
        <div className="dra-live-actions">
          <button type="button" className={`dra-rtab-btn ${activeTab === 'partner' ? 'active' : ''}`}
            aria-pressed={activeTab === 'partner'} onClick={() => onChangeTab('partner')}>协研与运行</button>
          <button type="button" className={`dra-rtab-btn ${activeTab === 'spotlight' ? 'active' : ''}`}
            aria-pressed={activeTab === 'spotlight'} onClick={() => onChangeTab('spotlight')}>原文聚光</button>
          <button type="button" className={`dra-rtab-btn ${activeTab === 'research' ? 'active' : ''}`}
            aria-pressed={activeTab === 'research'} onClick={() => { setResearchVisited(true); onChangeTab('research'); }}>
            公开研究
          </button>
        </div>
        <button type="button" className="dra-icon-btn" onClick={onClose} title="收起抽屉"><IconClose size={15} /></button>
      </div>

      <div className="dra-rail-scroll">
        {activeTab === 'partner' && <>
          <div className="dra-card dra-card-desk dra-live-stack">
            <div className="dra-live-actions">
              <strong>业务诊断</strong>
              <span className="dra-tag dra-tag-indigo">{project.destination ? `${granted.length} 份已授权` : '离线模式'}</span>
            </div>
            {project.destination && <div className="dra-live-muted">
              <div>诊断目的地 <strong>{project.destination}</strong></div>
              {oldGranted > 0 && <div>含 {oldGranted} 份已授权旧版</div>}
              {project.draft.granted && <div>当前已保存稿获准{draftDirty && '，浏览器中的编辑仍未保存'}</div>}
            </div>}
            {project.destination && suggestDiagnosticQuestions(project).map((question) => (
              <button key={question} type="button" className="dra-btn dra-live-question" disabled={busy || !!pendingIntent}
                onClick={() => onChangeQuestion(question)}>{question}</button>
            ))}
            <textarea aria-label="诊断问题" rows={3} maxLength={4096} value={questionInput} disabled={busy || !!pendingIntent}
              onChange={(event) => onChangeQuestion(event.target.value)} placeholder="输入你希望模型结合已授权材料核查的问题…" />
            <button type="button" className="dra-btn dra-btn-indigo dra-btn-full"
              disabled={busy || !!activeRun || !!pendingIntent || discoveryPending || !project.destination || granted.length === 0 || !questionInput.trim()}
              onClick={onStartRun}><IconSparkles size={13} />开始诊断研判</button>
            {discoveryPending && <p className="dra-live-muted">业务脉络生成尚未结束或回执待确认。</p>}
            {pendingIntent && <div className="dra-card dra-card-amber dra-live-stack">
              <p>启动回执待确认。原问题与目的地已冻结。</p>
              <div className="dra-live-actions">
                <button type="button" className="dra-btn" disabled={busy || pendingIntent.destination !== project.destination}
                  onClick={onRecoverRun}>恢复上次提交</button>
                <button type="button" className="dra-btn" disabled={busy} onClick={onClearRun}>清除待确认提交</button>
              </div>
            </div>}
          </div>

          {!!project.runs.length && <section className="dra-card dra-live-stack" aria-label="诊断运行记录">
            {project.runs.map((run) => <div key={run.id} className="dra-live-stack">
              <strong>{runStatus[run.status] ?? run.status}</strong>
              <span className="dra-live-muted">{run.id}</span>
              {run.question && <p>{run.question}</p>}
              {run.error && <p>{runErrors[run.error] ?? run.error}</p>}
              {activeDiagnosis.has(run.status) && <button type="button" className="dra-btn" disabled={busy}
                onClick={() => onCancelRun(run.id)}>取消运行</button>}
            </div>)}
          </section>}

          {latest ? <section className="dra-card dra-live-stack" aria-label="最新结构化建议">
            <div className="dra-live-actions">
              <strong>最新结构化建议</strong>
              <button type="button" className="dra-btn" disabled={busy} onClick={() => onAdoptProposal(latest)}>合入工作稿</button>
            </div>
            <p><strong>核心建议：</strong>{latest.recommendation}</p>
            <p><strong>依据分析：</strong>{latest.rationale}</p>
            {latest.alternatives && <p><strong>备选视角：</strong>{latest.alternatives}</p>}
            {latest.test && <p><strong>建议验证：</strong>{latest.test}</p>}
            <div className="dra-live-actions">
              {latest.citations.map((item, index) => <button key={`${item.material_id}:${item.anchor}:${index}`} type="button"
                className="dra-cite-pill" onClick={() => onInspectCitation(item)}>
                {project.materials.find((material) => material.id === item.material_id)?.title ?? item.material_id} · {item.anchor}
              </button>)}
            </div>
          </section> : <p className="dra-live-muted">尚无诊断建议。</p>}
        </>}

        {activeTab === 'spotlight' && (citation
          ? <LiveSource key={JSON.stringify([citation.material_id, citation.anchor])} project={project} citation={citation} onRead={onInspectCitation} />
          : <p className="dra-live-muted">选择左侧材料或建议中的引用，回读确切原文。</p>)}

        {researchVisited && <div hidden={activeTab !== 'research'} className="fd-shell dra-live-research">
          <DiagnosisResearch project={project} busy={busy} append={onAdoptResearchText} />
        </div>}
      </div>
    </aside>
  );
}
