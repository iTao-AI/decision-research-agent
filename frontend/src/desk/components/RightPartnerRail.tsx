import { type FormEvent, useState } from 'react';
import { IconArrowUp, IconClose } from '../icons';
import type { ChatMessage, DeskMaterial, HorizonMeta, RightRailTab, ScopeItem } from '../types';

interface RightPartnerRailProps {
  activeTab: RightRailTab;
  fogCleared: boolean;
  materials: DeskMaterial[];
  activeMaterialId: string;
  horizonItems: ScopeItem[];
  horizonDetails: Record<string, HorizonMeta>;
  chatLog: ChatMessage[];
  onChangeTab: (tab: RightRailTab) => void;
  onClose: () => void;
  onClearFog: () => void;
  onOpenToBeRehearsal: () => void;
  onOpenEnterprise: () => void;
  onRunHorizonAgent: (itemId: string) => void;
  onSendChat: (text: string) => void;
}

export function RightPartnerRail({
  activeTab,
  fogCleared,
  materials,
  activeMaterialId,
  horizonItems,
  horizonDetails,
  chatLog,
  onChangeTab,
  onClose,
  onClearFog,
  onOpenToBeRehearsal,
  onOpenEnterprise,
  onRunHorizonAgent,
  onSendChat,
}: RightPartnerRailProps) {
  const [input, setInput] = useState('');

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;
    onSendChat(trimmed);
    setInput('');
  };

  const activeMat = materials.find((m) => m.id === activeMaterialId) ?? materials[0];
  const partnerCount = fogCleared ? 2 : 3;

  return (
    <aside className="dra-right-rail" aria-label="主动搭档与证据透视抽屉">
      <div className="dra-rtabs">
        <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <button
            type="button"
            className={`dra-rtab-btn ${activeTab === 'partner' ? 'active' : ''}`}
            onClick={() => onChangeTab('partner')}
          >
            <span>主动搭档</span>
            <span className="dra-tag dra-tag-indigo dra-tabular" style={{ padding: '0 5px', fontSize: 10 }}>
              {partnerCount}
            </span>
          </button>
          <button
            type="button"
            className={`dra-rtab-btn ${activeTab === 'spotlight' ? 'active' : ''}`}
            onClick={() => onChangeTab('spotlight')}
          >
            原文透视
          </button>
          <button
            type="button"
            className={`dra-rtab-btn ${activeTab === 'horizon' ? 'active' : ''}`}
            onClick={() => onChangeTab('horizon')}
          >
            <span>探索轨</span>
            <span style={{ width: 6, height: 6, borderRadius: 9999, background: 'var(--dra-teal)' }} />
          </button>
        </div>
        <button type="button" className="dra-icon-btn" onClick={onClose} title="收起抽屉">
          <IconClose size={15} />
        </button>
      </div>

      <div className="dra-rail-scroll">
        {activeTab === 'partner' && (
          <>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {!fogCleared && (
                <div className="dra-card dra-card-indigo" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <span style={{ fontSize: 10.5, fontWeight: 600, color: 'var(--dra-indigo)' }}>替你发问</span>
                  <div style={{ fontSize: 12.5, fontWeight: 600 }}>点亮「午间换班交接」迷雾</div>
                  <p style={{ margin: 0, fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                    导入访谈转写后，案头将自动生长出「范围与商技沙盘」与「决策委派台」。
                  </p>
                  <div>
                    <button type="button" className="dra-btn dra-btn-indigo" onClick={onClearFog}>
                      模拟访谈回流
                    </button>
                  </div>
                </div>
              )}

              <div className="dra-card dra-card-sage" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <span style={{ fontSize: 10.5, fontWeight: 600, color: 'var(--dra-sage)' }}>改造预演</span>
                <div style={{ fontSize: 12.5, fontWeight: 600 }}>用 ORD-106 在目标流程里走一遍</div>
                <p style={{ margin: 0, fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                  直观对比人机分工前后的耗时变化（98 分钟 → 23 分钟）。
                </p>
                <div>
                  <button type="button" className="dra-btn dra-btn-sage" onClick={onOpenToBeRehearsal}>
                    打开 To-Be 预演
                  </button>
                </div>
              </div>

              <div className="dra-card dra-card-plum" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <span style={{ fontSize: 10.5, fontWeight: 600, color: 'var(--dra-plum)' }}>跨客产品化</span>
                <div style={{ fontSize: 12.5, fontWeight: 600 }}>3 家客户命中同构「无主队列」痛点</div>
                <p style={{ margin: 0, fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.55 }}>
                  已进入全局产品化雷达，可评估抽离为公司标准模块。
                </p>
                <div>
                  <button type="button" className="dra-btn dra-btn-plum" onClick={onOpenEnterprise}>
                    查看跨客雷达
                  </button>
                </div>
              </div>
            </div>

            <div style={{ borderTop: '1px solid var(--dra-border-subtle)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <span className="dra-section-label">自然协作对话</span>
              {chatLog.map((m, idx) => (
                <div
                  key={idx}
                  className="dra-card"
                  style={{
                    padding: 10,
                    fontSize: 12,
                    lineHeight: 1.6,
                    marginLeft: m.role === 'user' ? 20 : 0,
                    marginRight: m.role === 'ai' ? 8 : 0,
                    background: m.role === 'user' ? 'var(--dra-desk)' : 'var(--dra-paper)',
                  }}
                >
                  <div style={{ fontSize: 10.5, fontWeight: 600, color: m.role === 'user' ? 'var(--dra-muted)' : 'var(--dra-indigo)', marginBottom: 3 }}>
                    {m.role === 'user' ? '你' : 'DRA 伙伴 · 模拟'}
                  </div>
                  <div>{m.text}</div>
                </div>
              ))}
            </div>
          </>
        )}

        {activeTab === 'spotlight' && activeMat && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ fontSize: 14, fontWeight: 600 }}>{activeMat.title}</div>
            <div style={{ fontSize: 11.5, color: 'var(--dra-muted)' }}>{activeMat.meta}</div>
            <div>
              <span className="dra-tag dra-tag-mock">
                {activeMat.locked ? '示例隐私标记 · 仅内部' : '虚构案例来源'}
              </span>
            </div>
            <div className="dra-spotlight-box">{activeMat.content}</div>
          </div>
        )}

        {activeTab === 'horizon' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="dra-card dra-card-teal" style={{ fontSize: 12, color: 'var(--dra-teal)', lineHeight: 1.6 }}>
              <strong>双轨探索轨（与范围沙盘实时同步）：</strong>一期克制交付，二期机会在此静默积累并可派发后台 Agent 预研。
            </div>
            {horizonItems.map((item) => {
              const meta = horizonDetails[item.id] ?? {
                status: 'seeded' as const,
                label: '等待派发预研',
                notes: '已自动继承一期上下文与合规红线。',
              };
              return (
                <div key={item.id} className="dra-card" style={{ borderColor: 'rgba(31, 107, 117, 0.25)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ fontSize: 13, fontWeight: 600 }}>{item.title}</span>
                    <span className={meta.status === 'ready' ? 'dra-tag dra-tag-real' : 'dra-tag dra-tag-teal'}>
                      {meta.status === 'ready' ? '沙箱就绪' : '蓄力中'}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: 11.5, color: 'var(--dra-muted)', lineHeight: 1.6 }}>{meta.notes}</p>
                  <button
                    type="button"
                    className={meta.status === 'ready' ? 'dra-btn dra-btn-ink dra-btn-full' : 'dra-btn dra-btn-teal dra-btn-full'}
                    onClick={() => onRunHorizonAgent(item.id)}
                  >
                    {meta.status === 'ready' ? '升格为二期正式案头 →' : '派发后台 PoC Agent 预研'}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {activeTab === 'partner' && (
        <form
          onSubmit={handleSubmit}
          style={{
            padding: 12,
            borderTop: '1px solid var(--dra-border)',
            background: 'rgba(250, 249, 246, 0.6)',
            display: 'flex',
            gap: 8,
          }}
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="自然对话：如“对比方案”或“看上线实绩”…"
            style={{
              flex: 1,
              fontSize: 12.5,
              padding: '8px 10px',
              borderRadius: 8,
              border: '1px solid var(--dra-border)',
              background: 'var(--dra-paper)',
              color: 'var(--dra-ink)',
            }}
          />
          <button type="submit" className="dra-btn dra-btn-indigo" aria-label="发送消息">
            <IconArrowUp size={14} />
          </button>
        </form>
      )}
    </aside>
  );
}
