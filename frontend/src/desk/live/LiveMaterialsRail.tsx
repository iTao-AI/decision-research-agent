import { type ChangeEvent, useState } from 'react';
import { IconFileText, IconLock, IconPlus, IconTable } from '../icons';
import type { DiagnosisProject, Material, ProjectSummary } from './liveTypes';

interface LiveMaterialsRailProps {
  projects: ProjectSummary[];
  project: DiagnosisProject | null;
  loadingProjects: boolean;
  selected: string;
  busy: boolean;
  onSelectProject: (id: string) => void;
  onCreateProject: (title: string) => Promise<boolean>;
  onUploadTextOrCsv: (payload: {
    title: string;
    kind: 'text' | 'csv';
    content: string;
    replaces?: string;
  }) => Promise<boolean>;
  onUploadPdf: (file: File, title: string, replaces?: string) => Promise<boolean>;
  onToggleGrant: (material: Material, allowed: boolean) => Promise<boolean>;
  onReadMaterial: (material: Material) => void;
}

export function LiveMaterialsRail({
  projects,
  project,
  loadingProjects,
  selected,
  busy,
  onSelectProject,
  onCreateProject,
  onUploadTextOrCsv,
  onUploadPdf,
  onToggleGrant,
  onReadMaterial,
}: LiveMaterialsRailProps) {
  const [creatingProj, setCreatingProj] = useState(false);
  const [newProjTitle, setNewProjTitle] = useState('');

  const [uploadOpen, setUploadOpen] = useState(false);
  const [replaceTarget, setReplaceTarget] = useState<Material | null>(null);
  const [kind, setKind] = useState<'text' | 'csv' | 'pdf'>('text');
  const [matTitle, setMatTitle] = useState('');
  const [matContent, setMatContent] = useState('');
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [mkeConfirmed, setMkeConfirmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [showArchived, setShowArchived] = useState(false);

  const activeMaterials = (project?.materials ?? []).filter((m) => m.active);
  const archivedMaterials = (project?.materials ?? []).filter((m) => !m.active);

  const openUploadForm = (target: Material | null = null) => {
    setReplaceTarget(target);
    setKind(target ? target.kind : 'text');
    setMatTitle(target ? target.title : '');
    setMatContent('');
    setPdfFile(null);
    setMkeConfirmed(false);
    setUploadOpen(true);
  };

  const handleCreateProject = async () => {
    const trimmed = newProjTitle.trim();
    if (!trimmed) return;
    setSubmitting(true);
    try {
      if (await onCreateProject(trimmed)) {
        setNewProjTitle('');
        setCreatingProj(false);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleUploadSubmit = async () => {
    const trimmedTitle = matTitle.trim();
    if (!trimmedTitle) return;
    setSubmitting(true);
    try {
      let saved: boolean;
      if (kind === 'pdf') {
        if (!project?.pdf_available || !pdfFile || !mkeConfirmed) return;
        saved = await onUploadPdf(pdfFile, trimmedTitle, replaceTarget?.id);
      } else {
        if (!matContent.trim()) return;
        saved = await onUploadTextOrCsv({
          title: trimmedTitle,
          kind,
          content: matContent,
          replaces: replaceTarget?.id,
        });
      }
      if (saved) {
        setUploadOpen(false);
        setReplaceTarget(null);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    setPdfFile(file);
    if (file && !matTitle.trim()) {
      setMatTitle(file.name);
    }
  };

  return (
    <aside className="dra-left-rail" aria-label="真实项目与材料版本栏">
      <div className="dra-rail-header">
        <span className="dra-section-label">真实项目 · 证据箱</span>

      </div>

      <div className="dra-rail-scroll">
        {/* Project Switcher & Quick Creator */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 11, fontWeight: 600, color: 'var(--dra-muted)' }}>
            <span>本地项目</span>
            <button
              type="button"
              disabled={busy || submitting || loadingProjects} onClick={() => setCreatingProj((v) => !v)}
              style={{ border: 'none', background: 'transparent', color: 'var(--dra-indigo)', cursor: 'pointer', fontSize: 11.5, fontWeight: 500, padding: 0 }}
            >
              {creatingProj ? '取消' : '+ 新建项目'}
            </button>
          </div>

          {creatingProj ? (
            <div className="dra-card" style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: 10 }}>
              <input
                type="text"
                maxLength={100}
                aria-label="项目名称"
                value={newProjTitle}
                onChange={(e) => setNewProjTitle(e.target.value)}
                placeholder="项目名称"
                style={{ width: '100%', fontSize: 12, padding: '6px 8px', borderRadius: 6, border: '1px solid var(--dra-border)' }}
              />
              <button
                type="button"
                className="dra-btn dra-btn-ink dra-btn-full"
                disabled={busy || submitting || !newProjTitle.trim()}
                onClick={handleCreateProject}
              >
                创建并进入案头
              </button>
            </div>
          ) : (
            <select
              aria-label="选择本地项目"
              value={selected}
              disabled={busy || loadingProjects || projects.length === 0}
              onChange={(e) => onSelectProject(e.target.value)}
              style={{
                width: '100%',
                fontSize: 12.5,
                padding: '7px 10px',
                borderRadius: 8,
                border: '1px solid var(--dra-border)',
                background: 'var(--dra-paper)',
                color: 'var(--dra-ink)',
              }}
            >
              {!selected && <option value="" disabled>{projects.length ? '请选择项目' : '暂无本地项目'}</option>}
              {projects.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          )}
        </div>

        {/* Upload / Supplement Panel */}
        {project && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--dra-muted)' }}>
                现行材料（{activeMaterials.length}）
              </span>
              <button
                type="button"
                className="dra-btn dra-btn-soft-indigo"
                style={{ padding: '4px 8px', fontSize: 11 }}
                disabled={busy || submitting} onClick={() => openUploadForm(null)}
              >
                <IconPlus size={12} />
                <span>导入材料</span>
              </button>
            </div>

            {uploadOpen && (
              <div className="dra-card dra-card-indigo" style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: 10 }}>
                <div style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--dra-indigo)' }}>
                  {replaceTarget ? `补件更新：${replaceTarget.title}（v${replaceTarget.version} → v${replaceTarget.version + 1}）` : '导入新材料（默认仅本地参考）'}
                </div>

                {!replaceTarget && (
                  <div className="dra-seg" style={{ width: '100%' }}>
                    <button type="button" className={`dra-seg-btn ${kind === 'text' ? 'active' : ''}`} style={{ flex: 1 }} onClick={() => setKind('text')}>
                      文本/MD
                    </button>
                    <button type="button" className={`dra-seg-btn ${kind === 'csv' ? 'active' : ''}`} style={{ flex: 1 }} onClick={() => setKind('csv')}>
                      CSV 表
                    </button>
                    {project.pdf_available && (
                      <button type="button" className={`dra-seg-btn ${kind === 'pdf' ? 'active' : ''}`} style={{ flex: 1 }} onClick={() => setKind('pdf')}>
                        PDF (MKE)
                      </button>
                    )}
                  </div>
                )}

                <input
                  type="text"
                  aria-label="材料名称"
                  maxLength={120}
                  value={matTitle}
                  onChange={(e) => setMatTitle(e.target.value)}
                  placeholder="材料名称（如：订单细分计时.csv）"
                  style={{ width: '100%', fontSize: 12, padding: '6px 8px', borderRadius: 6, border: '1px solid var(--dra-border)', background: '#fff' }}
                />

                {kind === 'pdf' ? (
                  <>
                    <input aria-label="本地 PDF 文件" type="file" accept="application/pdf" onChange={handleFileChange} style={{ fontSize: 11.5 }} />
                    <label style={{ display: 'flex', alignItems: 'flex-start', gap: 6, fontSize: 11, color: 'var(--dra-muted)', lineHeight: 1.45 }}>
                      <input type="checkbox" checked={mkeConfirmed} onChange={(e) => setMkeConfirmed(e.target.checked)} />
                      <span>确认由本机 MKE 解析该短文本层 PDF（最多 8 页 / 8 MiB）</span>
                    </label>
                  </>
                ) : (
                  <textarea
                    rows={4}
                    aria-label="材料正文"
                    value={matContent}
                    onChange={(e) => setMatContent(e.target.value)}
                    placeholder={kind === 'csv' ? '粘贴含表头的 CSV（最多 200 行、32 列）' : '粘贴现场纪要、访谈记录或 Markdown（最多 96 KiB）'}
                    style={{ width: '100%', fontSize: 11.5, fontFamily: 'var(--dra-mono)', padding: 8, borderRadius: 6, border: '1px solid var(--dra-border)', background: '#fff', resize: 'vertical' }}
                  />
                )}

                <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>
                  <button type="button" className="dra-btn" style={{ padding: '4px 8px', fontSize: 11.5 }} onClick={() => setUploadOpen(false)}>
                    取消
                  </button>
                  <button
                    type="button"
                    className="dra-btn dra-btn-indigo"
                    style={{ padding: '4px 10px', fontSize: 11.5 }}
                    disabled={busy || submitting || !matTitle.trim() || (kind === 'pdf' ? !project.pdf_available || !pdfFile || !mkeConfirmed : !matContent.trim())}
                    onClick={handleUploadSubmit}
                  >
                    {replaceTarget ? '提交补件' : '保存至本地'}
                  </button>
                </div>
              </div>
            )}

            {/* Active Materials List */}
            {activeMaterials.length === 0 ? (
              <div className="dra-card" style={{ fontSize: 12, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                当前项目尚无材料，点击「导入材料」添加现场记录或样本表。
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {activeMaterials.map((m) => (
                  <div key={m.id} className="dra-card" style={{ padding: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <button
                      type="button"
                      disabled={!m.anchors.length}
                      onClick={() => onReadMaterial(m)}
                      style={{ border: 'none', background: 'transparent', padding: 0, textAlign: 'left', cursor: 'pointer', display: 'flex', alignItems: 'flex-start', gap: 8 }}
                    >
                      <span style={{ color: m.granted ? 'var(--dra-indigo)' : 'var(--dra-amber)', marginTop: 2 }}>
                        {m.kind === 'csv' ? <IconTable size={15} /> : m.granted ? <IconFileText size={15} /> : <IconLock size={15} />}
                      </span>
                      <span style={{ minWidth: 0, flex: 1 }}>
                        <span style={{ display: 'block', fontSize: 12, fontWeight: 600, color: 'var(--dra-ink)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {m.title}
                        </span>
                        <span className="dra-tabular" style={{ display: 'block', fontSize: 11, color: 'var(--dra-muted)', marginTop: 2 }}>
                          第 {m.version} 版 · {m.kind.toUpperCase()} {m.replaces ? '· 已补件' : ''}
                        </span>
                      </span>
                    </button>

                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, paddingTop: 6, borderTop: '1px solid var(--dra-border-subtle)' }}>
                      <MaterialGrant material={m} destination={project.destination} busy={busy} onToggle={onToggleGrant} />

                      <button
                        type="button"
                        disabled={busy || submitting || (m.kind === 'pdf' && !project.pdf_available)}
                        onClick={() => openUploadForm(m)}
                        style={{ border: 'none', background: 'transparent', color: 'var(--dra-indigo)', fontSize: 11, fontWeight: 500, cursor: 'pointer', padding: 0 }}
                      >
                        补件更新
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Archived Previous Versions (Still readable!) */}
            {archivedMaterials.length > 0 && (
              <div style={{ marginTop: 6 }}>
                <button
                  type="button"
                  onClick={() => setShowArchived((v) => !v)}
                  style={{ border: 'none', background: 'transparent', color: 'var(--dra-muted)', fontSize: 11, cursor: 'pointer', padding: 0 }}
                >
                  {showArchived ? '收起历史版本' : `查看被替换的旧版材料（${archivedMaterials.length}）`}
                </button>
                {showArchived && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
                    {archivedMaterials.map((m) => (
                      <div key={m.id} className="dra-card dra-card-desk dra-live-stack">
                        <button type="button" disabled={!m.anchors.length} onClick={() => onReadMaterial(m)} className="dra-btn">
                          {m.title}（旧版 v{m.version}）
                        </button>
                        <MaterialGrant material={m} destination={project.destination} busy={busy} onToggle={onToggleGrant} />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

function MaterialGrant({ material, destination, busy, onToggle }: {
  material: Material;
  destination: string | null;
  busy: boolean;
  onToggle: (material: Material, allowed: boolean) => Promise<boolean>;
}) {
  const label = `${material.title} 第 ${material.version} 版`;
  return <div className="dra-live-stack">
    {destination ? <label className="dra-live-actions" title={destination}>
      <input type="checkbox" checked={material.granted} disabled={busy}
        aria-label={`授权「${label}」给 ${destination}`}
        onChange={(event) => void onToggle(material, event.target.checked)} />
      <span>{material.granted ? '已授权模型' : '仅本地参考'}</span>
    </label> : <span className="dra-live-muted">仅本地回读</span>}
    {material.grant_destination && !material.granted && <button type="button" className="dra-btn" disabled={busy}
      onClick={() => void onToggle(material, false)}>撤回对 {material.grant_destination} 的授权</button>}
  </div>;
}
