import {
  IconBrain,
  IconFileText,
  IconLock,
  IconTable,
  IconTelescope,
} from '../icons';
import type { DeskMaterial, HorizonMeta, ScopeItem } from '../types';

interface LeftContextRailProps {
  materials: DeskMaterial[];
  patternApplied: boolean;
  horizonItems: ScopeItem[];
  horizonDetails: Record<string, HorizonMeta>;
  onOpenMaterial: (materialId: string) => void;
  onApplyPattern: () => void;
  onOpenHorizon: (itemId: string) => void;
}

export function LeftContextRail({
  materials,
  patternApplied,
  horizonItems,
  horizonDetails,
  onOpenMaterial,
  onApplyPattern,
  onOpenHorizon,
}: LeftContextRailProps) {
  return (
    <aside className="dra-left-rail" aria-label="一期主航道上下文与二期探索轨">
      <div className="dra-rail-header">
        <span className="dra-section-label">一期主航道 · 上下文</span>
        <span className="dra-tag dra-tag-mock">案例材料</span>
      </div>

      <div className="dra-rail-scroll">
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8, fontSize: 11, fontWeight: 600, color: 'var(--dra-muted)' }}>
            <span>案头材料与证据</span>
            <span style={{ fontWeight: 400, color: 'var(--dra-light)' }}>{materials.length} 份</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {materials.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => onOpenMaterial(m.id)}
                className="dra-card"
                style={{
                  width: '100%',
                  textAlign: 'left',
                  padding: '10px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 8,
                }}
              >
                <span style={{ color: m.locked ? 'var(--dra-sage)' : 'var(--dra-amber)', marginTop: 2 }}>
                  {m.type === 'csv' ? <IconTable size={15} /> : m.locked ? <IconLock size={15} /> : <IconFileText size={15} />}
                </span>
                <span style={{ minWidth: 0, flex: 1 }}>
                  <span style={{ display: 'block', fontSize: 12, fontWeight: 500, color: 'var(--dra-ink)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {m.title}
                  </span>
                  <span style={{ display: 'block', fontSize: 11, color: 'var(--dra-muted)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {m.meta}
                  </span>
                </span>
                {m.locked && <span className="dra-tag dra-tag-mock">示例锁</span>}
              </button>
            ))}
          </div>
        </div>

        <div className="dra-card dra-card-plum" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 600, color: 'var(--dra-plum)' }}>
              <IconBrain size={14} />
              MKE 经验模式
            </span>
            <span className="dra-tag dra-tag-mock">概念演示</span>
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 600, lineHeight: 1.4 }}>
            多班次无主队列 → 15 分自动升级
          </div>
          <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
            华南仓示例：2 周上线，滞留降 54%，零 ERP 核心改造。
          </div>
          <button
            type="button"
            onClick={onApplyPattern}
            className={patternApplied ? 'dra-btn dra-btn-soft-plum dra-btn-full' : 'dra-btn dra-btn-plum dra-btn-full'}
          >
            {patternApplied ? '已标记为套用（模拟）✓' : '套用此经验模式'}
          </button>
        </div>
      </div>

      <div className="dra-horizon-tray">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 600, color: 'var(--dra-teal)' }}>
            <IconTelescope size={14} />
            二期蓄力 · 后台探索轨
          </span>
          <span className="dra-tabular" style={{ fontSize: 10.5, color: 'var(--dra-teal)' }}>
            {horizonItems.length} 项
          </span>
        </div>

        {horizonItems.length === 0 ? (
          <div style={{ fontSize: 11, color: 'var(--dra-muted)' }}>暂无转入二期的项目</div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {horizonItems.map((item) => {
              const meta = horizonDetails[item.id] ?? { label: '已纳入二期蓄力' };
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onOpenHorizon(item.id)}
                  className="dra-card"
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    padding: '8px 10px',
                    cursor: 'pointer',
                    borderColor: 'rgba(31, 107, 117, 0.25)',
                  }}
                >
                  <div style={{ fontSize: 11.5, fontWeight: 500, color: 'var(--dra-ink)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {item.title}
                  </div>
                  <div style={{ fontSize: 10.5, color: 'var(--dra-teal)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {meta.label}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
