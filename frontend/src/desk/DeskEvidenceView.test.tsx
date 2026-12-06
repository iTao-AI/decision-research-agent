import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import DeskEvidenceView from './DeskEvidenceView';

const base = '/api/fieldwork/diagnosis/projects';
const projects = [{ id: 'harbor', title: '港口走查' }, { id: 'archive', title: '空项目' }];
const material = {
  id: 'report', title: '接班记录', kind: 'text', anchors: ['p-1', 'p-2'], columns: [],
  version: 2, replaces: 'first-version', active: true, granted: false, grant_destination: null,
};

function fixtureProject(id: string, materials: object[]) {
  return {
    ...projects.find((project) => project.id === id),
    materials, draft: { revision: 'draft', text: '实际项目的私人稿件', granted: false },
    latest_proposal: null, proposals: [], runs: [], destination: null,
    research_destination: null, pdf_available: false,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe('Desk real evidence view', () => {
  it('uses the selected real project and anchor without changing model grants', async () => {
    const request = vi.fn().mockImplementation((url: string) => {
      if (url === base) return Promise.resolve(Response.json({ projects }));
      if (url === `${base}/harbor`) {
        return Promise.resolve(Response.json(fixtureProject('harbor', [material])));
      }
      if (url === `${base}/harbor/materials/report/source?anchor=p-2`) {
        return Promise.resolve(Response.json({
          material_id: 'report', anchor: 'p-2', title: '接班记录', kind: 'text',
          text: '原记录第二段 · 接班人于 12:25 收到通知。', line_start: 3, line_end: 3,
        }));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    vi.stubGlobal('fetch', request);
    const user = userEvent.setup();
    render(<DeskEvidenceView />);

    await screen.findByRole('option', { name: '港口走查' });
    expect(request.mock.calls.map(([path]) => path)).toEqual([base]);
    await user.selectOptions(screen.getByLabelText('选择本地项目'), 'harbor');
    await user.selectOptions(await screen.findByLabelText('选择材料版本'), 'report');
    expect(screen.getByText('未授权给当前诊断目的地')).toBeInTheDocument();
    expect(screen.queryByText('实际项目的私人稿件')).not.toBeInTheDocument();
    expect(screen.queryByText('订单细分环节计时.csv')).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('原文锚点'), 'p-2');
    await user.click(screen.getByRole('button', { name: '回读来源' }));

    const dialog = await screen.findByRole('dialog', { name: '来源回读' });
    expect(await within(dialog).findByText('原记录第二段 · 接班人于 12:25 收到通知。')).toBeInTheDocument();
    expect(within(dialog).getByText('原文行 3')).toBeInTheDocument();
    expect(request.mock.calls.map(([path, options]) => [path, options?.method ?? 'GET'])).toEqual([
      [base, 'GET'], [`${base}/harbor`, 'GET'], [`${base}/harbor/materials/report/source?anchor=p-2`, 'GET'],
    ]);
  });

  it('discards a late previous-project reply when switching to an empty project', async () => {
    let resolveHarbor!: (response: Response) => void;
    const harbor = new Promise<Response>((resolve) => { resolveHarbor = resolve; });
    const request = vi.fn().mockImplementation((url: string) => {
      if (url === base) return Promise.resolve(Response.json({ projects }));
      if (url === `${base}/harbor`) return harbor;
      return Promise.resolve(Response.json(fixtureProject('archive', [])));
    });
    vi.stubGlobal('fetch', request);
    const user = userEvent.setup();
    render(<DeskEvidenceView />);

    await screen.findByRole('option', { name: '港口走查' });
    await user.selectOptions(screen.getByLabelText('选择本地项目'), 'harbor');
    await user.selectOptions(screen.getByLabelText('选择本地项目'), 'archive');
    expect(await screen.findByText('此项目暂无材料。')).toBeInTheDocument();
    await act(async () => resolveHarbor(Response.json(fixtureProject('harbor', [material]))));

    expect(screen.getByRole('heading', { name: '空项目' })).toBeInTheDocument();
    expect(screen.queryByText('接班记录', { exact: false })).not.toBeInTheDocument();
  });

  it('leaves the evidence list empty on a standalone origin without a Diagnosis API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<main>Static site</main>')));
    render(<DeskEvidenceView />);

    expect(await screen.findByRole('alert')).toHaveTextContent('无法读取本地项目列表');
    expect(screen.queryByLabelText('选择本地项目')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: '返回概念演示' })).toHaveAttribute('href', '/desk');
  });
});
