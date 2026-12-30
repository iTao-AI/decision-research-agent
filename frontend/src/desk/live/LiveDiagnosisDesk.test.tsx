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

it('starts with an editable visit, reads the exact case and checks permission before copying', async () => {
  const local = { ...first, visit_available: true };
  const sample = { ...proposal.citations[0], version: 2 };
  const question = { role: '班长', opening: '能看实读吗？', stop_condition: '缺日志就停', keep: '留底',
    gap: '时间不详', alternative: '人工拦截', case: sample, comparison: null, origin: 'local', limit: '仅作核对',
    coverage: [{ ...sample, kind: 'csv', columns: ['订单号'], inspected: ['row-2'], total: 1, calculations: [] }] };
  const view = { revision: 'read1', history: [], current: null, changed: false, available: [sample.material_id],
    suggestion: question, why: '按原表核对', selection: { material: sample.material_id, anchor: sample.anchor },
    records: [{ ...sample, title: '订单细分计时.csv', row: 2, kind: 'csv', cells: [{ column: '订单号', value: 'ORD-106' }] }],
    options: [{ anchor: 'row-2', label: '第 2 行 · ORD-106' }] };
  const request = setup((url) => {
    if (url.endsWith('/visit')) return Response.json(view);
    if (url.endsWith('/visit/check') && request.mock.calls.filter(([path]) => path.endsWith('/visit/check')).length === 1) return Response.json({ revision: 'read1' });
    if (url.endsWith('/visit/check')) return Response.json({ detail: { message: '授权已变化' } }, { status: 409 });
  }, [local]);
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, 'writeText');
  render(<LiveUnifiedWorkspace />);
  const opening = await screen.findByLabelText('第一句');
  expect(opening).toHaveValue(question.opening);
  await user.type(opening, '请看原件。');
  await user.click(screen.getByRole('button', { name: '预览带走' }));
  expect((screen.getByLabelText('带走的文字') as HTMLTextAreaElement).value).toContain('请看原件。');
  await user.click(screen.getByRole('button', { name: '复制这段文字' }));
  expect(await screen.findByText('授权已变化')).toBeVisible();
  expect(write).not.toHaveBeenCalled();
  expect(request.mock.calls.some(([url]) => url.endsWith('/draft'))).toBe(false);
});

it('keeps unsaved words across admission and replaces only fields shown in the preview', async () => {
  const opening = '我改过的第一句';
  const sample = { ...proposal.citations[0], version: 2 };
  const question = { role: '值班人', opening: '最初一问', stop_condition: '请停', keep: '先留底',
    gap: '缺记录', alternative: '另一种原因', case: sample, comparison: null, origin: 'local', limit: '现场待核', coverage: [] };
  const details = { revision: 'old', serial: 0, history: [], current: null, changed: false, available: [sample.material_id],
    suggestion: question, why: '留底', selection: { material: sample.material_id, anchor: sample.anchor },
    records: [{ ...sample, title: '订单细分计时.csv', row: 2, kind: 'csv', cells: [{ column: '订单号', value: 'B1' }] }],
    options: [{ anchor: 'row-2', label: '第 2 行 · B1' }] };
  const extra = { ...first.materials[0], id: 'more', replaces: null, title: '补记', kind: 'pdf' as const, anchors: ['page-1'] };
  const user = userEvent.setup();
  const request = setup((url) => {
    if (url.endsWith('/visit/preview')) return Response.json({ ...question, role: '记录员', opening: '建议替换', gap: '缺时间' });
    if (url.endsWith('/visit/check')) return Response.json({ revision: 'new' });
    if (url.includes('/visit?')) return Response.json({ ...details, revision: 'new', incoming: ['more'], available: [sample.material_id, 'more'] });
    if (url.endsWith('/visit')) return Response.json(details);
  });
  const { VisitPanel } = await import('./VisitPanel');
  const props = { onSource: vi.fn(), onDirty: vi.fn(), onMaterials: vi.fn(), busy: false };
  const { rerender } = render(<VisitPanel {...props} project={first} />);
  const input = await screen.findByLabelText('第一句');
  await user.clear(input);
  await user.type(input, opening);
  await user.click(screen.getByText('另一种解释与待核项'));
  const retained = { '什么答案会改变方案': '仅副本', '仍然保留': '保留协议', '另一种解释': '独有的猜想',
    '为什么这样选': '内部理由', '带走范围': '只看副本，不改原单' };
  for (const [key, value] of Object.entries(retained)) {
    await user.clear(screen.getByLabelText(key));
    await user.type(screen.getByLabelText(key), value);
  }
  rerender(<VisitPanel {...props} project={{ ...first, materials: [...first.materials, extra] }} />);
  await screen.findByRole('button', { name: /用《补记》对照/ });
  expect(screen.getByLabelText('第一句')).toHaveValue(opening);
  await user.click(screen.getByText(/回来后 ·/));
  await user.type(screen.getByLabelText('新增观察 · 只留本机'), '只许演示');
  await user.click(screen.getByRole('button', { name: '据此另拟一问' }));
  await user.click(await screen.findByRole('button', { name: '采用到编辑框' }));
  expect(screen.getByLabelText('第一句')).toHaveValue('建议替换');
  for (const [key, value] of Object.entries(retained)) expect(screen.getByLabelText(key)).toHaveValue(value);
  await user.click(screen.getByRole('button', { name: '预览带走' }));
  const copied = (await screen.findByLabelText('带走的文字') as HTMLTextAreaElement).value;
  expect(copied).toContain('只看副本，不改原单');
  expect(copied).not.toContain('内部理由');
  expect(request.mock.calls.at(-1)?.[1]?.body).toContain('new');
});

it('compares text by default, keeps human edits through review and carries the rule to another row', async () => {
  const user = userEvent.setup();
  const sample = { ...proposal.citations[0], version: 2 };
  const question = { role: '待确认', opening: '原问', stop_condition: '仅副本', keep: '保留',
    gap: '待查', alternative: '初步解释', case: sample, comparison: null, origin: 'local', limit: '现场待核', coverage: [] };
  const record = { ...sample, title: '双录', row: 2, kind: 'csv',
    cells: [{ column: '甲', value: '003' }, { column: '乙', value: '3' }] };
  const material = { ...first.materials[0], columns: ['甲', '乙'], anchors: ['row-2', 'row-3', 'row-4'] };
  const selection = { material: material.id, anchor: 'row-2' };
  const view = { revision: 'basis', serial: 0, history: [], current: null, changed: false, available: [material.id],
    selection, suggestion: question, why: '原理由', records: [record], incoming: [],
    options: material.anchors.map(anchor => ({ anchor, label: anchor })) };
  const requests: URLSearchParams[] = [];
  const request = setup((url, init) => {
    if (url.endsWith('/visit/check')) return Response.json({});
    if (url.endsWith('/visit') && !init?.method) return Response.json(view);
    if (url.includes('/visit?')) {
      const query = new URLSearchParams(url.split('?')[1]);
      requests.push(query);
      const anchor = query.get('anchor') ?? 'row-2';
      return Response.json({ ...view, selection: { ...Object.fromEntries(query), anchor },
        pair: { comparable: ['row-2', 'row-3'], different: ['row-2'], excluded: ['row-4'] },
        suggestion: { ...question, opening: '请看 003 和 3', stop_condition: '新条件',
          case: { ...sample, anchor }, comparison: { ...sample, anchor: 'row-3' } },
        records: [record, { ...record, row: 3, anchor: 'row-3' }], why: '比原文' });
    }
  });
  const { VisitPanel } = await import('./VisitPanel');
  render(<VisitPanel project={{ ...first, materials: [material] }} busy={false}
    onSource={vi.fn()} onDirty={vi.fn()} onMaterials={vi.fn()} />);
  const opening = await screen.findByLabelText('第一句');
  await user.type(opening, '手写');
  await user.click(screen.getByText('挑两栏找差异'));
  expect(screen.getByLabelText('比较方式')).toHaveValue('text');
  await user.click(screen.getByRole('button', { name: '找出不同的一笔' }));
  expect(await screen.findByText(/替换第一句/)).toBeVisible();
  expect(opening).toHaveValue('原问手写');
  await user.click(screen.getByRole('button', { name: '保留原问' }));
  expect(opening).toHaveValue('原问手写');
  await user.click(screen.getByRole('button', { name: '找出不同的一笔' }));
  await user.click(await screen.findByRole('button', { name: '采用到编辑框' }));
  expect(opening).toHaveValue('请看 003 和 3');
  expect(screen.getByLabelText('为什么这样选')).toHaveValue('原理由');
  expect(screen.getByLabelText('什么答案会改变方案')).toHaveValue('仅副本');
  await user.click(screen.getByText(/查看可比行/));
  expect(screen.getByText(/未比较.*第 4 行/)).toBeVisible();
  await user.click(screen.getByRole('button', { name: '预览带走' }));
  expect(request.mock.calls.at(-1)?.[1]?.body).toContain('"mode":"text"');
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await user.type(screen.getByLabelText('带走范围'), '只问原来一笔');
  await user.click(screen.getByRole('button', { name: '改看对照' }));
  expect(requests.at(-1)?.get('anchor')).toBe('row-3');
  expect(requests.every(q => q.get('mode') === 'text')).toBe(true);
  function pending() {
    expect(screen.getByRole('button', { name: '保存这次选择' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '预览带走' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: '复制这段文字' })).toBeNull();
  }
  pending();
  await user.click(screen.getByRole('button', { name: '确认沿用到这笔' }));
  await user.click(screen.getByRole('button', { name: '预览带走' }));
  expect((await screen.findByLabelText('带走的文字') as HTMLTextAreaElement).value).toContain('只问原来一笔');
  await user.selectOptions(screen.getByLabelText('换一笔'), 'row-4');
  pending();
  confirm.mockRestore();
});

it('can attach a passage without adopting any suggested edits, or dismiss it separately', async () => {
  const user = userEvent.setup();
  const sample = { ...proposal.citations[0], version: 2 };
  const words = { role: '带队人', opening: '能看看原始勾选吗？', stop_condition: '只认本人勾选',
    keep: '原票', gap: '缺签字', alternative: '他人代勾' };
  const selection = { material: sample.material_id, anchor: sample.anchor };
  const question = { ...words, case: sample, comparison: null, origin: 'local', limit: '', coverage: [] };
  const current = { ...question, selection, decision: 'deferred', reason: '待原票', revision: 1, scope: '只看正面' };
  const extra = { ...first.materials[0], id: 'more', replaces: null, title: '清点', kind: 'text' as const, anchors: ['p-1'] };
  const view = { revision: 'basis', serial: 1, history: [current], current, changed: true, incoming: ['more'],
    selection, suggestion: question, why: '定位', available: [sample.material_id, 'more'], options: [],
    records: [{ ...sample, kind: 'csv', title: '原票', row: 2, cells: [] }] };
  const more = { material_id: 'more', anchor: 'p-1', version: 1 };
  const added = { ...selection, supplement: 'more', passage: 'p-1' };
  const bodies: unknown[] = [];
  setup((url, init) => {
    if (init?.method === 'PUT') {
      bodies.push(JSON.parse(String(init.body)));
      return Response.json({ revision: 2 });
    }
    if (url.endsWith('/visit')) return Response.json(view);
    if (url.includes('/visit?')) return Response.json({ ...view, selection: added,
      suggestion: { ...question, opening: '另一个问题', supplement: more },
      records: [...view.records, { ...more, title: '清点', kind: 'text', text: '已全部清点。', line_start: 1, line_end: 1 }] });
  });
  const { VisitPanel } = await import('./VisitPanel');
  render(<VisitPanel project={{ ...first, materials: [...first.materials, extra] }} busy={false}
    onSource={vi.fn()} onDirty={vi.fn()} onMaterials={vi.fn()} />);
  const compare = await screen.findByRole('button', { name: /用《清点》对照/ });
  await user.click(compare);
  await user.click(await screen.findByRole('button', { name: '放弃这次对照' }));
  expect(screen.queryByText('已全部清点。')).toBeNull();
  await user.type(screen.getByLabelText('第一句'), '手写');
  await user.click(compare);
  expect(await screen.findByText('已全部清点。')).toBeVisible();
  for (const box of screen.getAllByRole('checkbox')) await user.click(box);
  await user.click(screen.getByRole('button', { name: '只收补件，原问不变' }));
  await user.click(screen.getByRole('button', { name: '保存这次选择' }));
  expect(bodies).toEqual([expect.objectContaining({ selection: added, decision: 'deferred', scope: '只看正面',
    words: { ...words, opening: words.opening + '手写' }, reason: '待原票' })]);
});

it('recovers the selected row when only the supplement expires and gates a partial switch to another row', async () => {
  const user = userEvent.setup();
  const sample = { ...proposal.citations[0], version: 2, anchor: 'row-3' };
  const selection = { material: sample.material_id, anchor: sample.anchor, left: '0', right: '1', mode: 'text' };
  const original = { role: '经办人', opening: '我的原问', stop_condition: '只有签字才改',
    keep: '留底', gap: '待查', alternative: '口述', case: sample, comparison: null, origin: 'local',
    limit: '', coverage: [{ material_id: sample.material_id, columns: ['甲', '乙'], total: 2,
      inspected: ['row-2', 'row-3'], calculations: [] }] };
  const current = { ...original, scope: '只看第二笔', decision: 'needed', reason: '仅限副本', revision: 2,
    supplement: { material_id: 'old', version: 1, anchor: 'p-1' },
    selection: { ...selection, supplement: 'old', passage: 'p-1' } };
  const material = { ...first.materials[0], columns: ['甲', '乙'], anchors: ['row-2', 'row-3'] };
  const view = { revision: 'basis', serial: 2, history: [current], current, changed: true, incoming: [],
    available: [material.id], why: '自动理由', options: material.anchors.map(anchor => ({ anchor, label: anchor })) };
  setup((url) => {
    if (!url.includes('/visit')) return;
    const anchor = url.endsWith('/visit') ? sample.anchor : new URLSearchParams(url.split('?')[1]).get('anchor') ?? 'row-2';
    return Response.json({ ...view, selection: { ...selection, anchor },
      suggestion: { ...original, case: { ...sample, anchor }, opening: '按原件核对' },
      records: [{ ...sample, anchor, title: '现场', row: Number(anchor.slice(4)), kind: 'csv', cells: [] }],
      pair: { comparable: material.anchors, different: ['row-2'], excluded: [] } });
  });
  const { VisitPanel } = await import('./VisitPanel');
  render(<VisitPanel project={{ ...first, materials: [material] }} busy={false}
    onSource={vi.fn()} onDirty={vi.fn()} onMaterials={vi.fn()} />);
  const opening = await screen.findByLabelText('第一句');
  expect(opening).toHaveValue('我的原问');
  expect(screen.getByText(/旧补件不可用/)).toBeVisible();
  await user.selectOptions(screen.getByLabelText('换一笔'), 'row-2');
  expect(screen.getByRole('button', { name: '保存这次选择' })).toBeDisabled();
  await user.selectOptions(screen.getByLabelText('换一笔'), 'row-3');
  expect(opening).toHaveValue('我的原问');
  expect(screen.getByRole('button', { name: '预览带走' })).toBeEnabled();
  await user.type(opening, '手改');
  await user.click(screen.getByText(/核对两栏 · 手选原文/));
  await user.click(screen.getByRole('button', { name: '找出不同的一笔' }));
  await user.click(await screen.findByRole('button', { name: '采用到编辑框' }));
  expect(opening).toHaveValue('按原件核对');
  expect(screen.getByRole('button', { name: '预览带走' })).toBeDisabled();
  expect(screen.getByRole('button', { name: '保存这次选择' })).toBeDisabled();
  await user.clear(screen.getByLabelText('带走范围'));
  await user.type(screen.getByLabelText('带走范围'), '改看第一笔');
  await user.click(screen.getByRole('button', { name: '确认沿用到这笔' }));
  expect(screen.getByRole('button', { name: '预览带走' })).toBeEnabled();
  expect(screen.getByRole('button', { name: '保存这次选择' })).toBeEnabled();
});
