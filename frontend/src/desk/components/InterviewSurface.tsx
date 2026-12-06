import { IconSparkles } from '../icons';
import type { InterviewGroup } from '../types';

interface InterviewSurfaceProps {
  interviews: InterviewGroup[];
  fogCleared: boolean;
  onClearFog: () => void;
}

export function InterviewSurface({
  interviews,
  fogCleared,
  onClearFog,
}: InterviewSurfaceProps) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="dra-divider-head">
        <div>
          <span className="dra-section-label">定向访谈准备 · 直指业务迷雾</span>
          <h1 className="dra-h1">按受访角色分组的调研提纲</h1>
        </div>
        {!fogCleared ? (
          <button type="button" className="dra-btn dra-btn-indigo" onClick={onClearFog}>
            <IconSparkles size={14} />
            <span>导入访谈转写并生长后续视图</span>
          </button>
        ) : (
          <span className="dra-tag dra-tag-real">访谈已回流 · 后续视图已生长</span>
        )}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {interviews.map((group) => (
          <div key={group.id} className="dra-card dra-card-desk" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 13.5, fontWeight: 600 }}>{group.role}</span>
                <span className="dra-tag dra-tag-amber">解开：{group.target}</span>
              </div>
              <span style={{ fontSize: 11.5, color: group.done ? 'var(--dra-sage)' : 'var(--dra-muted)', fontWeight: group.done ? 600 : 400 }}>
                {group.done ? '✓ 已访谈' : '待访谈'}
              </span>
            </div>
            <ol style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, lineHeight: 1.65 }}>
              {group.questions.map((q, idx) => (
                <li key={idx}>{q}</li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </div>
  );
}
