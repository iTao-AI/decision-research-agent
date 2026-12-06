// Mock responses for the standalone demo. This module has no backend access.

export function submitColdStartIntake(): { summary: string } {
  return { summary: '已演示接手新业务。当前显示固定的华东履约案例。' };
}

export function delegateToSpecialistAgent(agentId: string): Promise<{ agentId: string }> {
  return new Promise((resolve) => {
    setTimeout(() => resolve({ agentId }), 750);
  });
}

export function triggerHorizonExploration(): Promise<{ status: 'ready'; label: string; notes: string }> {
  return new Promise((resolve) => {
    setTimeout(() => resolve({
      status: 'ready',
      label: '脱敏沙箱预研 · 模拟就绪',
      notes: '示例：后台 PoC Agent 完成历史样本脱敏回测，二期可进入启动准备。',
    }), 800);
  });
}
