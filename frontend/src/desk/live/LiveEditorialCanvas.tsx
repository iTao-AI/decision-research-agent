import { useState } from 'react';
import { IconCopy, IconSparkles } from '../icons';
import { omissionLabels } from '../../fieldwork/diagnosisProposals';
import { deriveProactiveNudge, getPreviousProposal } from './liveProactive';
import type {
  Citation,
  DiagnosisProject,
  DraftConflictState,
  DraftSummary,
  Proposal,
} from './liveTypes';

interface LiveEditorialCanvasProps {
  project: DiagnosisProject;
  draftText: string;
  draftDirty: boolean;
  savingDraft: boolean;
  busy: boolean;
  conflict: DraftConflictState | null;
  draftHistory: DraftSummary[] | null;
  onChangeDraftText: (text: string) => void;
  onSaveDraft: () => Promise<void>;
  onResolveConflictKeepMine: () => Promise<void>;
  onResolveConflictUseServer: () => void;
  onToggleDraftGrant: (allowed: boolean) => Promise<void>;
  onLoadDraftHistory: () => Promise<void>;
  onRestoreDraftRevision: (revision: string) => Promise<void>;
  onAdoptProposal: (proposal: Proposal) => void;
  onInspectCitation: (citation: Citation) => void;
  onPrepareSuggestedQuestion: (question: string) => void;
  onCopyDraft: () => void;
}

export function LiveEditorialCanvas({
  project,
  draftText,
  draftDirty,
  savingDraft,
  busy,
  conflict,
  draftHistory,
  onChangeDraftText,
  onSaveDraft,
  onResolveConflictKeepMine,
  onResolveConflictUseServer,
  onToggleDraftGrant,
  onLoadDraftHistory,
  onRestoreDraftRevision,
  onAdoptProposal,
  onInspectCitation,
  onPrepareSuggestedQuestion,
  onCopyDraft,
}: LiveEditorialCanvasProps) {
  const [showHistory, setShowHistory] = useState(false);
  const [showDiffCard, setShowDiffCard] = useState(true);

  const nudge = deriveProactiveNudge(project);
  const latest = project.latest_proposal;
  const previous = getPreviousProposal(project);

  const handleToggleHistory = async () => {
    const next = !showHistory;
    setShowHistory(next);
    if (next) {
      await onLoadDraftHistory();
    }
  };

  return (
    <div className="dra-container">
      {/* Proactive Context Whisper derived from real Project state */}
      <div
          className={`dra-card ${nudge.tone === 'amber' ? 'dra-card-amber' : nudge.tone === 'sage' ? 'dra-card-sage' : 'dra-card-indigo'}`}
          style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, fontWeight: 600 }}>
              <IconSparkles size={14} />
              <span>{nudge.title}</span>
            </div>
            <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
              {nudge.detail}
            </p>
          </div>
          {nudge.actionLabel && nudge.question && (
            <button
              type="button"
              className="dra-btn dra-btn-indigo"
              disabled={busy} onClick={() => onPrepareSuggestedQuestion(nudge.question ?? '')}
            >
              {nudge.actionLabel}
            </button>
          )}
      </div>

      {/* Live Thesis Evolution Card (When 2+ proposals exist or latest proposal has change_notes) */}
      {latest && showDiffCard && (previous || latest.change_notes) && (
        <section className="dra-card dra-card-indigo" aria-label={previous ? "判断演进对照" : "最新研判说明"} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--dra-indigo)' }}>
                {previous ? '研判演进对照（最新建议与关联上轮判断）' : '最新研判变化说明'}
              </span>
              {latest.draft_revision != null && (
                <span className="dra-tag dra-tag-real dra-live-revision">
                  稿件修订 {latest.draft_revision} · {latest.draft_in_model_context ? '人稿已纳入上下文' : '人稿未送入模型'}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setShowDiffCard(false)}
              style={{ border: 'none', background: 'transparent', color: 'var(--dra-muted)', fontSize: 11.5, cursor: 'pointer' }}
            >
              暂时收起
            </button>
          </div>

          <div className={previous ? "dra-grid-2" : undefined}>
            {previous && (
              <div className="dra-card dra-card-desk" style={{ padding: 12 }}>
                <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginBottom: 4 }}>上一轮建议</div>
                <p style={{ margin: 0, fontSize: 12.5, color: 'var(--dra-muted)', lineHeight: 1.6 }}>
                  {previous.recommendation}
                </p>
              </div>
            )}
            <div className="dra-card" style={{ padding: 12, borderColor: 'rgba(59, 91, 138, 0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--dra-indigo)', marginBottom: 4 }}>最新建议</div>
              <p style={{ margin: 0, fontSize: 12.5, fontWeight: 500, lineHeight: 1.6 }}>
                {latest.recommendation}
              </p>
            </div>
          </div>

          {latest.change_notes && (
            <div style={{ fontSize: 12, color: 'var(--dra-ink)', lineHeight: 1.6 }}>
              <strong>变化归因：</strong>
              {latest.change_notes}
            </div>
          )}

          {latest.citations.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {latest.citations.map((c, idx) => (
                <button
                  key={`${c.material_id}-${c.anchor}-${idx}`}
                  type="button"
                  className="dra-cite-pill"
                  onClick={() => onInspectCitation(c)}
                >
                  {project.materials.find((material) => material.id === c.material_id)?.title ?? c.material_id} · {c.anchor}
                </button>
              ))}
            </div>
          )}

          {latest.omitted && latest.omitted.length > 0 && (
            <div style={{ fontSize: 11.5, color: 'var(--dra-amber)' }}>
              本轮未读或超限范围：{latest.omitted.map((item) => [item.title, omissionLabels[item.reason] ?? item.reason, item.count].filter(Boolean).join(' · ')).join('；')}
            </div>
          )}

          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="dra-btn dra-btn-indigo" disabled={busy} onClick={() => onAdoptProposal(latest)}>
              合入下方工作稿（保留我的修订）
            </button>
          </div>
        </section>
      )}

      {/* 409 Conflict Guard Banner (Never clobbers browser edits!) */}
      {conflict && (
        <section className="dra-card dra-card-amber" role="alert" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--dra-amber)' }}>
            保存冲突（HTTP 409）：服务端工作稿已更新至修订 {conflict.serverDraft.revision}，已为你保留当前浏览器编辑
          </div>
          <div className="dra-grid-2">
            <div className="dra-card" style={{ padding: 10 }}>
              <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginBottom: 4 }}>
                服务端最新修订 {conflict.serverDraft.revision}
              </div>
              <pre className="dra-pre" style={{ maxHeight: 110 }}>{conflict.serverDraft.text || '（空）'}</pre>
            </div>
            <div className="dra-card" style={{ padding: 10 }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--dra-indigo)', marginBottom: 4 }}>
                你当前浏览器中的编辑
              </div>
              <pre className="dra-pre" style={{ maxHeight: 110 }}>{draftText}</pre>
            </div>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="dra-btn" disabled={busy} onClick={onResolveConflictUseServer}>
              放弃本地编辑，采用服务端版本
            </button>
            <button type="button" className="dra-btn dra-btn-indigo" disabled={busy} onClick={onResolveConflictKeepMine}>
              以当前浏览器内容覆盖保存（基于修订 {conflict.serverDraft.revision}）
            </button>
          </div>
        </section>
      )}

      {/* Main Living Editorial Paper */}
      <article className="dra-paper" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        <div className="dra-divider-head">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="dra-section-label">人工工作稿</span>
              <span className="dra-tag dra-tag-real dra-tabular dra-live-revision">
                修订 {project.draft.revision}{draftDirty ? ' · 有未保存编辑' : ' · 已保存'}
              </span>
            </div>
            <h1 className="dra-h1">{project.title}</h1>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="dra-btn" onClick={handleToggleHistory}>
              {showHistory ? '收起旧稿' : '历史修订'}
            </button>
            <button type="button" className="dra-btn" onClick={onCopyDraft}>
              <IconCopy size={13} />
              <span>复制当前稿</span>
            </button>
            <button
              type="button"
              className="dra-btn dra-btn-ink"
              disabled={busy || !draftDirty || !!conflict}
              onClick={onSaveDraft}
            >
              {savingDraft ? '保存中…' : '保存工作稿'}
            </button>
          </div>
        </div>

        {/* Draft History Popover */}
        {showHistory && (
          <div className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600 }}>历史保存版本（点击可回读到编辑框）</div>
            {!draftHistory ? <p role="status">正在读取历史修订…</p> : draftHistory.length === 0 ? (
              <div style={{ fontSize: 12, color: 'var(--dra-muted)' }}>暂无更多历史修订</div>
            ) : (
              draftHistory.map((d) => (
                <button
                  key={d.revision}
                  type="button"
                  disabled={busy} onClick={() => onRestoreDraftRevision(d.revision)}
                  className="dra-card"
                  style={{ textAlign: 'left', padding: '8px 10px', cursor: 'pointer', fontSize: 12 }}
                >
                  <strong className="dra-tabular">修订 {d.revision}</strong> · {d.preview || '（空稿）'}
                </button>
              ))
            )}
          </div>
        )}

        {/* Editable Draft Surface */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <textarea
            aria-label="我的工作稿正文"
            rows={13}
            maxLength={24000}
            value={draftText}
            readOnly={savingDraft}
            onChange={(e) => onChangeDraftText(e.target.value)}
            placeholder="在这里写下你的核心判断、依据摘要、待核盲区与交接下一步；也可直接从右侧将 AI 建议合入此处后再手动修订保存……"
            style={{
              width: '100%',
              fontSize: 14.5,
              fontFamily: 'inherit',
              lineHeight: 1.8,
              color: 'var(--dra-ink)',
              background: 'transparent',
              border: '1px solid var(--dra-border-subtle)',
              borderRadius: 12,
              padding: 16,
              resize: 'vertical',
            }}
          />
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, fontSize: 11.5, color: 'var(--dra-muted)' }}>
            <span className="dra-tabular">{draftText.length} / 24,000 字符 · 正式业务承诺由操作者维护</span>

            <div className="dra-live-actions">
              {project.destination && (
                <button type="button" className="dra-btn"
                  disabled={busy || draftDirty || !project.draft.text.trim() || project.draft.granted}
                  onClick={() => onToggleDraftGrant(true)}>
                  {project.draft.granted ? '已授权当前保存稿' : `授权当前保存稿给 ${project.destination}`}
                </button>
              )}
              {(project.draft.grant_destination || project.draft.granted || project.draft.historical_grants) && (
                <button type="button" className="dra-btn" disabled={busy} onClick={() => onToggleDraftGrant(false)}>撤回各版工作稿授权</button>
              )}
            </div>
          </div>
        </div>
      </article>
    </div>
  );
}
