import { useEffect, useRef, useState } from 'react';
import { IconSparkles } from '../icons';
import type {
  DiscoveryViewSource,
  EvidenceLocator,
  InterviewGroup,
  InterviewKit,
  WorldModelEnvelope,
} from './discoveryTypes';
import { interviewRoleKey } from './liveDiscoveryReview';
import type { Material } from './liveTypes';

interface LiveInterviewCanvasProps {
  envelope: WorldModelEnvelope | null;
  textMaterials: Material[];
  canSynthesize: boolean;
  saving: boolean;
  busy?: boolean;
  onSaveInterviewKit: (kit: InterviewKit, revision: number) => Promise<boolean>;
  onDirtyChange?: (dirty: boolean) => void;
  onInspectEvidence: (loc: EvidenceLocator) => void;
  onJumpToNode: (nodeId: string, source: DiscoveryViewSource) => void;
  onResynthesizeFromTranscript: () => Promise<void>;
}

interface GroupEdits {
  role: string;
  completed?: boolean;
  transcript?: { before: string | null; after: string | null };
}

export function LiveInterviewCanvas({
  envelope,
  textMaterials,
  canSynthesize,
  saving,
  busy = false,
  onSaveInterviewKit,
  onDirtyChange,
  onInspectEvidence,
  onJumpToNode,
  onResynthesizeFromTranscript,
}: LiveInterviewCanvasProps) {
  const confirmed = envelope?.confirmed ?? null;
  const candidate = envelope?.candidate ?? null;

  const [preview, setPreview] = useState(false);
  const showingCandidate = Boolean(candidate && (!confirmed || preview));

  const [edits, setEdits] = useState<Record<string, GroupEdits>>({});
  const [localSaving, setLocalSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const inFlight = useRef(false);
  const locked = busy || saving || localSaving;

  const sourceGroups = confirmed?.interview_kit.groups ?? [];
  const sourceById = new Map(sourceGroups.map((group) => [group.id, group]));
  const patchFor = (group: InterviewGroup) => {
    const patch = Object.hasOwn(edits, group.id) ? edits[group.id] : undefined;
    return patch && interviewRoleKey(patch.role) === interviewRoleKey(group.stakeholder_role) ? patch : undefined;
  };
  const groups = sourceGroups.map((group) => {
    const patch = patchFor(group);
    return {
      ...group,
      completed: patch?.completed ?? group.completed,
      linked_transcript_material_id: patch?.transcript
        ? patch.transcript.after
        : group.linked_transcript_material_id,
    };
  });
  const displayedGroups = showingCandidate ? candidate?.interview_kit.groups ?? [] : groups;
  const displayedNodes = showingCandidate ? candidate?.world_model.nodes : confirmed?.world_model.nodes;
  const editable = Boolean(confirmed && !showingCandidate);
  const removed = Object.entries(edits).filter(([id]) => {
    const group = sourceById.get(id);
    return confirmed && (!group || !patchFor(group));
  });
  const removedIds = new Set(removed.map(([id]) => id));
  const conflictFor = (group: InterviewGroup) => {
    const source = sourceById.get(group.id);
    const patch = patchFor(group)?.transcript;
    return Boolean(
      source && patch && source.linked_transcript_material_id !== patch.before &&
      source.linked_transcript_material_id !== patch.after
    );
  };
  const dirty = removed.length > 0 || groups.some((group, index) =>
    group.completed !== sourceGroups[index].completed ||
    group.linked_transcript_material_id !== sourceGroups[index].linked_transcript_material_id
  );
  const hasConflicts = removed.length > 0 || groups.some(conflictFor);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  const updateGroup = (
    groupId: string,
    update: (patch: GroupEdits, server: InterviewGroup) => GroupEdits,
  ) => {
    const server = sourceById.get(groupId);
    if (!confirmed || !server || locked || inFlight.current || removedIds.has(groupId)) return;
    setSaveFailed(false);
    setEdits((current) => {
      const previous = Object.hasOwn(current, groupId) ? current[groupId] : { role: server.stakeholder_role };
      const patch = update(previous, server);
      if (patch.completed === undefined && patch.transcript === undefined) {
        const next = { ...current };
        delete next[groupId];
        return next;
      }
      return { ...current, [groupId]: patch };
    });
  };

  const handleSave = async () => {
    if (!confirmed || !dirty || hasConflicts || locked || inFlight.current) return;
    inFlight.current = true;
    setLocalSaving(true);
    setSaveFailed(false);
    try {
      if (await onSaveInterviewKit({ groups }, confirmed.revision)) {
        setEdits({});
      } else {
        setSaveFailed(true);
      }
    } catch {
      setSaveFailed(true);
    } finally {
      inFlight.current = false;
      setLocalSaving(false);
    }
  };

  const transcriptLabel = (materialId: string | null) => {
    if (!materialId) return '未关联';
    const material = textMaterials.find((item) => item.id === materialId);
    return material ? `${material.title}（v${material.version}）` : materialId;
  };

  return (
    <div className="dra-container">
      <article className="dra-paper" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <div className="dra-divider-head">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="dra-section-label">分角色访谈准备 · 关联业务迷雾与转写回流</span>
              {showingCandidate ? (
                <span className="dra-tag dra-tag-indigo">候选预览 · 在脉络页确认保存后可记录访谈进度</span>
              ) : confirmed ? (
                <span className="dra-tag dra-tag-real dra-tabular">
                  共享修订第 {confirmed.revision} 版
                </span>
              ) : null}
            </div>
            <h1 className="dra-h1">面向不同角色的定向访谈提纲</h1>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {confirmed && candidate && (
              <div className="dra-seg">
                <button type="button" className={`dra-seg-btn ${!showingCandidate ? 'active' : ''}`}
                  aria-pressed={!showingCandidate} onClick={() => setPreview(false)}>
                  已确认访谈提纲
                </button>
                <button type="button" className={`dra-seg-btn ${showingCandidate ? 'active-indigo' : ''}`}
                  aria-pressed={showingCandidate} onClick={() => setPreview(true)}>
                  候选访谈提纲
                </button>
              </div>
            )}
            {editable && (
              <button
                type="button"
                className="dra-btn dra-btn-ink"
                disabled={locked || !dirty || hasConflicts}
                onClick={handleSave}
              >
                {saving || localSaving ? '保存中…' : '保存访谈进度'}
              </button>
            )}
            <button
              type="button"
              className="dra-btn dra-btn-indigo"
              disabled={!canSynthesize || locked}
              onClick={onResynthesizeFromTranscript}
            >
              <IconSparkles size={13} />
              <span>基于新转写重新生成脉络</span>
            </button>
          </div>
        </div>

        {saveFailed && (
          <div role="alert" className="dra-card dra-card-amber">
            保存访谈进度失败，编辑仍在当前案头。
          </div>
        )}
        {editable && removed.map(([id, patch]) => (
          <div key={id} role="alert" className="dra-card dra-card-amber">
            <p>最新修订不再包含原「{patch.role}」组。本地访谈编辑仍保留。</p>
            {patch.completed !== undefined && <p>访谈进度：{patch.completed ? '已完成' : '未完成'}</p>}
            {patch.transcript && <p>关联转写：{transcriptLabel(patch.transcript.after)}</p>}
            <button type="button" className="dra-btn" disabled={locked} onClick={() => {
              if (inFlight.current) return;
              setEdits((current) => {
                const next = { ...current };
                delete next[id];
                return next;
              });
            }}>
              清除该组本地编辑
            </button>
          </div>
        ))}
        {displayedGroups.length === 0 ? (
          <div className="dra-card dra-card-desk" style={{ padding: 20, fontSize: 13, color: 'var(--dra-muted)', lineHeight: 1.65 }}>
            当前尚无访谈提纲。请先在「业务脉络与假设」页生成并确认业务脉络，系统会按不同业务角色自动生成能区分关键假设的访谈问题。
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {displayedGroups.map((g) => (
              <section
                key={g.id}
                className={`dra-card ${g.completed ? 'dra-card-sage' : 'dra-card-desk'}`}
                style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
              >
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 14, fontWeight: 600 }}>{g.stakeholder_role}</span>
                    {g.target_node_ids.map((nid) => (
                      <button
                        key={nid}
                        type="button"
                        onClick={() => onJumpToNode(nid, showingCandidate ? 'candidate' : 'confirmed')}
                        className="dra-tag dra-tag-amber"
                        style={{ border: 'none', cursor: 'pointer' }}
                      >
                        解开：{displayedNodes?.find((node) => node.id === nid)?.title ?? nid}
                      </button>
                    ))}
                  </div>

                  {editable && (
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer', fontWeight: 500 }}>
                      <input
                        type="checkbox"
                        checked={g.completed}
                        disabled={locked || removedIds.has(g.id)}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          updateGroup(g.id, (patch, server) => ({
                            ...patch, completed: checked === server.completed ? undefined : checked,
                          }));
                        }}
                      />
                      <span>{g.completed ? '已完成访谈' : '标记为已访谈'}</span>
                    </label>
                  )}
                </div>

                {/* Questions with why_it_matters + evidence locators */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {g.questions.map((q, idx) => (
                    <div key={q.id} className="dra-card" style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 6 }}>
                      <div style={{ fontSize: 13.5, fontWeight: 500, lineHeight: 1.6 }}>
                        {idx + 1}. {q.text}
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                        <strong style={{ color: 'var(--dra-ink)' }}>区分意义：</strong>
                        {q.why_it_matters}
                      </div>
                      {q.citations.length > 0 && (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                          {q.citations.map((c, cIdx) => (
                            <button
                              key={`${c.material_id}-${c.anchor}-${cIdx}`}
                              type="button"
                              className="dra-cite-pill"
                              onClick={() => onInspectEvidence(c)}
                            >
                              出处 · {c.anchor}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                {/* Bind Transcript Material */}
                {editable && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingTop: 8, borderTop: '1px solid var(--dra-border-subtle)', fontSize: 12 }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ color: 'var(--dra-muted)' }}>关联访谈转写材料：</span>
                      <select
                        aria-label={`${g.stakeholder_role} 关联转写`}
                        value={g.linked_transcript_material_id ?? ''}
                        disabled={locked || removedIds.has(g.id) || conflictFor(g)}
                        onChange={(e) => {
                          const after = e.target.value || null;
                          updateGroup(g.id, (patch, server) => ({
                            ...patch,
                            transcript: after === server.linked_transcript_material_id
                              ? undefined
                              : { before: server.linked_transcript_material_id, after },
                          }));
                        }}
                        style={{
                          fontSize: 12,
                          padding: '4px 8px',
                          borderRadius: 6,
                          border: '1px solid var(--dra-border)',
                          background: '#fff',
                        }}
                      >
                        <option value="">未关联（可先在左侧导入访谈转写）</option>
                        {g.linked_transcript_material_id &&
                          !textMaterials.some((item) => item.id === g.linked_transcript_material_id) && (
                            <option value={g.linked_transcript_material_id}>
                              {g.linked_transcript_material_id}（已关联版本）
                            </option>
                          )}
                        {textMaterials.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.title}（v{m.version}）
                          </option>
                        ))}
                      </select>
                    </label>
                    {conflictFor(g) && (
                      <div role="alert" className="dra-card dra-card-amber" style={{ width: '100%' }}>
                        <p>转写关联已被修改。请核对要保存的版本。</p>
                        <p>服务端：{transcriptLabel(sourceById.get(g.id)?.linked_transcript_material_id ?? null)}</p>
                        <p>我的编辑：{transcriptLabel(g.linked_transcript_material_id)}</p>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                          <button type="button" className="dra-btn" disabled={locked}
                            onClick={() => updateGroup(g.id, (patch) => ({ ...patch, transcript: undefined }))}>
                            采用服务端关联
                          </button>
                          <button type="button" className="dra-btn dra-btn-indigo" disabled={locked}
                            onClick={() => updateGroup(g.id, (patch, server) => ({
                              ...patch,
                              transcript: {
                                before: server.linked_transcript_material_id,
                                after: g.linked_transcript_material_id,
                              },
                            }))}>
                            保留我的关联
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </section>
            ))}
          </div>
        )}
      </article>
    </div>
  );
}
