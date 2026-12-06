import { IconActivity } from '../icons';
import type { AgentTask, Phase1Stats } from '../types';

interface BriefDelegateSurfaceProps {
  stats: Phase1Stats;
  horizonCount: number;
  postLaunchActive: boolean;
  agents: AgentTask[];
  onTogglePostLaunch: () => void;
  onOpenMaterial: (materialId: string) => void;
  onRunAgent: (agentId: string) => void;
  onOpenEnterprise: () => void;
}

export function BriefDelegateSurface({
  stats,
  horizonCount,
  postLaunchActive,
  agents,
  onTogglePostLaunch,
  onOpenMaterial,
  onRunAgent,
  onOpenEnterprise,
}: BriefDelegateSurfaceProps) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      <div className="dra-divider-head">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="dra-section-label">决策简报 · 委派构建 · 上线价值闭环</span>
            <span className="dra-tag dra-tag-mock">虚构案例引文</span>
          </div>
          <h1 className="dra-h1">
            一期 {stats.totalWeeks} 周上线「15 分钟升级防漏」，长周期重构转入二期蓄力
          </h1>
        </div>

        <button
          type="button"
          className={postLaunchActive ? 'dra-btn dra-btn-soft-sage' : 'dra-btn'}
          onClick={onTogglePostLaunch}
        >
          {postLaunchActive ? '✓ 已开启上线 3 周实绩回流' : '模拟上线 3 周后实绩回流'}
        </button>
      </div>

      {postLaunchActive && (
        <div className="dra-card dra-card-sage" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, fontWeight: 600, color: 'var(--dra-sage)' }}>
              <IconActivity size={15} />
              上线第 3 周实绩回流（持续价值发现）
            </span>
            <span className="dra-tag dra-tag-mock">概念演示 · 指标回流</span>
          </div>

          <div className="dra-grid-3 dra-tabular" style={{ fontSize: 12 }}>
            <div className="dra-card" style={{ padding: 10 }}>
              <div style={{ color: 'var(--dra-muted)' }}>滞留降幅（预期与演示结果）</div>
              <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--dra-sage)', marginTop: 3 }}>55% → 模拟 58.4%</div>
            </div>
            <div className="dra-card" style={{ padding: 10 }}>
              <div style={{ color: 'var(--dra-muted)' }}>大促日一线反馈</div>
              <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--dra-amber)', marginTop: 3 }}>误提醒率升至 14%</div>
            </div>
            <div className="dra-card" style={{ padding: 10 }}>
              <div style={{ color: 'var(--dra-muted)' }}>AI 主动识别新机会</div>
              <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--dra-teal)', marginTop: 3 }}>触发二期动态阈值</div>
            </div>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, fontSize: 12 }}>
            <span>示例信号：大促日订单涌入导致固定 15 分钟阈值产生误报，值得纳入二期「异常预测模型」探索。</span>
            <button
              type="button"
              onClick={onOpenEnterprise}
              style={{ border: 'none', background: 'transparent', color: 'var(--dra-plum)', fontWeight: 600, cursor: 'pointer', padding: 0 }}
            >
              查看跨客户产品化雷达 →
            </button>
          </div>
        </div>
      )}

      <div style={{ borderLeft: '2px solid var(--dra-indigo)', paddingLeft: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <p style={{ margin: 0, fontSize: 14.5, fontWeight: 500, lineHeight: 1.75 }}>
          一期投入 ¥{stats.totalCost} 万（{stats.totalWeeks} 周），复用只读轮询连接器与企微 15 分钟升级卡片，在不触碰财务双人复核红线的前提下预计年化止损 ¥{stats.annualWan} 万；其余 {horizonCount} 项长周期能力转入后台探索轨持续蓄力。
        </p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          <button type="button" className="dra-cite-pill" onClick={() => onOpenMaterial('m_csv')}>
            细分计时表·460分
          </button>
          <button type="button" className="dra-cite-pill calc" onClick={() => onOpenMaterial('m_csv')}>
            沙盘估算·¥{stats.annualWan}万/年
          </button>
          <button type="button" className="dra-cite-pill" onClick={() => onOpenMaterial('m_sla')}>
            合规红线·本地锁定
          </button>
        </div>
      </div>

      <div className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>多 Agent 研发协作与成果回流</span>
            <span className="dra-tag dra-tag-mock">概念演示 · 委派契约</span>
          </div>
          <span style={{ fontSize: 11, color: 'var(--dra-muted)' }}>自动携带业务上下文与合规红线</span>
        </div>

        <div className="dra-grid-3">
          {agents.map((ag) => (
            <div
              key={ag.id}
              className="dra-card"
              style={{
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 10,
                borderColor: ag.status === 'done' ? 'rgba(46, 111, 86, 0.35)' : undefined,
              }}
            >
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                  <span style={{ fontSize: 12.5, fontWeight: 600 }}>{ag.name}</span>
                  {ag.status === 'done' && <span className="dra-tag dra-tag-real">已回流</span>}
                </div>
                <p style={{ margin: '6px 0 0', fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                  {ag.status === 'done' ? ag.output : ag.task}
                </p>
              </div>
              <button
                type="button"
                className={ag.status === 'done' ? 'dra-btn dra-btn-soft-sage dra-btn-full' : 'dra-btn dra-btn-soft-indigo dra-btn-full'}
                onClick={() => onRunAgent(ag.id)}
              >
                {ag.status === 'done' ? '查看回流成果' : '一键带上下文委派'}
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
