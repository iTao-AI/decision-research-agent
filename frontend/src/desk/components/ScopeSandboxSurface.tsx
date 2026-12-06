import type { Phase1Stats, SandboxParams, ScopeItem, ScopeLane } from '../types';

interface ScopeSandboxSurfaceProps {
  stats: Phase1Stats;
  horizonCount: number;
  sandbox: SandboxParams;
  scopeItems: ScopeItem[];
  onSetLane: (itemId: string, lane: ScopeLane) => void;
  onUpdateSandbox: (patch: Partial<SandboxParams>) => void;
  onGoToBrief: () => void;
}

export function ScopeSandboxSurface({
  stats,
  horizonCount,
  sandbox,
  scopeItems,
  onSetLane,
  onUpdateSandbox,
  onGoToBrief,
}: ScopeSandboxSurfaceProps) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      <div className="dra-divider-head">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="dra-section-label" style={{ color: 'var(--dra-indigo)' }}>
              范围共创 × 商业与技术联算
            </span>
            <span className="dra-tag dra-tag-mock">概念演示 · 实时联动</span>
          </div>
          <h1 className="dra-h1">与客户同屏决定：一期做什么、二期蓄力什么</h1>
        </div>
        <button type="button" className="dra-btn dra-btn-ink" onClick={onGoToBrief}>
          前往决策与委派 →
        </button>
      </div>

      <div className="dra-grid-4 dra-tabular">
        <div className="dra-card dra-card-desk">
          <div style={{ fontSize: 11, color: 'var(--dra-muted)' }}>一期纳入需求</div>
          <div style={{ fontSize: 20, fontWeight: 600, marginTop: 4 }}>{stats.p1Count} 项</div>
          <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginTop: 2 }}>预计 {stats.totalWeeks} 周上线</div>
        </div>

        <div className={`dra-card ${stats.overBudget ? 'dra-card-amber' : 'dra-card-desk'}`}>
          <div style={{ fontSize: 11, color: 'var(--dra-muted)' }}>一期预估投入</div>
          <div style={{ fontSize: 20, fontWeight: 600, marginTop: 4, color: stats.overBudget ? 'var(--dra-amber)' : 'var(--dra-ink)' }}>
            ¥{stats.totalCost} 万
          </div>
          <div style={{ fontSize: 11, marginTop: 2, color: stats.overBudget ? 'var(--dra-amber)' : 'var(--dra-sage)', fontWeight: stats.overBudget ? 600 : 400 }}>
            {stats.overBudget
              ? `超出预算 ¥${(Number(stats.totalCost) - sandbox.budgetWan).toFixed(1)} 万`
              : `在 ¥${sandbox.budgetWan} 万预算内`}
          </div>
        </div>

        <div className="dra-card dra-card-desk">
          <div style={{ fontSize: 11, color: 'var(--dra-muted)' }}>预估年化止损</div>
          <div style={{ fontSize: 20, fontWeight: 600, marginTop: 4, color: 'var(--dra-sage)' }}>
            ¥{stats.annualWan} 万
          </div>
          <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginTop: 2 }}>降幅假设 {sandbox.reductionPct}%</div>
        </div>

        <div className="dra-card dra-card-indigo">
          <div style={{ fontSize: 11, color: 'var(--dra-indigo)' }}>预计回本周期</div>
          <div style={{ fontSize: 20, fontWeight: 600, marginTop: 4, color: 'var(--dra-indigo)' }}>
            {stats.paybackDays} 天
          </div>
          <div style={{ fontSize: 11, color: 'var(--dra-muted)', marginTop: 2 }}>二期蓄力 {horizonCount} 项</div>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ fontSize: 12, fontWeight: 600 }}>
          需求范围与双轨分流（切换分期将实时重算上方报价，并同步至左侧探索轨）
        </div>
        {scopeItems.map((item) => (
          <div
            key={item.id}
            className="dra-card"
            style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: '12px 14px' }}
          >
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 13, fontWeight: 600 }}>{item.title}</div>
              <div className="dra-tabular" style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>
                {item.weeks} 周 · ¥{item.costWan} 万 · <span style={{ color: 'var(--dra-indigo)' }}>{item.reuse}</span>
              </div>
            </div>

            <div className="dra-seg">
              <button
                type="button"
                className={`dra-seg-btn ${item.lane === 'p1' ? 'active-indigo' : ''}`}
                onClick={() => onSetLane(item.id, 'p1')}
              >
                一期必达
              </button>
              <button
                type="button"
                className="dra-seg-btn"
                style={item.lane === 'horizon' ? { background: 'var(--dra-teal)', color: '#fff' } : undefined}
                onClick={() => onSetLane(item.id, 'horizon')}
              >
                二期蓄力
              </button>
              <button
                type="button"
                className="dra-seg-btn"
                style={item.lane === 'drop' ? { background: 'var(--dra-muted)', color: '#fff' } : undefined}
                onClick={() => onSetLane(item.id, 'drop')}
              >
                暂缓
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="dra-card dra-card-desk dra-grid-3" style={{ fontSize: 12 }}>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ color: 'var(--dra-muted)' }}>客户一期预算上限</span>
            <strong className="dra-tabular">¥{sandbox.budgetWan} 万</strong>
          </span>
          <input
            type="range"
            className="dra-range"
            min={5}
            max={35}
            step={1}
            value={sandbox.budgetWan}
            onChange={(e) => onUpdateSandbox({ budgetWan: Number(e.target.value) })}
          />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ color: 'var(--dra-muted)' }}>预计滞留降幅</span>
            <strong className="dra-tabular">{sandbox.reductionPct}%</strong>
          </span>
          <input
            type="range"
            className="dra-range"
            min={30}
            max={80}
            step={5}
            value={sandbox.reductionPct}
            onChange={(e) => onUpdateSandbox({ reductionPct: Number(e.target.value) })}
          />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ color: 'var(--dra-muted)' }}>单笔隐性客损</span>
            <strong className="dra-tabular">¥{sandbox.lossPerOrder}</strong>
          </span>
          <input
            type="range"
            className="dra-range"
            min={200}
            max={1500}
            step={50}
            value={sandbox.lossPerOrder}
            onChange={(e) => onUpdateSandbox({ lossPerOrder: Number(e.target.value) })}
          />
        </label>
      </div>
    </div>
  );
}
