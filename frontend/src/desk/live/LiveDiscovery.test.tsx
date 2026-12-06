import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { discoveryApi, DiscoveryApiError } from './discoveryApi';
import type { WorldModelEnvelope } from './discoveryTypes';
import { diagnosisApi } from '../../fieldwork/diagnosisClient';
import { LiveUnifiedWorkspace } from './LiveUnifiedWorkspace';

vi.mock('../../fieldwork/diagnosisClient', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../fieldwork/diagnosisClient')>();
  return { ...actual, diagnosisApi: { ...actual.diagnosisApi, projects: vi.fn(), project: vi.fn() } };
});

vi.mock('./discoveryApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./discoveryApi')>();
  return {
    ...actual,
    discoveryApi: {
      intake: vi.fn(),
      getWorldModel: vi.fn(),
      getWorldModelRevision: vi.fn(),
      synthesizeWorldModel: vi.fn(),
      cancelSynthesis: vi.fn(),
      saveWorldModel: vi.fn(),
      saveInterviewKit: vi.fn(),
    },
  };
});

const SAMPLE_ENVELOPE: WorldModelEnvelope = {
  revision: 1,
  confirmed: {
    revision: 1,
    candidate_run_id: 'run-1',
    has_manual_edits: true,
    based_on_material_ids: ['mat-1'],
    world_model: {
      suggested_title: '收件流程与例外',
      summary: '初版脉络含两处迷雾。',
      entities: [],
      nodes: [
        { id: 'node-1', order: 1, title: '收件登记', owner: null, system_ids: [], status: 'verified', metric_summary: null, unknowns: [], citations: [{ material_id: 'mat-1', anchor: 'p-1' }] },
        { id: 'node-2', order: 2, title: '现场复核', owner: null, system_ids: [], status: 'fog', metric_summary: null, unknowns: ['谁来接手破损例外？'], citations: [] },
      ],
      edges: [{ from_node_id: 'node-1', to_node_id: 'node-2', label: '待核流转', friction_note: null, status: 'hypothesis', citations: [] }],
      hypotheses: [
        { id: 'h-1', statement: '延迟集中在二次确认例外。', disconfirming_check: '抽查异常是否在登记前已延迟。', target_node_ids: ['node-2'], citations: [{ material_id: 'mat-1', anchor: 'p-1' }] },
      ],
    },
    interview_kit: {
      groups: [
        {
          id: 'grp-1',
          stakeholder_role: '收件负责人',
          target_node_ids: ['node-2'],
          completed: true,
          linked_transcript_material_id: 'mat-1',
          questions: [{ id: 'q-1', text: '最近一次异常是谁接手的？', why_it_matters: '区分排队与等待确认。', citations: [{ material_id: 'mat-1', anchor: 'p-1' }] }],
        },
      ],
    },
  },
  candidate: {
    run_id: 'run-2',
    base_revision: 1,
    previous_candidate_run_id: 'run-1',
    based_on_material_ids: ['mat-2'],
    read_log: [{ material_id: 'mat-2', anchor: 'p-1' }],
    omitted: [{ material_id: 'mat-priv', title: '未授权内部表', reason: 'not_authorized' }],
    diff: { added_node_ids: [], removed_node_ids: [], status_changes: [{ node_id: 'node-2', from: 'fog', to: 'verified' }] },
    stale: false,
    materials_changed: false,
    authorization_changed: false,
    world_model: {
      suggested_title: '收件流程与例外',
      summary: '补件后 node-2 迷雾已点亮为 verified。',
      entities: [],
      nodes: [
        { id: 'node-1', order: 1, title: '收件登记', owner: null, system_ids: [], status: 'verified', metric_summary: null, unknowns: [], citations: [{ material_id: 'mat-2', anchor: 'p-1' }] },
        { id: 'node-2', order: 2, title: '现场复核', owner: '午班值班员', system_ids: [], status: 'verified', metric_summary: null, unknowns: [], citations: [{ material_id: 'mat-2', anchor: 'p-1' }] },
      ],
      edges: [],
      hypotheses: [
        { id: 'h-1', statement: '延迟集中在二次确认例外。', disconfirming_check: '抽查异常是否在登记前已延迟。', target_node_ids: ['node-2'], citations: [{ material_id: 'mat-2', anchor: 'p-1' }] },
      ],
    },
    interview_kit: {
      groups: [
        {
          id: 'grp-1',
          stakeholder_role: '收件负责人',
          target_node_ids: ['node-2'],
          completed: false,
          linked_transcript_material_id: null,
          questions: [{ id: 'q-1', text: '最近一次异常是谁接手的？', why_it_matters: '区分排队与等待确认。', citations: [{ material_id: 'mat-2', anchor: 'p-1' }] }],
        },
      ],
    },
  },
  runs: [],
};

describe('LiveUnifiedWorkspace (v4.2 Discovery + Diagnosis integration)', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    history.replaceState(null, '', '/');
    vi.mocked(diagnosisApi.projects).mockResolvedValue({
      projects: [{ id: 'p-1', title: '收件流程与例外' }],
      destination: 'deepseek-flash',
      research_destination: null,
    });
    vi.mocked(diagnosisApi.project).mockResolvedValue({
      id: 'p-1',
      title: '收件流程与例外',
      destination: 'deepseek-flash',
      research_destination: null,
      pdf_available: false,
      materials: [{ id: 'mat-2', title: '访谈转写.txt', kind: 'text', version: 2, active: true, replaces: 'mat-1', granted: true, anchors: ['p-1'], columns: [] }],
      draft: { revision: 'draft-1', text: '初稿', granted: false },
      latest_proposal: null,
      proposals: [],
      runs: [],
    });

    vi.mocked(discoveryApi.getWorldModel).mockResolvedValue(SAMPLE_ENVELOPE);
  });

  it('shows fog->verified diff and handles 409 discovery_manual_review_required preserving completed interviews', async () => {
    const user = userEvent.setup();
    vi.mocked(discoveryApi.saveWorldModel)
      .mockRejectedValueOnce(new DiscoveryApiError(409, 'discovery_manual_review_required', 'Manual review required'))
      .mockResolvedValueOnce({ ...SAMPLE_ENVELOPE.confirmed!, revision: 2 });

    render(<LiveUnifiedWorkspace />);

    expect(await screen.findByText(/node-2: 业务迷雾 → 已核实/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '确认并保存为正式脉络' }));

    // Should surface side-by-side manual merge banner
    expect(await screen.findByText(/409 discovery_manual_review_required/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /采用新脉络并保留我已完成的访谈/ }));

    await waitFor(() => {
      expect(discoveryApi.saveWorldModel).toHaveBeenLastCalledWith(
        'p-1',
        expect.objectContaining({
          reviewed_manual_edits: true,
          interview_kit: expect.objectContaining({
            groups: [expect.objectContaining({ completed: true, linked_transcript_material_id: 'mat-1' })],
          }),
        })
      );
    });
  });

  it('bridges a falsifiable hypothesis directly into Opportunity Diagnosis', async () => {
    const user = userEvent.setup();
    render(<LiveUnifiedWorkspace />);

    const bridgeBtn = await screen.findByRole('button', { name: /带入机会诊断核查/ });
    await user.click(bridgeBtn);

    const diagBox = await screen.findByLabelText('诊断问题');
    expect((diagBox as HTMLTextAreaElement).value).toContain('延迟集中在二次确认例外');
  });

  it('reports a real interview revision conflict and keeps the local change', async () => {
    const user = userEvent.setup();
    vi.mocked(discoveryApi.saveInterviewKit).mockRejectedValueOnce(
      new DiscoveryApiError(409, 'discovery_conflict', '业务脉络或访谈已有更新。请保留编辑并核对最新修订。', 2),
    );
    render(<LiveUnifiedWorkspace />);
    await user.click(await screen.findByRole('tab', { name: '分角色访谈准备' }));
    await user.click(await screen.findByRole('checkbox', { name: '已完成访谈' }));
    await user.click(screen.getByRole('button', { name: '保存访谈进度' }));
    expect(await screen.findByText(/业务脉络或访谈已有更新/)).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: '标记为已访谈' })).not.toBeChecked();
  });

  it('keeps the original synthesis intent across a lost transport response and retries only on request', async () => {
    const user = userEvent.setup();
    vi.mocked(discoveryApi.synthesizeWorldModel)
      .mockRejectedValueOnce(new TypeError('lost response'))
      .mockResolvedValueOnce({ id: 'accepted-once', status: 'running', question: '', destination: 'deepseek-flash', error: null });
    render(<LiveUnifiedWorkspace />);
    await user.click(await screen.findByRole('button', {name: /^(生成|重新生成).*(脉络|业务)/}));
    expect(discoveryApi.synthesizeWorldModel).toHaveBeenCalledTimes(1);
    await user.click(await screen.findByRole('button', {name: /恢复.*回执/}));
    await waitFor(() => expect(discoveryApi.synthesizeWorldModel).toHaveBeenCalledTimes(2));
    const [first, second] = vi.mocked(discoveryApi.synthesizeWorldModel).mock.calls;
    expect(first).toEqual(second);
    expect(first?.[0]).toBe('p-1');
    expect(first?.[1]).toMatchObject({revision: 1, destination: 'deepseek-flash'});
  });
});
