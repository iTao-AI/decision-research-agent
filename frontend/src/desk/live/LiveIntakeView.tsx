import { useRef, useState } from 'react';
import { IconPlus } from '../icons';
import { discoveryApi, DiscoveryApiError, generateKey } from './discoveryApi';
import type { IntakeMaterialInput, IntakeResponse } from './discoveryTypes';

interface LiveIntakeViewProps {
  onIntakeComplete: (res: IntakeResponse) => void;
  onCancel?: () => void;
  onSubmittingChange?: (submitting: boolean) => void;
}

export function LiveIntakeView({ onIntakeComplete, onCancel, onSubmittingChange }: LiveIntakeViewProps) {
  const [title, setTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [extras, setExtras] = useState<IntakeMaterialInput[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);
  const lastIntent = useRef<{ fingerprint: string; key: string } | null>(null);

  const canAddExtra = extras.length < (notes.trim() ? 5 : 6);

  const handleAddExtra = () => {
    if (!canAddExtra || inFlight.current) return;
    setExtras((prev) => [...prev, { title: '', kind: 'csv', content: '' }]);
  };

  const handleUpdateExtra = (idx: number, patch: Partial<IntakeMaterialInput>) => {
    if (inFlight.current) return;
    setExtras((prev) => prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)));
  };

  const handleRemoveExtra = (idx: number) => {
    if (inFlight.current) return;
    setExtras((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSubmit = async () => {
    if (inFlight.current) return;
    const materials = extras
      .filter((item) => item.title.trim() || item.content.trim())
      .map((item) => ({ ...item, title: item.title.trim() }));
    const hasNotes = Boolean(notes.trim());
    if (materials.some((item) => !item.title || !item.content.trim())) {
      setError('请为已填写的材料补齐名称和内容，或移除该材料。');
      return;
    }
    const materialCount = materials.length + Number(hasNotes);
    if (materialCount < 1 || materialCount > 6) {
      setError('请填写 1 至 6 份材料。现场记录计作一份。');
      return;
    }

    const payload = {
      title: title.trim() || undefined,
      notes: hasNotes ? notes : undefined,
      materials: materials.length ? materials : undefined,
    };
    const fingerprint = JSON.stringify(payload);
    const key = lastIntent.current?.fingerprint === fingerprint
      ? lastIntent.current.key
      : generateKey('intake');
    lastIntent.current = { fingerprint, key };
    inFlight.current = true;
    setSubmitting(true);
    onSubmittingChange?.(true);
    setError(null);
    try {
      const res = await discoveryApi.intake({ key, ...payload });
      onIntakeComplete(res);
    } catch (err) {
      if (err instanceof DiscoveryApiError && err.status === 409 && err.code === 'conflict') {
        lastIntent.current = null;
        setError('该收件编号已经用于另一份提交。请确认当前内容后重试。');
      } else {
        setError(err instanceof Error ? err.message : '收件失败');
      }
    } finally {
      inFlight.current = false;
      setSubmitting(false);
      onSubmittingChange?.(false);
    }
  };

  return (
    <div style={{ maxWidth: 720, margin: '18px auto 0', display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ textAlign: 'center', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
        <h1 className="dra-h1" style={{ fontSize: 25, margin: 0 }}>
          把零散业务记录放到案头上
        </h1>
        <p style={{ margin: 0, fontSize: 13.5, color: 'var(--dra-muted)', maxWidth: 540, lineHeight: 1.65 }}>
          贴一段现场原话，或加一张 CSV。先挑一笔值得追问的记录，改好第一句带走。材料默认留在本机。
        </p>
      </div>

      {error && (
        <div role="alert" className="dra-card dra-card-amber" style={{ fontSize: 12.5, color: 'var(--dra-amber)' }}>
          {error}
        </div>
      )}

      <div className="dra-paper" style={{ minHeight: 'auto', padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <label htmlFor="intake-title" style={{ fontSize: 12, fontWeight: 600, color: 'var(--dra-muted)' }}>
            临时项目名（可选）
          </label>
          <input
            id="intake-title"
            type="text"
            maxLength={100}
            value={title}
            disabled={submitting}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="例如：华东履约中心现场初探（可不填）"
            style={{ width: '100%', fontSize: 13, padding: '8px 12px', borderRadius: 8, border: '1px solid var(--dra-border)' }}
          />
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <label htmlFor="intake-notes" style={{ fontSize: 12, fontWeight: 600, color: 'var(--dra-muted)' }}>
            现场记录 / 零散背景（自然语言即可）
          </label>
          <textarea
            id="intake-notes"
            rows={5}
            value={notes}
            disabled={submitting}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="直接粘贴会议草稿、值班交接吐槽、陌生业务的初步观察或待核疑问……"
            style={{
              width: '100%',
              fontSize: 13.5,
              fontFamily: 'inherit',
              padding: 12,
              borderRadius: 10,
              border: '1px solid var(--dra-border)',
              background: 'rgba(250, 249, 246, 0.7)',
              lineHeight: 1.65,
              resize: 'vertical',
            }}
          />
        </div>

        {/* Additional materials */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--dra-muted)' }}>
              附带首批文本 / CSV 材料（可选，共最多 6 份，每份 ≤ 96 KiB）
            </span>
            {canAddExtra && (
              <button type="button" className="dra-btn dra-btn-soft-indigo" style={{ padding: '4px 9px', fontSize: 11.5 }} disabled={submitting} onClick={handleAddExtra}>
                <IconPlus size={12} />
                <span>附带一份材料</span>
              </button>
            )}
          </div>

          {extras.map((item, idx) => (
            <div key={idx} className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: 12 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <input
                  type="text"
                  aria-label={`第 ${idx + 1} 份材料名称`}
                  maxLength={120}
                  disabled={submitting}
                  value={item.title}
                  onChange={(e) => handleUpdateExtra(idx, { title: e.target.value })}
                  placeholder="材料名称（如：样本计时表.csv）"
                  style={{ flex: 1, minWidth: 160, fontSize: 12, padding: '6px 8px', borderRadius: 6, border: '1px solid var(--dra-border)', background: '#fff' }}
                />
                <select
                  aria-label={`第 ${idx + 1} 份材料类型`}
                  disabled={submitting}
                  value={item.kind}
                  onChange={(e) => handleUpdateExtra(idx, { kind: e.target.value as 'text' | 'csv' })}
                  style={{ fontSize: 12, padding: '6px 8px', borderRadius: 6, border: '1px solid var(--dra-border)', background: '#fff' }}
                >
                  <option value="csv">CSV 表格</option>
                  <option value="text">文本 / Markdown</option>
                </select>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleRemoveExtra(idx)}
                  style={{ border: 'none', background: 'transparent', color: 'var(--dra-muted)', fontSize: 11.5, cursor: 'pointer' }}
                >
                  移除
                </button>
              </div>
              <textarea
                rows={3}
                aria-label={`第 ${idx + 1} 份材料内容`}
                disabled={submitting}
                value={item.content}
                onChange={(e) => handleUpdateExtra(idx, { content: e.target.value })}
                placeholder={item.kind === 'csv' ? '粘贴含表头的 CSV 内容…' : '粘贴文本或 Markdown 内容…'}
                style={{ width: '100%', fontSize: 11.5, fontFamily: 'var(--dra-mono)', padding: 8, borderRadius: 6, border: '1px solid var(--dra-border)', background: '#fff' }}
              />
            </div>
          ))}
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingTop: 8, borderTop: '1px solid var(--dra-border-subtle)' }}>
          <span style={{ fontSize: 11.5, color: 'var(--dra-sage)' }}>
            收件后所有材料默认保持「仅本地参考」，未授权前不会外发模型
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            {onCancel && (
              <button type="button" className="dra-btn" disabled={submitting} onClick={onCancel}>
                返回当前案头
              </button>
            )}
            <button type="button" className="dra-btn dra-btn-ink" disabled={submitting} onClick={handleSubmit}>
              {submitting ? '正在收件创建…' : '原子收件并进入案头 →'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
