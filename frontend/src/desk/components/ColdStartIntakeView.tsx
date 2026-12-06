import { useState } from 'react';
import { IconCompass } from '../icons';

interface ColdStartIntakeViewProps {
  onSubmitIntake: () => void;
  onBackToDesk: () => void;
}

export function ColdStartIntakeView({
  onSubmitIntake,
  onBackToDesk,
}: ColdStartIntakeViewProps) {
  const [rawText, setRawText] = useState('');

  const handleSubmit = () => {
    const trimmed = rawText.trim();
    if (!trimmed) return;
    onSubmitIntake();
    setRawText('');
  };

  return (
    <div style={{ maxWidth: 680, margin: '24px auto 0', display: 'flex', flexDirection: 'column', gap: 22 }}>
      <div style={{ textAlign: 'center', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
        <span className="dra-tag dra-tag-indigo">
          <IconCompass size={13} />
          零冷启动 · 丢入杂乱资料即刻立题
        </span>
        <h1 className="dra-h1" style={{ fontSize: 26, margin: 0 }}>
          接手陌生业务，先让 DRA 替你画出脉络与迷雾
        </h1>
        <p style={{ margin: 0, fontSize: 13.5, color: 'var(--dra-muted)', maxWidth: 520, lineHeight: 1.65 }}>
          用一段示例业务记录体验立题入口。当前模拟随后返回固定的华东履约案例。
        </p>
      </div>

      <div className="dra-paper" style={{ minHeight: 'auto', padding: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
        <textarea
          rows={5}
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          placeholder="输入一段虚构的访谈草稿、问题描述或会议背景……"
          style={{
            width: '100%',
            fontSize: 13.5,
            fontFamily: 'inherit',
            background: 'rgba(250, 249, 246, 0.7)',
            border: '1px solid var(--dra-border)',
            borderRadius: 12,
            padding: 14,
            resize: 'none',
            lineHeight: 1.65,
            color: 'var(--dra-ink)',
          }}
        />
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
          <span className="dra-tag dra-tag-mock">模拟立题 · 仅在页面内演示</span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="dra-btn" onClick={onBackToDesk}>
              返回华东履约案头
            </button>
            <button type="button" className="dra-btn dra-btn-ink" onClick={handleSubmit} disabled={!rawText.trim()}>
              自动立题并进入案头 →
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
