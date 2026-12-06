import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { DeskApp } from './DeskApp';

describe('DeskApp (DRA Vision v4)', () => {
  it('starts lightweight with 2 grown surfaces and grows full lifecycle surfaces when fog clears', async () => {
    const user = userEvent.setup();
    render(<DeskApp />);

    expect(screen.getByRole('tab', { name: /认知与改造/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /访谈准备/ })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /范围与商技沙盘/ })).not.toBeInTheDocument();

    // Trigger interview return to clear Fog of War
    const clearButtons = screen.getAllByRole('button', { name: /模拟访谈回流/ });
    await user.click(clearButtons[0]);

    expect(screen.getByRole('tab', { name: /范围与商技沙盘/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /决策、委派与实绩/ })).toBeInTheDocument();
  });

  it('runs As-Is to To-Be ORD-106 scenario rehearsal', async () => {
    const user = userEvent.setup();
    render(<DeskApp />);

    await user.click(screen.getByRole('tab', { name: '改造 To-Be' }));
    await user.click(screen.getByRole('button', { name: /预演 ORD-106/ }));

    expect(screen.getByText(/场景预演 \[1\/4\]/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /下一步/ }));
    expect(screen.getByText(/场景预演 \[2\/4\]/)).toBeInTheDocument();
  });

  it('recalculates Phase 1 budget and syncs Horizon tray when scope lanes change', async () => {
    const user = userEvent.setup();
    render(<DeskApp />);

    await user.click(screen.getByRole('button', { name: /展开全周期视图/ }));
    await user.click(screen.getByRole('tab', { name: /范围与商技沙盘/ }));

    expect(screen.getByText('¥5.4 万')).toBeInTheDocument();
    // Move the 3rd item (异常放行超时预测, 14.0万) into Phase 1
    const p1Buttons = screen.getAllByRole('button', { name: '一期必达' });
    await user.click(p1Buttons[2]);

    expect(screen.getByText('¥19.4 万')).toBeInTheDocument();
    expect(screen.getByText(/超出预算/)).toBeInTheDocument();
  });

  it('navigates to Enterprise Cross-Client Productization Radar and promotes a candidate', async () => {
    const user = userEvent.setup();
    render(<DeskApp />);

    await user.click(screen.getByRole('button', { name: /跨客产品化雷达/ }));
    expect(screen.getByText('跨客户产品化雷达与双轨资源配置')).toBeInTheDocument();

    const promoteBtns = screen.getAllByRole('button', { name: '立项抽离为标准产品能力' });
    await user.click(promoteBtns[0]);
    expect(screen.getByText('✓ 已立项为标准产品模块')).toBeInTheDocument();
  });
});
