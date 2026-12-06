import type { EnterpriseCandidate } from '../types';

interface EnterpriseRadarViewProps {
  candidates: EnterpriseCandidate[];
  onPromoteCandidate: (id: string) => void;
  onBackToDesk: () => void;
}

export function EnterpriseRadarView({
  candidates,
  onPromoteCandidate,
  onBackToDesk,
}: EnterpriseRadarViewProps) {
  return (
    <div className="dra-container-wide">
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="dra-section-label" style={{ color: 'var(--dra-plum)' }}>
              企业级复利视角 · MKE 跨客户引擎
            </span>
            <span className="dra-tag dra-tag-mock">概念演示 · 远期规划</span>
          </div>
          <h1 className="dra-h1" style={{ fontSize: 25 }}>跨客户产品化雷达与双轨资源配置</h1>
          <p style={{ margin: '6px 0 0', fontSize: 13.5, color: 'var(--dra-muted)' }}>
            不干扰单客户交付案头，在全局层自动聚类多客户共性需求，推动一次性定制交付演进为公司标准 AI 产品能力。
          </p>
        </div>
        <button type="button" className="dra-btn dra-btn-ink" onClick={onBackToDesk}>
          返回华东履约案头
        </button>
      </div>

      <div className="dra-grid-3 dra-tabular">
        <div className="dra-card">
          <div style={{ fontSize: 12, color: 'var(--dra-muted)' }}>已识别跨客共性机会</div>
          <div style={{ fontSize: 26, fontWeight: 600, color: 'var(--dra-plum)', marginTop: 4 }}>3 项</div>
          <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>覆盖 7 家企业客户的同构痛点</div>
        </div>
        <div className="dra-card">
          <div style={{ fontSize: 12, color: 'var(--dra-muted)' }}>当前研发资源双轨配比</div>
          <div style={{ fontSize: 26, fontWeight: 600, color: 'var(--dra-teal)', marginTop: 4 }}>80% / 20%</div>
          <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>80% 一期保交付 · 20% 探索轨蓄力</div>
        </div>
        <div className="dra-card">
          <div style={{ fontSize: 12, color: 'var(--dra-muted)' }}>内部可复用能力资产</div>
          <div style={{ fontSize: 26, fontWeight: 600, color: 'var(--dra-sage)', marginTop: 4 }}>6 个模块</div>
          <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>平均缩短新客户 PoC 周期 45%</div>
        </div>
      </div>

      <div className="dra-paper" style={{ minHeight: 'auto', padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <h2 style={{ margin: 0, fontSize: 15, fontWeight: 600 }}>跨客户同构需求聚类 → 产品化候选</h2>
          <span style={{ fontSize: 11.5, color: 'var(--dra-muted)' }}>示例规则 · 3 家以上客户命中后评估立项</span>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {candidates.map((c) => (
            <div
              key={c.id}
              className={`dra-card ${c.promoted ? 'dra-card-sage' : 'dra-card-desk'}`}
              style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8 }}>
                <div>
                  <div style={{ fontSize: 14, fontWeight: 600 }}>{c.title}</div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                    {c.clients.map((cl) => (
                      <span key={cl} className="dra-tag dra-tag-mock" style={{ background: 'var(--dra-paper)' }}>
                        {cl}
                      </span>
                    ))}
                  </div>
                </div>
                <span className="dra-tag dra-tag-plum">{c.reuseScore}</span>
              </div>

              <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.65 }}>{c.summary}</p>

              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, fontSize: 12 }}>
                <span style={{ color: 'var(--dra-sage)', fontWeight: 500 }}>{c.estRevenue}</span>
                <button
                  type="button"
                  className={c.promoted ? 'dra-btn dra-btn-soft-sage' : 'dra-btn dra-btn-plum'}
                  onClick={() => onPromoteCandidate(c.id)}
                >
                  {c.promoted ? '✓ 已立项为标准产品模块' : '立项抽离为标准产品能力'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="dra-paper" style={{ minHeight: 'auto', padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
        <h2 style={{ margin: 0, fontSize: 15, fontWeight: 600 }}>已沉淀的可复用研发资产</h2>
        <div className="dra-grid-3" style={{ fontSize: 12.5 }}>
          <div className="dra-card dra-card-desk">
            <div style={{ fontWeight: 600 }}>ERP 只读队列轮询连接器</div>
            <p style={{ margin: '6px 0 0', fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
              已复用 3 次 · 零审批权限侵入，适配金蝶/用友/自研队列。
            </p>
          </div>
          <div className="dra-card dra-card-desk">
            <div style={{ fontWeight: 600 }}>企微/飞书 15 分钟升级卡片</div>
            <p style={{ margin: '6px 0 0', fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
              已复用 4 次 · 支持一键认领回执与超时自动抄送主管。
            </p>
          </div>
          <div className="dra-card dra-card-desk">
            <div style={{ fontWeight: 600 }}>中文受控词与隐私授权守卫</div>
            <p style={{ margin: '6px 0 0', fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
              示例能力 · 保护内部底价与风控文档的处理边界。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
