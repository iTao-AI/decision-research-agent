import { useLayoutEffect, useMemo, useState } from 'react';
import { IconSparkles } from '../icons';
import type {
  BusinessHypothesis,
  DiscoveryCandidate,
  DiscoveryNode,
  DiscoveryViewSource,
  DiscoveryStatus,
  EvidenceLocator,
  WorldModel,
  WorldModelEnvelope,
} from './discoveryTypes';

interface LiveDiscoveryCanvasProps {
  projectTitle: string;
  destination: string | null;
  grantedCount: number;
  envelope: WorldModelEnvelope | null;
  synthesisRunning: boolean;
  diagnosisRunning: boolean;
  manualMergeNeeded: boolean;
  conflictNotice: string | null;
  staleCandidateNotice: string | null;
  busy?: boolean;
  envelopeUnavailable?: boolean;
  pendingSynthesis?: boolean;
  focusedNodeId?: string | null;
  focusedNodeSource?: DiscoveryViewSource;
  focusRequestVersion?: number;
  onRecoverSynthesis?: () => Promise<void>;
  onClearSynthesis?: () => void;
  onSynthesize: (customQuestion?: string) => Promise<void>;
  onCancelSynthesis: (runId: string) => Promise<void>;
  onConfirmCandidate: (options: {
    omitCandidateId?: boolean;
    reviewedManualEdits?: boolean;
    preserveManualInterviews?: boolean;
  }) => Promise<void>;
  onInspectEvidence: (loc: EvidenceLocator) => void;
  onJumpToInterview: () => void;
  onSendHypothesisToDiagnosis: (hypothesis: BusinessHypothesis) => void;
  onReloadEnvelope: () => Promise<void>;
}

const STATUS_META: Record<
  DiscoveryStatus,
  { label: string; tagClass: string; cardClass: string }
> = {
  verified: { label: '已核实', tagClass: 'dra-tag dra-tag-real', cardClass: 'dra-card' },
  bottleneck: { label: '核心瓶颈', tagClass: 'dra-tag dra-tag-amber', cardClass: 'dra-card dra-card-amber' },
  fog: { label: '业务迷雾', tagClass: 'dra-tag dra-tag-ink', cardClass: 'dra-node-fog' },
  hypothesis: { label: '待证假设', tagClass: 'dra-tag dra-tag-indigo', cardClass: 'dra-card dra-card-indigo' },
  compliance_locked: { label: '合规边界', tagClass: 'dra-tag dra-tag-real', cardClass: 'dra-card dra-card-sage' },
};

export function LiveDiscoveryCanvas({
  projectTitle,
  destination,
  grantedCount,
  envelope,
  synthesisRunning,
  diagnosisRunning,
  manualMergeNeeded,
  conflictNotice,
  staleCandidateNotice,
  busy = false,
  envelopeUnavailable = false,
  pendingSynthesis = false,
  focusedNodeId,
  focusedNodeSource,
  focusRequestVersion,
  onRecoverSynthesis,
  onClearSynthesis,
  onSynthesize,
  onCancelSynthesis,
  onConfirmCandidate,
  onInspectEvidence,
  onJumpToInterview,
  onSendHypothesisToDiagnosis,
  onReloadEnvelope,
}: LiveDiscoveryCanvasProps) {
  const [viewSource, setViewSource] = useState<DiscoveryViewSource | 'auto'>(focusedNodeSource ?? 'auto');
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(focusedNodeId ?? null);
  const [customPrompt, setCustomPrompt] = useState('');
  const [showPromptBox, setShowPromptBox] = useState(false);

  useLayoutEffect(() => {
    if (!focusedNodeId) return;
    if (focusedNodeSource) setViewSource(focusedNodeSource);
    setSelectedNodeId(focusedNodeId);
  }, [focusedNodeId, focusedNodeSource, focusRequestVersion]);

  const confirmed = envelope?.confirmed ?? null;
  const candidate: DiscoveryCandidate | null = envelope?.candidate ?? null;
  const activeRun = envelope?.runs.find((r) => r.status === 'running') ?? null;

  const alreadyConfirmed = Boolean(candidate && confirmed?.candidate_run_id === candidate.run_id);
  const candidateChanged = Boolean(candidate && (candidate.stale || candidate.materials_changed ||
    candidate.authorization_changed || staleCandidateNotice));
  const showingCandidate = Boolean(candidate && (
    !confirmed || viewSource === 'candidate' ||
    (viewSource === 'auto' && !alreadyConfirmed && !candidateChanged)
  ));

  const activeModel: WorldModel | null = showingCandidate
    ? candidate?.world_model ?? null
    : confirmed?.world_model ?? null;

  const sortedNodes = useMemo(
    () => [...(activeModel?.nodes ?? [])].sort((a, b) => a.order - b.order),
    [activeModel?.nodes]
  );

  const selectedNode: DiscoveryNode | null =
    sortedNodes.find((n) => n.id === selectedNodeId) ??
    sortedNodes.find((n) => n.status === 'fog' || n.status === 'bottleneck') ??
    sortedNodes[0] ??
    null;

  const entityMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const ent of activeModel?.entities ?? []) {
      map.set(ent.id, `${ent.name} (${ent.kind})`);
    }
    return map;
  }, [activeModel?.entities]);

  const statusChangeMap = useMemo(() => {
    const map = new Map<string, { from: DiscoveryStatus; to: DiscoveryStatus }>();
    for (const sc of candidate?.diff.status_changes ?? []) {
      map.set(sc.node_id, { from: sc.from, to: sc.to });
    }
    return map;
  }, [candidate?.diff.status_changes]);

  const canSynthesize = Boolean(destination) && grantedCount > 0 && !busy &&
    !envelopeUnavailable && !pendingSynthesis && !synthesisRunning && !diagnosisRunning;
  const canConfirm = !busy && !pendingSynthesis && !envelopeUnavailable && !synthesisRunning && !diagnosisRunning;
  const reviewRequired = Boolean(confirmed?.has_manual_edits && candidateChanged) || manualMergeNeeded;
  const showReview = Boolean(!alreadyConfirmed && reviewRequired && confirmed && candidate);
  const outgoingEdges = selectedNode
    ? activeModel?.edges.filter((edge) => edge.from_node_id === selectedNode.id) ?? []
    : [];
  const latestRun = envelope?.runs[0];

  const citationButtons = (citations: EvidenceLocator[]) => citations.map((citation, index) => (
    <button
      key={`${citation.material_id}-${citation.anchor}-${index}`}
      type="button"
      className="dra-cite-pill"
      title={citation.material_id}
      onClick={() => onInspectEvidence(citation)}
    >
      出处 · {citation.anchor}
    </button>
  ));

  return (
    <div className="dra-container">
      {/* 409 Conflict / Stale / Manual Merge Banners */}
      {conflictNotice && (
        <div role="alert" className="dra-card dra-card-amber" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span style={{ fontSize: 12.5, color: 'var(--dra-amber)' }}>{conflictNotice}</span>
          <button type="button" className="dra-btn" disabled={busy} onClick={onReloadEnvelope}>
            回读服务端最新修订
          </button>
        </div>
      )}

      {envelopeUnavailable && !conflictNotice && (
        <div role="alert" className="dra-card dra-card-amber">
          当前无法核对最新脉络修订。
          <button type="button" className="dra-btn" disabled={busy} onClick={onReloadEnvelope}>
            回读服务端最新修订
          </button>
        </div>
      )}

      {pendingSynthesis && (
        <div role="status" className="dra-card dra-card-amber" style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <span>上一轮生成的回执待确认。</span>
          {onRecoverSynthesis && (
            <button type="button" className="dra-btn dra-btn-indigo" disabled={busy} onClick={onRecoverSynthesis}>
              恢复原生成回执
            </button>
          )}
          {onClearSynthesis && (
            <button type="button" className="dra-btn" disabled={busy} onClick={onClearSynthesis}>
              清除待重取回执
            </button>
          )}
        </div>
      )}

      {candidateChanged && !alreadyConfirmed && (
        <div role="alert" className="dra-card dra-card-amber" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--dra-amber)' }}>
            {staleCandidateNotice || '生成时的确认修订、材料或授权已变化。请对照原文后决定如何保存。'}
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="dra-btn dra-btn-indigo" disabled={!canSynthesize} onClick={() => onSynthesize(customPrompt.trim() || undefined)}>
              基于最新授权材料重新生成
            </button>
            {showingCandidate && !showReview && (
              <button type="button" className="dra-btn" disabled={!canConfirm}
                onClick={() => onConfirmCandidate({ omitCandidateId: true, preserveManualInterviews: true })}>
                已人工核对证据，独立保存所选脉络
              </button>
            )}
          </div>
        </div>
      )}

      {showReview && confirmed && candidate && (
        <div role="alert" className="dra-card dra-card-indigo" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--dra-indigo)' }}>
            {manualMergeNeeded
              ? '需要人工核对合稿（409 discovery_manual_review_required）'
              : '当前确认版含有人工修订，请对照候选及原文。'}
          </div>
          <div className="dra-grid-2">
            <div className="dra-card dra-card-desk" style={{ padding: 12 }}>
              <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginBottom: 4 }}>
                当前确认版（第 {confirmed.revision} 版 · 含人工修改）
              </div>
              <div style={{ fontSize: 12.5, fontWeight: 600 }}>{confirmed.world_model.suggested_title}</div>
              <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                {confirmed.world_model.summary}
              </p>
              <div style={{ fontSize: 11, color: 'var(--dra-sage)', marginTop: 6 }}>
                已完成访谈组：{confirmed.interview_kit.groups.filter((g) => g.completed).length} / {confirmed.interview_kit.groups.length}
              </div>
              <ul style={{ paddingLeft: 16, marginBottom: 0, fontSize: 12 }}>
                {confirmed.interview_kit.groups.map((group) => (
                  <li key={group.id}>{group.stakeholder_role} · {group.completed ? '已访谈' : '待访谈'}{group.linked_transcript_material_id ? ' · 有关联转写' : ''}</li>
                ))}
              </ul>
            </div>
            <div className="dra-card" style={{ padding: 12, borderColor: 'rgba(59, 91, 138, 0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--dra-indigo)', marginBottom: 4 }}>
                新生成候选（节点状态变化 {candidate.diff.status_changes.length} 处）
              </div>
              <div style={{ fontSize: 12.5, fontWeight: 600 }}>{candidate.world_model.suggested_title}</div>
              <p style={{ margin: '4px 0 0', fontSize: 12, lineHeight: 1.55 }}>{candidate.world_model.summary}</p>
              <ul style={{ paddingLeft: 16, marginBottom: 0, fontSize: 12 }}>
                {candidate.interview_kit.groups.map((group) => <li key={group.id}>{group.stakeholder_role}</li>)}
              </ul>
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, flexWrap: 'wrap' }}>
            {showingCandidate && (
              <button
                type="button"
                className="dra-btn dra-btn-indigo"
                disabled={!canConfirm}
                onClick={() => onConfirmCandidate({
                  reviewedManualEdits: true, preserveManualInterviews: true,
                  omitCandidateId: candidateChanged || undefined,
                })}
              >
                {candidateChanged
                  ? '已人工核对证据，独立保存新脉络并保留访谈进度'
                  : '采用新脉络并保留我已完成的访谈与转写关联（确认合稿）'}
              </button>
            )}
          </div>
        </div>
      )}

      {/* Candidate Evolution Banner */}
      {candidate && (
        <section className="dra-card dra-card-indigo" aria-label="业务脉络候选与演进" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--dra-indigo)' }}>
                {alreadyConfirmed ? '已采纳的候选记录' : '待核对的业务脉络候选'}
              </span>
              {candidate.diff.status_changes.map((sc) => (
                <span key={sc.node_id} className="dra-tag dra-tag-real">
                  {sc.node_id}: {STATUS_META[sc.from]?.label ?? sc.from} → {STATUS_META[sc.to]?.label ?? sc.to}
                </span>
              ))}
              {candidate.diff.added_node_ids.length > 0 && (
                <span className="dra-tag dra-tag-indigo">
                  新增 {candidate.diff.added_node_ids.length} 个环节
                </span>
              )}
              {candidate.diff.removed_node_ids.length > 0 && (
                <span className="dra-tag dra-tag-amber">
                  移除：{candidate.diff.removed_node_ids.join('、')}
                </span>
              )}
              {!alreadyConfirmed && candidateChanged && (
                <span className="dra-tag dra-tag-amber">
                  {[
                    candidate.stale ? '确认修订已变化' : '',
                    candidate.materials_changed ? '材料版本已变化' : '',
                    candidate.authorization_changed ? '授权已变化' : '',
                  ].filter(Boolean).join(' · ') || '候选须重新核对'}
                </span>
              )}
            </div>

            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {confirmed && (
                <div className="dra-seg">
                  <button
                    type="button"
                    className={`dra-seg-btn ${!showingCandidate ? 'active' : ''}`}
                    aria-pressed={!showingCandidate}
                    onClick={() => setViewSource('confirmed')}
                  >
                    已确认 v{confirmed.revision}
                  </button>
                  <button
                    type="button"
                    className={`dra-seg-btn ${showingCandidate ? 'active-indigo' : ''}`}
                    aria-pressed={showingCandidate}
                    onClick={() => setViewSource('candidate')}
                  >
                    最新候选
                  </button>
                </div>
              )}
              {showingCandidate && !alreadyConfirmed && !candidateChanged && !showReview && (
                <button type="button" className="dra-btn dra-btn-indigo" disabled={!canConfirm}
                  onClick={() => onConfirmCandidate({ preserveManualInterviews: true })}>
                  确认并保存为正式脉络
                </button>
              )}
            </div>
          </div>

          {candidate.omitted.length > 0 && (
            <div style={{ fontSize: 11.5, color: 'var(--dra-muted)' }}>
              本轮未读范围：
              {candidate.omitted.map((entry) => {
                const title = entry.title ?? entry.material_id ?? '此前生成的上下文';
                switch (entry.reason) {
                  case 'not_authorized': return `${title}（未授权）`;
                  case 'selection_limit': return `${title}（超出本轮选材上限）`;
                  case 'prior_context_not_authorized': return `${title}（授权已变化）`;
                  case 'rows_summarized': return `${title}（已汇总，另有 ${entry.count ?? 0} 行未逐行查读）`;
                  default: return `${title}（有内容未查读${entry.count ? `，共 ${entry.count} 处` : ''}）`;
                }
              }).join('；')}
            </div>
          )}
        </section>
      )}

      {/* Main Discovery Paper */}
      <article className="dra-paper" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <div className="dra-divider-head">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="dra-section-label">真实业务脉络 · 迷雾与可检验假设</span>
              {showingCandidate ? (
                <span className="dra-tag dra-tag-indigo">
                  {alreadyConfirmed ? '已采纳候选记录' : `候选预览 · 基于第 ${candidate?.base_revision} 版`}
                </span>
              ) : confirmed ? (
                <span className="dra-tag dra-tag-real dra-tabular">
                  已确认第 {confirmed.revision} 版
                  {confirmed.has_manual_edits ? ' · 含人工修订' : ''}
                </span>
              ) : (
                <span className="dra-tag dra-tag-mock">尚未保存确认脉络</span>
              )}
            </div>
            <h1 className="dra-h1">
              {activeModel?.suggested_title ?? projectTitle}
            </h1>
            {activeModel?.summary && (
              <p style={{ margin: '6px 0 0', fontSize: 13.5, color: 'var(--dra-muted)', lineHeight: 1.65 }}>
                {activeModel.summary}
              </p>
            )}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {activeRun ? (
              <>
                <span className="dra-tag dra-tag-indigo">
                  <span className="dra-pulse" />
                  正在构建业务脉络…
                </span>
                <button type="button" className="dra-btn" disabled={busy} onClick={() => onCancelSynthesis(activeRun.id)}>
                  取消生成
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="dra-btn"
                  onClick={() => setShowPromptBox((v) => !v)}
                >
                  {showPromptBox ? '收起聚焦问题' : '指定聚焦问题'}
                </button>
                <button
                  type="button"
                  className="dra-btn dra-btn-indigo"
                  disabled={!canSynthesize}
                  title={
                    diagnosisRunning
                      ? '当前有活动机会诊断运行，结束后可生成脉络'
                      : !destination
                        ? '本机当前没有可用的生成服务'
                        : grantedCount === 0
                        ? '请先在左侧授权至少 1 份材料'
                        : undefined
                  }
                  onClick={() => onSynthesize(customPrompt.trim() || undefined)}
                >
                  <IconSparkles size={13} />
                  <span>{confirmed || candidate ? '重新生成脉络（结合补件）' : '生成业务脉络与访谈准备'}</span>
                </button>
              </>
            )}
          </div>
        </div>

        {showPromptBox && (
          <div className="dra-card dra-card-desk" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input
              type="text"
              aria-label="本轮聚焦问题"
              maxLength={4096}
              disabled={busy || pendingSynthesis}
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              placeholder="可选：告诉 AI 这一轮最想聚焦哪一段业务流程或异常例外（留空则使用默认业务发现提示）"
              style={{ flex: 1, minWidth: 220, fontSize: 12.5, padding: '7px 10px', borderRadius: 8, border: '1px solid var(--dra-border)', background: '#fff' }}
            />
          </div>
        )}

        {latestRun && !activeRun && ['failed', 'cancelled', 'interrupted'].includes(latestRun.status) && (
          <div role="status" className="dra-card dra-card-amber">
            上一轮生成{latestRun.status === 'failed' ? '失败' : latestRun.status === 'cancelled' ? '已取消' : '已中断'}
            {latestRun.error && `（${latestRun.error}）`}
          </div>
        )}

        {/* Empty State */}
        {!activeModel ? (
          <div className="dra-card dra-card-desk" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ fontSize: 14, fontWeight: 600 }}>尚未生成本项目的业务脉络</div>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--dra-muted)', lineHeight: 1.65 }}>
              {!destination
                ? '当前本机未配置生成服务，可继续收件和查阅原文。'
                : grantedCount === 0
                ? '请在左侧证据箱中勾选至少 1 份允许诊断模型读取的材料版本，然后点击右上角「生成业务脉络与访谈准备」。'
                : `当前已有 ${grantedCount} 份已授权材料，点击右上角「生成业务脉络与访谈准备」即可基于真实出处提炼流程环节、业务迷雾、可检验假设与分角色访谈提纲。`}
            </p>
          </div>
        ) : (
          <>
            {/* Adaptive Process Nodes Grid (works for 2 nodes or 20 nodes!) */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))', gap: 12 }}>
              {sortedNodes.map((n) => {
                const meta = STATUS_META[n.status] ?? STATUS_META.hypothesis;
                const isSel = selectedNode?.id === n.id;
                const changed = showingCandidate ? statusChangeMap.get(n.id) : undefined;
                return (
                  <button
                    key={n.id}
                    type="button"
                    id={`discovery-node-${n.id}`}
                    onClick={() => setSelectedNodeId(n.id)}
                    aria-pressed={isSel}
                    className={`dra-node-btn ${meta.cardClass} ${isSel ? 'dra-node-selected' : ''}`}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                      <span style={{ fontSize: 10.5, fontFamily: 'var(--dra-mono)', color: 'var(--dra-light)' }}>
                        STEP {String(n.order).padStart(2, '0')}
                      </span>
                      <span className={meta.tagClass}>{meta.label}</span>
                    </div>

                    <div>
                      <div style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--dra-ink)' }}>{n.title}</div>
                      <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>
                        {n.owner ?? '责任人待核实'}
                      </div>
                    </div>

                    {changed && (
                      <div className="dra-tag dra-tag-real" style={{ alignSelf: 'flex-start' }}>
                        {STATUS_META[changed.from]?.label ?? changed.from} → {STATUS_META[changed.to]?.label ?? changed.to}
                      </div>
                    )}

                    {n.metric_summary && (
                      <div className="dra-tabular" style={{ fontSize: 11.5, color: 'var(--dra-amber)', fontWeight: 500 }}>
                        {n.metric_summary}
                      </div>
                    )}

                    {n.unknowns.length > 0 && (
                      <div style={{ fontSize: 11, color: 'var(--dra-muted)' }}>
                        含 {n.unknowns.length} 项待核未知
                      </div>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Selected Node Detail + Unknowns + Outgoing Edges + Evidence */}
            {selectedNode && (
              <div className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <div style={{ fontSize: 14, fontWeight: 600 }}>
                    环节 {selectedNode.order} · {selectedNode.title}
                  </div>
                  <span className={STATUS_META[selectedNode.status]?.tagClass ?? 'dra-tag'}>
                    {STATUS_META[selectedNode.status]?.label ?? selectedNode.status}
                  </span>
                </div>

                {selectedNode.system_ids.length > 0 && (
                  <div style={{ fontSize: 12, color: 'var(--dra-muted)' }}>
                    关联实体/系统：{selectedNode.system_ids.map((id) => entityMap.get(id) ?? id).join('、')}
                  </div>
                )}

                {selectedNode.unknowns.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <div style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--dra-amber)' }}>
                      待核实未知（点击右侧转入访谈准备）
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, lineHeight: 1.6 }}>
                      {selectedNode.unknowns.map((u, i) => (
                        <li key={i}>{u}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {outgoingEdges.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
                    <span style={{ color: 'var(--dra-muted)' }}>下游流转</span>
                    {outgoingEdges.map((edge, index) => (
                      <div key={`${edge.to_node_id}-${index}`} style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
                        <span>→ {sortedNodes.find((node) => node.id === edge.to_node_id)?.title ?? edge.to_node_id} · {edge.label}</span>
                        <span className={STATUS_META[edge.status].tagClass}>{STATUS_META[edge.status].label}</span>
                        {edge.friction_note && <span>{edge.friction_note}</span>}
                        {citationButtons(edge.citations)}
                      </div>
                    ))}
                  </div>
                )}

                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingTop: 8, borderTop: '1px solid var(--dra-border-subtle)' }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {selectedNode.citations.length > 0 ? (
                      selectedNode.citations.map((c, idx) => (
                        <button
                          key={`${c.material_id}-${c.anchor}-${idx}`}
                          type="button"
                          className="dra-cite-pill"
                          onClick={() => onInspectEvidence(c)}
                        >
                          回读出处 · {c.anchor}
                        </button>
                      ))
                    ) : (
                      <span style={{ fontSize: 11.5, color: 'var(--dra-light)' }}>当前环节尚无直接证据锚点（迷雾/假设）</span>
                    )}
                  </div>

                  {selectedNode.unknowns.length > 0 && (
                    <button
                      type="button"
                      onClick={onJumpToInterview}
                      style={{ border: 'none', background: 'transparent', color: 'var(--dra-indigo)', fontSize: 12, fontWeight: 600, cursor: 'pointer', padding: 0 }}
                    >
                      去访谈准备解开此迷雾 →
                    </button>
                  )}
                </div>
              </div>
            )}

            {activeModel.entities.length > 0 && (
              <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <span className="dra-section-label">业务角色、系统与规则</span>
                {activeModel.entities.map((entity) => (
                  <div key={entity.id} className="dra-card" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', fontSize: 12.5 }}>
                    <strong>{entity.name}</strong>
                    <span className={STATUS_META[entity.status].tagClass}>{STATUS_META[entity.status].label}</span>
                    <span>{entity.summary}</span>
                    {citationButtons(entity.citations)}
                  </div>
                ))}
              </section>
            )}

            {/* Falsifiable Hypotheses (Bridges B Discovery directly into A Opportunity Diagnosis!) */}
            {activeModel.hypotheses.length > 0 && (
              <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <span className="dra-section-label">可检验假设与证伪检查（可直接带入机会诊断）</span>
                {activeModel.hypotheses.map((h) => (
                  <div key={h.id} className="dra-card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div style={{ fontSize: 13.5, fontWeight: 600, lineHeight: 1.5 }}>{h.statement}</div>
                    <div style={{ fontSize: 12.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                      <strong style={{ color: 'var(--dra-ink)' }}>证伪检查：</strong>
                      {h.disconfirming_check}
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                        {h.citations.map((c, idx) => (
                          <button
                            key={`${c.material_id}-${c.anchor}-${idx}`}
                            type="button"
                            className="dra-cite-pill"
                            onClick={() => onInspectEvidence(c)}
                          >
                            出处 · {c.anchor}
                          </button>
                        ))}
                      </div>
                      <button
                        type="button"
                        className="dra-btn dra-btn-soft-indigo"
                        style={{ padding: '4px 10px', fontSize: 11.5 }}
                        onClick={() => onSendHypothesisToDiagnosis(h)}
                      >
                        带入机会诊断核查 →
                      </button>
                    </div>
                  </div>
                ))}
              </section>
            )}
          </>
        )}
      </article>
    </div>
  );
}
