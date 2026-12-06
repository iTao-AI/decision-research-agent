import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Project, Proposal } from '../../fieldwork/diagnosisClient';
import { LiveUnifiedWorkspace } from './LiveUnifiedWorkspace';

const api = '/api/fieldwork/diagnosis';
const proposal: Proposal = {
  id: 'proposal-next', recommendation: '优先核查换班交接。', rationale: '补件区分了两段等待。',
  alternatives: '保留原流程', test: '核对一班', change_notes: '新增内部等待段。',
  citations: [{ material_id: 'material-new', anchor: 'row-2' }], read_log: [],
  omitted: [{ reason: 'prior_context_not_authorized' }], public_question: null, draft_revision: 'draft-a',
};
const first: Project = {
  id: 'case-a', title: '订单阻塞诊断', destination: 'local-model-label', research_destination: 'http://127.0.0.1:7221',
  pdf_available: false,
  materials: [{ id: 'material-new', title: '订单细分计时.csv', kind: 'csv', version: 2, active: true,
    replaces: 'material-old', granted: true, anchors: ['row-2'], columns: ['订单号', '等待'], grant_destination: 'local-model-label' }],
  draft: { revision: 'draft-a', text: '原始人工工作稿', granted: false },
  latest_proposal: proposal, proposals: [proposal], runs: [],
};
const second: Project = {
  ...first, id: 'case-b', title: '独立项目', materials: [], draft: { revision: 'draft-b', text: '另一项目工作稿', granted: false },
  latest_proposal: null, proposals: [],
};

type Respond = (url: string, options?: RequestInit) => Response | Promise<Response> | undefined;
function setup(respond: Respond, projects = [first, second]) {
  const request = vi.fn<(url: string, options?: RequestInit) => Promise<Response>>().mockImplementation(async (url, opts) => {
    const answer = respond(url, opts);
    if (answer) return answer;
    if (url === api + '/projects') {
      return Response.json({ projects: projects.map(({ id, title }) => ({ id, title })), destination: first.destination,
        research_destination: first.research_destination });
    }
    if (url.endsWith('/research')) return Response.json([]);
    if (url.endsWith('/world-model')) return Response.json({ revision: 0, confirmed: null, candidate: null, runs: [] });
    const project = projects.find((entry) => url === api + '/projects/' + entry.id);
    if (project) return Response.json(project);
    throw new Error('Unexpected diagnosis request: ' + url);
  });
  vi.stubGlobal('fetch', request);
  return request;
}

afterEach(() => {
  vi.unstubAllGlobals();
  history.replaceState(null, '', '/');
});

async function openDiagnosis(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('tab', { name: '诊断与工作稿' }));
}

describe('live diagnosis within the unified desk', () => {
  it('reads exact CSV cells through the same-origin client and makes no write on load', async () => {
    const request = setup((url) => url.endsWith('/source?anchor=row-2') ? Response.json({
      material_id: 'material-new', anchor: 'row-2', title: '订单细分计时.csv', kind: 'csv', row: 2,
      cells: [{ column: '订单号', value: 'ORD-106' }, { column: '等待', value: '95' }],
    }) : undefined);
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    expect(await screen.findByRole('heading', { name: first.title })).toBeInTheDocument();
    await openDiagnosis(user);
    await user.click(screen.getAllByRole('button', { name: /row-2/ })[0]);
    expect(await screen.findByText('ORD-106')).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith(api + '/projects/case-a/materials/material-new/source?anchor=row-2',
      expect.objectContaining({ mode: 'same-origin', redirect: 'error', cache: 'no-store', signal: expect.any(AbortSignal) }));
    expect(request.mock.calls.every(([, options]) => !options?.method)).toBe(true);
  });

  it('preserves local edits and the original string revision on conflicts and requires a deliberate overwrite', async () => {
    const updated = { ...first, draft: { revision: 'draft-external', text: '同事保存了新版', granted: false } };
    let project = first;
    const request = setup((url) => {
      if (url.endsWith('/case-a')) return Response.json(project);
      if (url.endsWith('/draft')) {
        if (project === first) {
          project = updated;
          return Response.json({ detail: { message: '旧工作稿修订' } }, { status: 409 });
        }
        return Response.json({ revision: 'draft-saved', text: '我的补充', granted: false });
      }
    });
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await openDiagnosis(user);
    const box = await screen.findByRole('textbox', { name: '我的工作稿正文' });
    await user.clear(box);
    await user.type(box, '我的补充');
    await user.click(screen.getByRole('button', { name: '保存工作稿' }));
    expect(await screen.findByText(/保存冲突（HTTP 409）/)).toBeInTheDocument();
    expect(box).toHaveValue('我的补充');
    expect(screen.getByText('同事保存了新版')).toBeInTheDocument();
    const saves = () => request.mock.calls.filter(([url]) => url.endsWith('/draft')).map(([, opts]) => JSON.parse(String(opts?.body)));
    expect(saves()).toEqual([{ revision: 'draft-a', text: '我的补充' }]);
    await user.click(screen.getByRole('button', { name: /以当前浏览器内容覆盖保存/ }));
    await waitFor(() => expect(saves()).toHaveLength(2));
    expect(saves()[1]).toEqual({ revision: 'draft-external', text: '我的补充' });
  });

  it('invalidates a pending source when switching projects and does not reuse the old draft or question', async () => {
    let release!: (value: Response) => void;
    const user = userEvent.setup();
    setup((url) => url.includes('/source?') ? new Promise((resolve) => { release = resolve; }) : undefined);
    render(<LiveUnifiedWorkspace />);
    const question = await screen.findByRole('textbox', { name: '诊断问题' });
    await user.type(question, '另一个项目不能看到的问题');
    await openDiagnosis(user);
    await user.click(screen.getAllByRole('button', { name: /row-2/ })[0]);
    await user.selectOptions(screen.getByRole('combobox', { name: '选择本地项目' }), 'case-b');
    expect(await screen.findByRole('heading', { name: second.title })).toBeInTheDocument();
    await act(async () => { release(Response.json({
      material_id: 'material-new', anchor: 'row-2', title: '旧项目的私人原文', kind: 'text', text: '仅旧项目', line_start: 1, line_end: 1,
    })); });
    await user.click(screen.getByRole('button', { name: '原文聚光' }));
    expect(screen.queryByText('仅旧项目')).not.toBeInTheDocument();
    await openDiagnosis(user);
    expect(screen.getByRole('textbox', { name: '我的工作稿正文' })).toHaveValue(second.draft.text);
    await user.click(screen.getByRole('button', { name: '协研与运行' }));
    expect(screen.getByRole('textbox', { name: '诊断问题' })).toHaveValue('');
  });

  it('keeps detached project and source replies out of the next project', async () => {
    let release!: (value: Response) => void;
    const request = setup((url) => url.endsWith('/case-a') ? new Promise((resolve) => { release = resolve; }) : undefined);
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await waitFor(() => expect(screen.getByRole('combobox', { name: '选择本地项目' })).toHaveValue('case-a'));
    await user.selectOptions(screen.getByRole('combobox', { name: '选择本地项目' }), 'case-b');
    expect(await screen.findByRole('heading', { name: second.title })).toBeInTheDocument();
    await act(async () => { release(Response.json(first)); });
    expect(screen.queryByRole('heading', { name: first.title })).not.toBeInTheDocument();
    expect(request.mock.calls.find(([url]) => url.endsWith('/case-a'))?.[1]?.signal?.aborted).toBe(true);
  });

  it('leaves an invalid bookmarked selection empty and supports choosing a different project', async () => {
    history.replaceState(null, '', '/desk?view=local&project=removed');
    const request = setup(() => undefined);
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    expect(await screen.findByText('链接中的项目在本地列表中不可用。')).toBeInTheDocument();
    const select = screen.getByRole('combobox', { name: '选择本地项目' });
    expect(select).toHaveValue('');
    expect(request.mock.calls.map(([url]) => url)).toEqual([api + '/projects']);
    await user.selectOptions(select, 'case-b');
    expect(await screen.findByRole('heading', { name: second.title })).toBeInTheDocument();
    expect(window.location.search).toBe('?view=local&project=case-b');
  });

  it('explains a static origin, provides a list retry, and does not populate mock projects', async () => {
    const request = setup(() => new Response('<main>Static site</main>'));
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    expect(await screen.findByRole('alert')).toHaveTextContent('无法读取本地项目列表');
    expect(screen.getByRole('combobox', { name: '选择本地项目' })).toBeDisabled();
    expect(screen.getByRole('link', { name: /返回 Vision/ })).toHaveAttribute('href', '/desk');
    await user.click(screen.getByRole('button', { name: '重新读取项目列表' }));
    await screen.findByRole('alert');
    expect(request.mock.calls.map(([url]) => url)).toEqual([api + '/projects', api + '/projects']);
  });

  it('lets narrow-screen operators enter the work draft without opening a drawer over it', async () => {
    setup(() => undefined);
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await screen.findByRole('tab', { name: '诊断与工作稿' });
    await openDiagnosis(user);
    expect(screen.getByRole('button', { name: '展开或收起协研抽屉' })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByRole('textbox', { name: '我的工作稿正文' })).toBeVisible();
  });

  it('locates an alternative old-version anchor without granting it or importing mock contents', async () => {
    const archived: Project['materials'][number] = {
      ...first.materials[0], id: 'material-old', title: '旧交接记录', kind: 'text', version: 1, active: false,
      anchors: ['p-1', 'p-2'], columns: [], granted: false, grant_destination: null, replaces: null,
    };
    const request = setup((url) => {
      const match = url.match(/\/material-old\/source\?anchor=(p-[12])/);
      return match ? Response.json({ material_id: archived.id, anchor: match[1], title: archived.title,
        kind: 'text', text: match[1] === 'p-2' ? '旧版交接第二段的实录。' : '第一段。', line_start: 3, line_end: 3 }) : undefined;
    }, [{ ...first, materials: [archived, ...first.materials] }]);
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await user.click(await screen.findByRole('button', { name: /查看被替换的旧版材料/ }));
    await user.click(screen.getByRole('button', { name: /旧交接记录（旧版 v1）/ }));
    const pane = screen.getByRole('region', { name: '原文回读' });
    expect(within(pane).getByText('仅本地回读或未授权给当前目的地')).toBeInTheDocument();
    await user.selectOptions(within(pane).getByRole('combobox', { name: '原文锚点' }), 'p-2');
    expect(await screen.findByText('旧版交接第二段的实录。')).toBeInTheDocument();
    expect(screen.getByText('原文行 3')).toBeInTheDocument();
    expect(request.mock.calls.every(([, options]) => !options?.method)).toBe(true);
  });

  it('exposes recovery after an uncertain transport result and resends the same frozen run exactly once on click', async () => {
    const returnedRun = { id: 'retained-run', status: 'failed', error: 'diagnosis_output_limit' };
    let posts = 0;
    const request = setup((url) => {
      if (url.endsWith('/case-a') && posts) return Response.json({ ...first, runs: [returnedRun] });
      if (url.endsWith('/runs')) return ++posts === 1 ? Promise.reject(new TypeError('Failed to fetch')) : Response.json(returnedRun);
    });
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    const question = await screen.findByRole('textbox', { name: '诊断问题' });
    await user.type(question, '核对实际交接');
    await user.click(screen.getByRole('button', { name: '开始诊断研判' }));
    expect(await screen.findByText(/本轮模型回复达到长度上限/)).toBeInTheDocument();
    const created = () => request.mock.calls.filter(([url]) => url.endsWith('/runs')).map(([, opts]) => JSON.parse(String(opts?.body)));
    expect(created()).toHaveLength(1);
    expect(question).toBeDisabled();
    expect(screen.getByRole('button', { name: '开始诊断研判' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: '恢复上次提交' }));
    await waitFor(() => expect(created()).toEqual([created()[0], created()[0]]));
    expect(created()[0]).toEqual({ key: expect.any(String), question: '核对实际交接', destination: first.destination });
  });

  it('keeps a confirmed research form fenced while a concurrent draft save is in flight', async () => {
    let finishSave!: (value: Response) => void;
    const request = setup((url) => {
      if (url.endsWith('/draft')) return new Promise((resolve) => { finishSave = resolve; });
    });
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await openDiagnosis(user);
    const draft = await screen.findByRole('textbox', { name: '我的工作稿正文' });
    await user.type(draft, '修订');
    await user.click(screen.getByRole('button', { name: '公开研究' }));
    await user.type(screen.getByRole('textbox', { name: '准备公开研究问题' }), '公开流程标准');
    await user.click(screen.getByRole('checkbox', { name: /我已核对外发问题/ }));
    await user.click(screen.getByRole('button', { name: '保存工作稿' }));
    try {
      expect(screen.getByRole('button', { name: '提交公开研究' })).toBeDisabled();
      expect(request.mock.calls.filter(([url, options]) => url.endsWith('/research') && options?.method === 'POST')).toHaveLength(0);
    } finally {
      await act(async () => finishSave(Response.json({ ...first.draft, revision: 'updated' })));
    }
  });

  it('suggests a question locally and only starts on an explicit submit', async () => {
    const request = setup((url) => url.endsWith('/runs') ? Response.json({ id: 'diag-run-id', status: 'running' }) : undefined);
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);
    await openDiagnosis(user);
    const suggested = await screen.findByRole('button', { name: /填入补件研判问题/ });
    await user.click(suggested);
    expect(screen.getByRole('textbox', { name: '诊断问题' })).not.toHaveValue('');
    expect(request.mock.calls.some(([url]) => url.endsWith('/runs'))).toBe(false);
    await user.click(screen.getByRole('button', { name: '开始诊断研判' }));
    await waitFor(() => expect(request.mock.calls.some(([url]) => url.endsWith('/runs'))).toBe(true));
  });
});
