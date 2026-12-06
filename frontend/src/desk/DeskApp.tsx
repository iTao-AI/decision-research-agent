import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import './desk.css';
import { BriefDelegateSurface } from './components/BriefDelegateSurface';
import { ColdStartIntakeView } from './components/ColdStartIntakeView';
import { EnterpriseRadarView } from './components/EnterpriseRadarView';
import { InterviewSurface } from './components/InterviewSurface';
import { LeftContextRail } from './components/LeftContextRail';
import { MapRedesignSurface } from './components/MapRedesignSurface';
import { RightPartnerRail } from './components/RightPartnerRail';
import { ScopeSandboxSurface } from './components/ScopeSandboxSurface';
import { computePhase1Stats, createInitialDeskState } from './data/mockSeed';
import {
  IconClose,
  IconCompass,
  IconCopy,
  IconFileCheck,
  IconGitBranch,
  IconLayers,
  IconLock,
  IconMic,
  IconPanelLeft,
  IconPanelRight,
  IconPlus,
  IconSend,
  IconSliders,
} from './icons';
import {
  delegateToSpecialistAgent,
  submitColdStartIntake,
  triggerHorizonExploration,
} from './services/deskAdapter';
import type { DeskState, MapViewMode, SandboxParams, ScopeLane, WorkSurfaceId } from './types';

interface ModalState {
  title: string;
  subtitle: string;
  body: string;
}

interface ToastState {
  text: string;
  tone: 'ink' | 'sage' | 'indigo' | 'teal' | 'plum';
}

const compactLayout = '(max-width: 900px)';

function readCompactLayout() {
  return window.matchMedia?.(compactLayout).matches ?? false;
}

function subscribeCompactLayout(onChange: () => void) {
  const query = window.matchMedia?.(compactLayout);
  query?.addEventListener('change', onChange);
  return () => query?.removeEventListener('change', onChange);
}

export function DeskApp() {
  const [state, setState] = useState<DeskState>(() => createInitialDeskState());
  const [modal, setModal] = useState<ModalState | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [compactRail, setCompactRail] = useState<'left' | 'right' | null>(null);
  const compact = useSyncExternalStore(subscribeCompactLayout, readCompactLayout);
  const demoRevision = useRef(0);
  const leftVisible = compact ? compactRail === 'left' : state.leftOpen;
  const rightVisible = compact ? compactRail === 'right' : state.rightOpen;

  const openRightRail = (rightTab: 'spotlight' | 'horizon', activeMaterialId?: string) => {
    if (compact) setCompactRail('right');
    setState((prev) => ({ ...prev, rightTab, rightOpen: true, activeMaterialId: activeMaterialId ?? prev.activeMaterialId }));
  };

  const closeRightRail = () => {
    if (compact) setCompactRail(null);
    else setState((prev) => ({ ...prev, rightOpen: false }));
  };

  const notify = (text: string, tone: ToastState['tone'] = 'ink') => {
    setToast({ text, tone });
  };

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const stats = useMemo(() => computePhase1Stats(state), [state]);
  const horizonItems = useMemo(
    () => state.scopeItems.filter((item) => item.lane === 'horizon'),
    [state.scopeItems]
  );

  const handleClearFog = () => {
    if (state.fogCleared) return;
    setState((prev) => ({
      ...prev,
      fogCleared: true,
      grownSurfaces: ['map', 'interview', 'sandbox', 'brief'],
      nodes: prev.nodes.map((n) =>
        n.id === 'n_handoff'
          ? {
              ...n,
              status: 'solid',
              owner: '早/午班值班员（已核实）',
              metric: '根因：无主队列',
              detail:
                '访谈证实：早班离岗仅发群消息，午班未刷到；IT 确认 ERP 支持只读接口轮询，2 周即可上线企微 15 分钟升级提醒。',
            }
          : n
      ),
      interviews: prev.interviews.map((iq) => ({ ...iq, done: true })),
      materials: [
        {
          id: 'm_int',
          title: '午间换班与 IT 访谈转写.txt',
          meta: '刚回流 · 已点亮迷雾',
          type: 'text',
          locked: false,
          content:
            '值班主管：交接全靠群消息容易漏看。\nIT 架构师：ERP 支持每 5 分钟只读轮询，企微机器人 2 周可上线。',
        },
        ...prev.materials,
      ],
    }));
    notify('迷雾已点亮！顶栏已生长出「范围与商技沙盘」和「决策、委派与实绩」', 'sage');
  };

  const handleSetLane = (itemId: string, lane: ScopeLane) => {
    setState((prev) => {
      const nextHorizon = { ...prev.horizonDetails };
      if (lane === 'horizon' && !nextHorizon[itemId]) {
        nextHorizon[itemId] = {
          status: 'seeded',
          label: '刚转入二期蓄力',
          notes: '已同步继承一期上下文与技术约束。',
        };
      }
      return {
        ...prev,
        scopeItems: prev.scopeItems.map((it) => (it.id === itemId ? { ...it, lane } : it)),
        horizonDetails: nextHorizon,
      };
    });
    notify(lane === 'horizon' ? '已转入二期探索轨，不干扰一期上线' : '已更新需求范围分期', lane === 'horizon' ? 'teal' : 'indigo');
  };

  const handleUpdateSandbox = (patch: Partial<SandboxParams>) => {
    setState((prev) => ({ ...prev, sandbox: { ...prev.sandbox, ...patch } }));
  };

  const handleRunAgent = async (agentId: string) => {
    const target = state.agents.find((a) => a.id === agentId);
    if (!target) return;
    if (target.status === 'done') {
      setModal({
        title: `${target.name} 回流成果`,
        subtitle: '基于华东履约虚构案例的预设成果',
        body: `# ${target.name} 回流报告（概念演示 · Mock）\n\n任务：${target.task}\n结果：${target.output}`,
      });
      return;
    }
    const revision = demoRevision.current;
    setState((prev) => ({ ...prev, aiBusyText: `正在模拟委派给 ${target.name}…` }));
    await delegateToSpecialistAgent(agentId);
    if (revision !== demoRevision.current) return;
    setState((prev) => ({
      ...prev,
      aiBusyText: null,
      agents: prev.agents.map((a) => (a.id === agentId ? { ...a, status: 'done' } : a)),
    }));
    notify(`${target.name} 成果已回流至案头`, 'sage');
  };

  const handleRunHorizonAgent = async (itemId: string) => {
    const current = state.horizonDetails[itemId];
    if (current?.status === 'ready') {
      notify('已演示升格为二期案头', 'sage');
      return;
    }
    const revision = demoRevision.current;
    setState((prev) => ({ ...prev, aiBusyText: '正在模拟后台 PoC Agent 预研…' }));
    const result = await triggerHorizonExploration();
    if (revision !== demoRevision.current) return;
    setState((prev) => ({
      ...prev,
      aiBusyText: null,
      horizonDetails: { ...prev.horizonDetails, [itemId]: result },
    }));
    notify('探索轨预研完成，已进入二期就绪态', 'teal');
  };

  const handleColdStartSubmit = () => {
    const res = submitColdStartIntake();
    setState((prev) => ({
      ...prev,
      world: 'desk',
      chatLog: [...prev.chatLog, { role: 'ai', text: res.summary }],
    }));
    notify('已演示立题，返回示例案头', 'indigo');
  };

  const handleSendChat = (text: string) => {
    let reply = '基于固定案例的演示回复：';
    if (text.includes('技术') || text.includes('方案') || text.includes('预算')) {
      reply += '建议点开「范围与商技沙盘」：用 2 周只读轮询方案可在预算内回本，同时把 ERP 审批重构稳妥放进二期蓄力轨。';
    } else if (text.includes('上线') || text.includes('实绩') || text.includes('反馈')) {
      reply += '你可以进入「决策、委派与实绩」页开启模拟实绩回流，查看示例中的 58.4% 降幅和二期机会。';
    } else {
      reply += '你可以切换「改造 To-Be」预演 ORD-106 在新流程中的耗时变化，或进入「跨客产品化雷达」查看跨客户复用资产。';
    }
    setState((prev) => ({
      ...prev,
      chatLog: [...prev.chatLog, { role: 'user', text }, { role: 'ai', text: reply }],
    }));
  };

  const handleOpenExport = () => {
    const p1Lines = state.scopeItems
      .filter((i) => i.lane === 'p1')
      .map((i) => `- ${i.title}（${i.reuse}）`)
      .join('\n');
    const hzLines = horizonItems.map((i) => `- ${i.title}`).join('\n') || '- 无';
    setModal({
      title: 'DRA 全周期交付摘要（一期 + 二期蓄力）',
      subtitle: '概念演示 · Mock · 虚构案例交付样稿',
      body: `# 华东履约中心 · AI 落地共创交付包（概念演示 · Mock）\n\n## 一期主航道（${stats.p1Count} 项 · ${stats.totalWeeks} 周 · ¥${stats.totalCost} 万）\n${p1Lines}\n- 模拟预估年化止损：¥${stats.annualWan} 万 ｜ 模拟回本周期：${stats.paybackDays} 天\n\n## 二期后台探索轨（${horizonItems.length} 项并行蓄力）\n${hzLines}\n\n所列材料、金额、实绩与委派均为虚构演示。真实项目材料可从本地证据入口回读。`,
    });
  };

  const handleCopyModal = async () => {
    if (!modal) return;
    try {
      await navigator.clipboard.writeText(modal.body);
      notify('已复制到剪贴板', 'sage');
    } catch {
      notify('复制失败。可选中内容手动复制。');
    }
  };

  const surfaceDefs: Array<{ id: WorkSurfaceId; label: string; badge: string }> = [
    { id: 'map', label: '认知与改造', badge: state.fogCleared ? 'As-Is/To-Be' : '1 迷雾' },
    { id: 'interview', label: '访谈准备', badge: state.fogCleared ? '已回流' : '2 角色' },
    { id: 'sandbox', label: '范围与商技沙盘', badge: '概念演示' },
    { id: 'brief', label: '决策、委派与实绩', badge: state.postLaunchActive ? '已上线' : '可交接' },
  ];

  return (
    <div className="dra-root">
      <header className="dra-topbar">
        <div className="dra-topbar-group">
          <button
            type="button"
            className="dra-icon-btn"
            title="展开/收起左侧栏"
            aria-expanded={state.world === 'desk' && leftVisible}
            onClick={() => {
              if (compact) setCompactRail(leftVisible ? null : 'left');
              else setState((prev) => ({ ...prev, leftOpen: !prev.leftOpen }));
            }}
          >
            <IconPanelLeft size={16} />
          </button>

          <div className="dra-brand">
            <div className="dra-logo">D</div>
            <span className="dra-brand-title">DRA</span>
            <span className="dra-version-chip">Vision v4</span>
          </div>
          <span className="dra-tag dra-tag-mock">概念演示 · Mock</span>

          <div className="dra-seg" role="navigation" aria-label="主视图切换">
            <button
              type="button"
              className={`dra-seg-btn ${state.world === 'desk' ? 'active' : ''}`}
              onClick={() => setState((prev) => ({ ...prev, world: 'desk' }))}
            >
              华东履约案头
            </button>
            <button
              type="button"
              className={`dra-seg-btn ${state.world === 'enterprise' ? 'active' : ''}`}
              onClick={() => setState((prev) => ({ ...prev, world: 'enterprise' }))}
            >
              <IconLayers size={13} />
              <span>跨客产品化雷达</span>
            </button>
            <button
              type="button"
              className={`dra-seg-btn ${state.world === 'intake' ? 'active' : ''}`}
              onClick={() => setState((prev) => ({ ...prev, world: 'intake' }))}
            >
              <IconPlus size={13} />
              <span>接手新业务</span>
            </button>
          </div>

          {state.aiBusyText && (
            <div className="dra-tag dra-tag-indigo">
              <span className="dra-pulse" />
              <span>{state.aiBusyText}</span>
            </div>
          )}
        </div>

        <div className="dra-topbar-group">
          <a className="dra-btn" href="/desk?view=local">
            <IconLock size={13} />
            <span>本地证据</span>
          </a>
          <button
            type="button"
            className="dra-btn"
            onClick={() => {
              setState((prev) => ({
                ...prev,
                world: 'desk',
                grownSurfaces: ['map', 'interview', 'sandbox', 'brief'],
              }));
              notify('已展开全周期 4 态工作视图', 'indigo');
            }}
          >
            <IconCompass size={14} />
            <span>{state.grownSurfaces.length >= 4 ? '全周期视图已展开' : '展开全周期视图'}</span>
          </button>

          <button type="button" className="dra-btn dra-btn-ink" onClick={handleOpenExport}>
            <IconSend size={13} />
            <span>交付 / 导出</span>
          </button>

          <button
            type="button"
            className="dra-icon-btn"
            title="展开/收起主动搭档"
            aria-expanded={state.world === 'desk' && rightVisible}
            onClick={() => {
              if (compact) setCompactRail(rightVisible ? null : 'right');
              else setState((prev) => ({ ...prev, rightOpen: !prev.rightOpen }));
            }}
          >
            <IconPanelRight size={16} />
          </button>
        </div>
      </header>

      <div className="dra-body">
        {state.world === 'desk' && leftVisible && (
          <LeftContextRail
            materials={state.materials}
            patternApplied={state.patternApplied}
            horizonItems={horizonItems}
            horizonDetails={state.horizonDetails}
            onOpenMaterial={(materialId) => openRightRail('spotlight', materialId)}
            onApplyPattern={() => {
              setState((prev) => ({ ...prev, patternApplied: true }));
              notify('已标记为套用 MKE 示例模式', 'plum');
            }}
            onOpenHorizon={() => openRightRail('horizon')}
          />
        )}

        <main className="dra-main">
          {state.world === 'desk' && (
            <div className="dra-container">
              <div className="dra-surface-bar">
                <div className="dra-surface-tabs" role="tablist" aria-label="按需生长的工作视图">
                  {surfaceDefs
                    .filter((d) => state.grownSurfaces.includes(d.id))
                    .map((d) => {
                      const active = state.activeSurface === d.id;
                      const icon =
                        d.id === 'map' ? (
                          <IconGitBranch size={14} />
                        ) : d.id === 'interview' ? (
                          <IconMic size={14} />
                        ) : d.id === 'sandbox' ? (
                          <IconSliders size={14} />
                        ) : (
                          <IconFileCheck size={14} />
                        );
                      return (
                        <button
                          key={d.id}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          className={`dra-surface-tab ${active ? 'active' : ''}`}
                          onClick={() => setState((prev) => ({ ...prev, activeSurface: d.id }))}
                        >
                          {icon}
                          <span>{d.label}</span>
                          <span className={d.id === 'map' && !state.fogCleared ? 'dra-tag dra-tag-amber' : 'dra-tag dra-tag-indigo'}>
                            {d.badge}
                          </span>
                        </button>
                      );
                    })}
                </div>
                <span style={{ fontSize: 11.5, color: 'var(--dra-light)' }}>
                  视图按需生长 · 华东履约虚构案例
                </span>
              </div>

              <article className="dra-paper">
                {state.activeSurface === 'map' && (
                  <MapRedesignSurface
                    nodes={state.nodes}
                    selectedNodeId={state.selectedNodeId}
                    mapView={state.mapView}
                    fogCleared={state.fogCleared}
                    rehearsalStep={state.rehearsalStep}
                    onSelectNode={(selectedNodeId) => setState((prev) => ({ ...prev, selectedNodeId }))}
                    onChangeMapView={(mapView: MapViewMode) =>
                      setState((prev) => ({ ...prev, mapView, rehearsalStep: -1 }))
                    }
                    onClearFog={handleClearFog}
                    onStartRehearsal={() =>
                      setState((prev) => ({ ...prev, rehearsalStep: 0, selectedNodeId: prev.nodes[0].id }))
                    }
                    onNextRehearsal={() => {
                      if (state.rehearsalStep < state.nodes.length - 1) {
                        const next = state.rehearsalStep + 1;
                        setState((prev) => ({
                          ...prev,
                          rehearsalStep: next,
                          selectedNodeId: prev.nodes[next].id,
                        }));
                      } else {
                        setState((prev) => ({ ...prev, rehearsalStep: -1 }));
                        notify('ORD-106 场景预演完成：总耗时从 98 分降至 23 分', 'sage');
                      }
                    }}
                    onOpenInterview={() => setState((prev) => ({ ...prev, activeSurface: 'interview' }))}
                  />
                )}

                {state.activeSurface === 'interview' && (
                  <InterviewSurface
                    interviews={state.interviews}
                    fogCleared={state.fogCleared}
                    onClearFog={handleClearFog}
                  />
                )}

                {state.activeSurface === 'sandbox' && (
                  <ScopeSandboxSurface
                    stats={stats}
                    horizonCount={horizonItems.length}
                    sandbox={state.sandbox}
                    scopeItems={state.scopeItems}
                    onSetLane={handleSetLane}
                    onUpdateSandbox={handleUpdateSandbox}
                    onGoToBrief={() => setState((prev) => ({ ...prev, activeSurface: 'brief' }))}
                  />
                )}

                {state.activeSurface === 'brief' && (
                  <BriefDelegateSurface
                    stats={stats}
                    horizonCount={horizonItems.length}
                    postLaunchActive={state.postLaunchActive}
                    agents={state.agents}
                    onTogglePostLaunch={() => {
                      const next = !state.postLaunchActive;
                      setState((prev) => ({ ...prev, postLaunchActive: next }));
                      if (next) notify('已接入上线 3 周模拟实绩，并识别大促动态阈值二期机会', 'sage');
                    }}
                    onOpenMaterial={(materialId) => openRightRail('spotlight', materialId)}
                    onRunAgent={handleRunAgent}
                    onOpenEnterprise={() => setState((prev) => ({ ...prev, world: 'enterprise' }))}
                  />
                )}
              </article>

              <footer style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, color: 'var(--dra-light)', padding: '0 4px 16px' }}>
                <span>DRA Vision v4 · 业务认知 → 改造预演 → 范围商技沙盘 → 多 Agent 协作 → 跨客产品化</span>
                <button
                  type="button"
                  onClick={() => {
                    demoRevision.current += 1;
                    setCompactRail(null);
                    setState(createInitialDeskState());
                    notify('已重置演示状态');
                  }}
                  style={{ border: 'none', background: 'transparent', color: 'inherit', cursor: 'pointer' }}
                >
                  重置演示
                </button>
              </footer>
            </div>
          )}

          {state.world === 'enterprise' && (
            <EnterpriseRadarView
              candidates={state.enterpriseCandidates}
              onPromoteCandidate={(id) => {
                setState((prev) => ({
                  ...prev,
                  enterpriseCandidates: prev.enterpriseCandidates.map((c) =>
                    c.id === id ? { ...c, promoted: true } : c
                  ),
                }));
                notify('已立项为公司标准产品能力', 'plum');
              }}
              onBackToDesk={() => setState((prev) => ({ ...prev, world: 'desk' }))}
            />
          )}

          {state.world === 'intake' && (
            <ColdStartIntakeView
              onSubmitIntake={handleColdStartSubmit}
              onBackToDesk={() => setState((prev) => ({ ...prev, world: 'desk' }))}
            />
          )}
        </main>

        {state.world === 'desk' && rightVisible && (
          <RightPartnerRail
            activeTab={state.rightTab}
            fogCleared={state.fogCleared}
            materials={state.materials}
            activeMaterialId={state.activeMaterialId}
            horizonItems={horizonItems}
            horizonDetails={state.horizonDetails}
            chatLog={state.chatLog}
            onChangeTab={(rightTab) => setState((prev) => ({ ...prev, rightTab }))}
            onClose={closeRightRail}
            onClearFog={handleClearFog}
            onOpenToBeRehearsal={() => {
              if (compact) setCompactRail(null);
              setState((prev) => ({
                ...prev,
                activeSurface: 'map',
                mapView: 'tobe',
                rehearsalStep: 0,
                selectedNodeId: prev.nodes[0].id,
              }));
            }}
            onOpenEnterprise={() => setState((prev) => ({ ...prev, world: 'enterprise' }))}
            onRunHorizonAgent={handleRunHorizonAgent}
            onSendChat={handleSendChat}
          />
        )}
      </div>

      {modal && (
        <div
          className="dra-modal-backdrop"
          role="dialog"
          aria-label={modal.title}
          aria-modal="true"
          onKeyDown={(event) => { if (event.key === 'Escape') setModal(null); }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setModal(null);
          }}
        >
          <div className="dra-modal">
            <div style={{ padding: '14px 18px', borderBottom: '1px solid var(--dra-border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <div style={{ fontSize: 14.5, fontWeight: 600 }}>{modal.title}</div>
                <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>{modal.subtitle}</div>
              </div>
              <button type="button" className="dra-icon-btn" aria-label="关闭弹窗" autoFocus onClick={() => setModal(null)}>
                <IconClose size={15} />
              </button>
            </div>
            <div style={{ padding: 18, display: 'flex', flexDirection: 'column', gap: 12 }}>
              <pre className="dra-pre">{modal.body}</pre>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="button" className="dra-btn dra-btn-ink" onClick={handleCopyModal}>
                  <IconCopy size={13} />
                  <span>复制内容</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {toast && <div className={`dra-toast ${toast.tone}`} role="status">{toast.text}</div>}
    </div>
  );
}

export default DeskApp;
