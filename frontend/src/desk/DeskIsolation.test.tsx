import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DeskApp } from './DeskApp';

afterEach(() => vi.unstubAllGlobals());

describe('Desk demo data boundary', () => {
  it('leaves the real API untouched even when local projects exist', async () => {
    const request = vi.fn().mockImplementation((url: string) => Promise.resolve(Response.json(
      url.endsWith('/projects')
        ? { projects: [{ id: 'real-case', title: '验收独有真实项目' }] }
        : { materials: [{ id: 'real-source', title: '验收独有本地材料', kind: 'text', granted: false }] }
    )));
    vi.stubGlobal('fetch', request);
    const user = userEvent.setup();
    render(<DeskApp />);
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: '模拟访谈回流' }));

    expect(screen.getByText('午间换班与 IT 访谈转写.txt')).toBeInTheDocument();
    expect(screen.queryByText('验收独有本地材料')).not.toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it('copies an explicitly marked demo handoff and handles clipboard denial', async () => {
    const user = userEvent.setup();
    const copy = vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValueOnce(new Error('denied'));
    try {
      render(<DeskApp />);
      await user.click(screen.getByRole('button', { name: '交付 / 导出' }));
      await user.click(screen.getByRole('button', { name: '复制内容' }));
      await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('复制失败'));
      await user.click(screen.getByRole('button', { name: '复制内容' }));
      expect(await navigator.clipboard.readText()).toMatch(/^# .*概念演示 · Mock/);
    } finally {
      copy.mockRestore();
    }
  });
});
