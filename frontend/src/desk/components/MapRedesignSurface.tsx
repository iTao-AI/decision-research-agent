import { IconPlay, IconSparkles } from '../icons';
import type { MapViewMode, ProcessNode } from '../types';

interface MapRedesignSurfaceProps {
  nodes: ProcessNode[];
  selectedNodeId: string;
  mapView: MapViewMode;
  fogCleared: boolean;
  rehearsalStep: number;
  onSelectNode: (id: string) => void;
  onChangeMapView: (mode: MapViewMode) => void;
  onClearFog: () => void;
  onStartRehearsal: () => void;
  onNextRehearsal: () => void;
  onOpenInterview: () => void;
}

export function MapRedesignSurface({
  nodes,
  selectedNodeId,
  mapView,
  fogCleared,
  rehearsalStep,
  onSelectNode,
  onChangeMapView,
  onClearFog,
  onStartRehearsal,
  onNextRehearsal,
  onOpenInterview,
}: MapRedesignSurfaceProps) {
  const isToBe = mapView === 'tobe';
  const selected = nodes.find((n) => n.id === selectedNodeId) ?? nodes[0];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="dra-divider-head">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="dra-section-label">隐形业务与技术心智</span>
            {isToBe ? (
              <span className="dra-tag dra-tag-mock">业务改造沙盘 · 概念演示</span>
            ) : (
              <span className="dra-tag dra-tag-mock">虚构计时样本</span>
            )}
          </div>
          <h1 className="dra-h1">
            华东履约中心：{isToBe ? '目标改造流程与人机分工' : '现状脉络与业务迷雾'}
          </h1>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <div className="dra-seg" role="tablist" aria-label="现状与改造视图切换">
            <button
              type="button"
              role="tab"
              aria-selected={!isToBe}
              className={`dra-seg-btn ${!isToBe ? 'active' : ''}`}
              onClick={() => onChangeMapView('asis')}
            >
              现状 As-Is
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={isToBe}
              className={`dra-seg-btn ${isToBe ? 'active-indigo' : ''}`}
              onClick={() => onChangeMapView('tobe')}
            >
              改造 To-Be
            </button>
          </div>

          {!fogCleared && !isToBe && (
            <button type="button" className="dra-btn dra-btn-indigo" onClick={onClearFog}>
              <IconSparkles size={14} />
              <span>模拟访谈回流</span>
            </button>
          )}

          {isToBe && (
            <button type="button" className="dra-btn dra-btn-sage" onClick={onStartRehearsal}>
              <IconPlay size={13} />
              <span>预演 ORD-106</span>
            </button>
          )}
        </div>
      </div>

      {isToBe && rehearsalStep >= 0 && nodes[rehearsalStep] && (
        <div
          className="dra-card dra-card-indigo"
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}
        >
          <div className="dra-tabular" style={{ fontSize: 12.5, fontWeight: 500 }}>
            <span style={{ color: 'var(--dra-indigo)', fontWeight: 600, marginRight: 6 }}>
              场景预演 [{rehearsalStep + 1}/{nodes.length}]
            </span>
            {nodes[rehearsalStep].rehearsal}
          </div>
          <button type="button" className="dra-btn dra-btn-indigo" onClick={onNextRehearsal}>
            {rehearsalStep < nodes.length - 1 ? '下一步 →' : '完成预演 ✓'}
          </button>
        </div>
      )}

      <div className="dra-grid-2">
        {nodes.map((n, idx) => {
          const isSelected = n.id === selected.id;
          const isReh = isToBe && rehearsalStep === idx;

          let toneClass = 'dra-card';
          if (!isToBe) {
            if (n.status === 'fog') toneClass = 'dra-node-fog';
            else if (n.status === 'heat') toneClass = 'dra-card dra-card-amber';
            else if (n.status === 'locked') toneClass = 'dra-card dra-card-sage';
          } else {
            if (n.tobeRole.includes('AI')) toneClass = 'dra-card dra-card-indigo';
            else if (n.tobeRole.includes('人工拍板')) toneClass = 'dra-card dra-card-sage';
          }

          return (
            <button
              key={n.id}
              type="button"
              onClick={() => onSelectNode(n.id)}
              className={`dra-node-btn ${toneClass} ${isReh ? 'dra-node-rehearsal' : isSelected ? 'dra-node-selected' : ''}`}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                <span style={{ fontSize: 10.5, fontFamily: 'var(--dra-mono)', color: 'var(--dra-light)' }}>
                  STEP {n.step}
                </span>
                {!isToBe && n.status === 'fog' && <span className="dra-tag dra-tag-ink">迷雾</span>}
                {!isToBe && n.status === 'heat' && <span className="dra-tag dra-tag-amber">瓶颈</span>}
                {isToBe && <span className="dra-tag dra-tag-mock">{n.tobeTag}</span>}
              </div>

              <div>
                <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--dra-ink)' }}>{n.title}</div>
                <div style={{ fontSize: 11.5, color: 'var(--dra-muted)', marginTop: 2 }}>
                  {isToBe ? n.tobeRole : n.owner}
                </div>
              </div>

              <div
                className="dra-tabular"
                style={{
                  fontSize: 11.5,
                  padding: '4px 8px',
                  borderRadius: 6,
                  background: isToBe
                    ? n.tobeRole.includes('AI')
                      ? 'var(--dra-indigo-soft)'
                      : 'var(--dra-sage-soft)'
                    : n.status === 'heat' || n.status === 'fog'
                      ? 'var(--dra-amber-soft)'
                      : n.status === 'locked'
                        ? 'var(--dra-sage-soft)'
                        : 'var(--dra-desk)',
                  color: isToBe
                    ? n.tobeRole.includes('AI')
                      ? 'var(--dra-indigo)'
                      : 'var(--dra-sage)'
                    : n.status === 'heat' || n.status === 'fog'
                      ? 'var(--dra-amber)'
                      : n.status === 'locked'
                        ? 'var(--dra-sage)'
                        : 'var(--dra-muted)',
                  fontWeight: 500,
                }}
              >
                {isToBe ? n.tobeRole : n.metric}
              </div>
            </button>
          );
        })}
      </div>

      <div className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ fontSize: 14, fontWeight: 600 }}>
            环节 {selected.step} · {selected.title}
          </div>
          <span style={{ fontSize: 11.5, color: 'var(--dra-muted)' }}>关联系统：{selected.system}</span>
        </div>
        <p style={{ margin: 0, fontSize: 13, lineHeight: 1.65, color: 'var(--dra-ink)' }}>
          {isToBe ? selected.tobeDesc : selected.detail}
        </p>
        <div
          style={{
            paddingTop: 10,
            borderTop: '1px solid var(--dra-border-subtle)',
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            fontSize: 12,
          }}
        >
          <span style={{ color: 'var(--dra-muted)' }}>
            <strong style={{ color: 'var(--dra-ink)' }}>技术与接口认知：</strong>
            {selected.techNote}
          </span>
          {!isToBe && selected.status === 'fog' && (
            <button
              type="button"
              onClick={onOpenInterview}
              style={{ border: 'none', background: 'transparent', color: 'var(--dra-indigo)', fontWeight: 500, cursor: 'pointer', padding: 0 }}
            >
              查看拟好的访谈提纲 →
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
