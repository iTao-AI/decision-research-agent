import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { LiveDiscoveryCanvas } from './LiveDiscoveryCanvas';
import { LiveIntakeView } from './LiveIntakeView';
import { LiveInterviewCanvas } from './LiveInterviewCanvas';
import { discoveryBundleLocators, mergeCandidateInterviewKit } from './liveDiscoveryReview';
import type { DiscoveryCandidate, InterviewGroup, InterviewKit, WorldModelEnvelope } from './discoveryTypes';

const question = { id: 'q-1', text: '最近一次是谁接手的？', why_it_matters: '核对交接安排', citations: [] };
const group: InterviewGroup = {
  id: 'grp-1', stakeholder_role: '调度员', target_node_ids: [], questions: [question],
  completed: false, linked_transcript_material_id: null,
};
const world = { suggested_title: '日常交接', summary: '现行登记', entities: [], nodes: [], edges: [], hypotheses: [] };
const confirmed = (revision = 1, groups = [group]): NonNullable<WorldModelEnvelope['confirmed']> => ({
  revision, world_model: world, interview_kit: { groups }, has_manual_edits: true,
  candidate_run_id: 'previous', based_on_material_ids: [],
});
const candidate: DiscoveryCandidate = {
  run_id: 'candidate', base_revision: 1, previous_candidate_run_id: 'previous',
  world_model: { ...world, suggested_title: '新建议', summary: '替换交接流程建议' },
  interview_kit: { groups: [{ ...group, stakeholder_role: '收件员' }] },
  diff: { added_node_ids: [], removed_node_ids: [], status_changes: [] },
  based_on_material_ids: [], read_log: [], omitted: [],
  stale: false, materials_changed: false, authorization_changed: false,
};
const envelope = (revision = 1, groups = [group], next = candidate): WorldModelEnvelope => ({
  revision, confirmed: confirmed(revision, groups), candidate: next, runs: [],
});

const textMaterial = {
  id: 'transcript', title: '首班记录', kind: 'text' as const, version: 1,
  anchors: ['p-1'], columns: [], replaces: null, granted: false, active: false,
};

function renderInterview(save: (kit: InterviewKit, revision: number) => Promise<boolean>) {
  const props = {
    textMaterials: [textMaterial], saving: false, canSynthesize: true, onSaveInterviewKit: save,
    onInspectEvidence: vi.fn(), onJumpToNode: vi.fn(), onResynthesizeFromTranscript: async () => {},
  };
  const view = render(<LiveInterviewCanvas {...props} envelope={envelope()} />);
  return (next: WorldModelEnvelope) => view.rerender(<LiveInterviewCanvas {...props} envelope={next} />);
}

const discoveryProps = {
  projectTitle: '项目', destination: 'deepseek-flash', grantedCount: 1,
  synthesisRunning: false, diagnosisRunning: false, manualMergeNeeded: false,
  conflictNotice: null, staleCandidateNotice: null, onSynthesize: async () => {},
  onCancelSynthesis: async () => {}, onInspectEvidence: vi.fn(), onJumpToInterview: vi.fn(),
  onSendHypothesisToDiagnosis: vi.fn(), onReloadEnvelope: async () => {},
};

afterEach(() => vi.unstubAllGlobals());

describe('interview revisions', () => {
  it('keeps a local edit while looking at the candidate interview questions', async () => {
    const user = userEvent.setup();
    const save = vi.fn<(kit: InterviewKit, revision: number) => Promise<boolean>>().mockResolvedValue(true);
    renderInterview(save);
    await user.click(screen.getByRole('checkbox'));
    await user.click(screen.getByRole('button', { name: '候选访谈提纲' }));
    expect(screen.getByText('收件员')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '已确认访谈提纲' }));
    expect(screen.getByRole('checkbox')).toBeChecked();
    expect(screen.getByRole('button', { name: '保存访谈进度' })).toBeEnabled();
  });


  it('preserves intended progress through failed save and rebases over a new confirmed transcript', async () => {
    const user = userEvent.setup();
    const save = vi.fn<(kit: InterviewKit, revision: number) => Promise<boolean>>().mockResolvedValue(false);
    const update = renderInterview(save);
    await user.click(screen.getByRole('checkbox'));
    await user.click(screen.getByRole('button', { name: '保存访谈进度' }));

    expect(save).toHaveBeenLastCalledWith({ groups: [{ ...group, completed: true }] }, 1);
    expect(screen.getByRole('button', { name: '保存访谈进度' })).toBeEnabled();

    update(envelope(2, [{ ...group, linked_transcript_material_id: 'transcript' }], { ...candidate, run_id: 'newer' }));
    expect(screen.getByRole('checkbox')).toBeChecked();
    expect(screen.getByLabelText('调度员 关联转写')).toHaveValue('transcript');

    await user.click(screen.getByRole('button', { name: '保存访谈进度' }));
    expect(save).toHaveBeenLastCalledWith(
      { groups: [{ ...group, completed: true, linked_transcript_material_id: 'transcript' }] }, 2
    );
  });

  it('retains a dirty role edit without applying it to a different role that reuses the same ID', async () => {
    const user = userEvent.setup();
    const save = vi.fn<(kit: InterviewKit, revision: number) => Promise<boolean>>().mockResolvedValue(true);
    const update = renderInterview(save);
    await user.click(screen.getByRole('checkbox'));
    update(envelope(2, [{ ...group, stakeholder_role: '接待员' }]));

    expect(screen.getByRole('checkbox')).not.toBeChecked();
    expect(screen.getByRole('alert')).toHaveTextContent('调度员');
    expect(screen.getByRole('button', { name: '保存访谈进度' })).toBeDisabled();
    expect(save).not.toHaveBeenCalled();
  });

  it('protects edits to the same field from silently overwriting a concurrent change', async () => {
    const user = userEvent.setup();
    const save = vi.fn<(kit: InterviewKit, revision: number) => Promise<boolean>>().mockResolvedValue(true);
    const update = renderInterview(save);
    await user.selectOptions(screen.getByLabelText('调度员 关联转写'), 'transcript');
    update(envelope(2, [{ ...group, linked_transcript_material_id: 'other-version' }]));

    expect(screen.getByRole('button', { name: '保存访谈进度' })).toBeDisabled();
    expect(screen.getByLabelText('调度员 关联转写')).toHaveValue('transcript');
    await user.click(screen.getByRole('button', { name: '采用服务端关联' }));
    expect(screen.getByLabelText('调度员 关联转写')).toHaveValue('other-version');
    expect(save).not.toHaveBeenCalled();
  });
});

describe('candidate review', () => {
  it('labels confirmed and candidate separately and disallows adopting an already confirmed run', async () => {
    const user = userEvent.setup();
    const save = vi.fn(async () => {});
    render(<LiveDiscoveryCanvas {...discoveryProps} onConfirmCandidate={save} envelope={{
      ...envelope(2), confirmed: { ...confirmed(2), candidate_run_id: candidate.run_id },
      candidate: { ...candidate, stale: true },
    }} />);

    expect(screen.getByRole('heading', { name: world.suggested_title })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '最新候选' }));
    expect(screen.getByRole('heading', { name: candidate.world_model.suggested_title })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /确认并保存|独立保存/ })).not.toBeInTheDocument();
    expect(save).not.toHaveBeenCalled();
  });

  it('requires explicit detached review when the known candidate has changed authorization', async () => {
    const user = userEvent.setup();
    const save = vi.fn(async () => {});
    render(<LiveDiscoveryCanvas {...discoveryProps} onConfirmCandidate={save} envelope={{
      ...envelope(), candidate: { ...candidate, authorization_changed: true },
    }} />);
    expect(screen.queryByRole('button', { name: '确认并保存为正式脉络' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '最新候选' }));
    await user.click(screen.getByRole('button', { name: /人工核对证据.*独立保存/ }));
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ omitCandidateId: true }));
  });

  it('lets the operator inspect edge and entity citations at their exact material version', async () => {
    const user = userEvent.setup();
    const evidence = vi.fn();
    const entityCitation = { material_id: 'older-sop', anchor: 'p-2' };
    const edgeCitation = { material_id: 'transition-table', anchor: 'row-1' };
    render(<LiveDiscoveryCanvas {...discoveryProps} onConfirmCandidate={async () => {}} onInspectEvidence={evidence}
      envelope={{
        ...envelope(), candidate: { ...candidate, world_model: {
          ...world,
          entities: [{ id: 'system-1', kind: 'system', name: '台账', summary: '追踪单据', status: 'verified', citations: [entityCitation] }],
          nodes: [
            { id: 'n1', order: 1, status: 'fog', title: '登记', owner: null, system_ids: ['system-1'], metric_summary: null, unknowns: [], citations: [] },
            { id: 'n2', order: 2, status: 'fog', title: '归档', owner: null, system_ids: [], metric_summary: null, unknowns: [], citations: [] },
          ],
          edges: [{ from_node_id: 'n1', to_node_id: 'n2', label: '齐件后转入', friction_note: null, status: 'verified', citations: [edgeCitation] }],
        } },
      }} />);
    await user.click(screen.getByRole('button', { name: /出处.*p-2/ }));
    await user.click(screen.getByRole('button', { name: /出处.*row-1/ }));
    expect(evidence.mock.calls).toEqual([[entityCitation], [edgeCitation]]);
  });
});

describe('cold intake', () => {
  it('keeps a partly entered material from being dropped on submit', async () => {
    const user = userEvent.setup();
    const request = vi.fn();
    vi.stubGlobal('fetch', request);
    render(<LiveIntakeView onIntakeComplete={vi.fn()} />);
    await user.type(screen.getByRole('textbox', { name: /现场记录/ }), '本周交接');
    await user.click(screen.getByRole('button', { name: '附带一份材料' }));
    await user.type(screen.getByPlaceholderText(/材料名称/), '未贴内容');
    await user.click(screen.getByRole('button', { name: /原子收件并进入案头/ }));
    expect(request).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(/材料.*名称和内容/);
  });

  it('accepts six materials without notes and recovers a lost receipt using the identical request', async () => {
    const user = userEvent.setup();
    const request = vi.fn()
      .mockRejectedValueOnce(new Error('连接中断'))
      .mockResolvedValueOnce({ ok: true, json: async () => ({ project: { id: 'new' } }) });
    const complete = vi.fn();
    vi.stubGlobal('fetch', request);
    render(<LiveIntakeView onIntakeComplete={complete} />);
    for (let i = 0; i < 6; i++) {
      await user.click(screen.getByRole('button', { name: '附带一份材料' }));
      fireEvent.change(screen.getAllByPlaceholderText(/材料名称/)[i], { target: { value: `表格 ${i}` } });
      fireEvent.change(screen.getAllByPlaceholderText(/CSV 内容/)[i], { target: { value: `批次,时长\n${i},12` } });
    }

    await user.click(screen.getByRole('button', { name: /原子收件并进入案头/ }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('连接中断'));
    await user.click(screen.getByRole('button', { name: /原子收件并进入案头/ }));
    await waitFor(() => expect(complete).toHaveBeenCalledTimes(1));
    expect(request.mock.calls[0]).toEqual(request.mock.calls[1]);
    expect(JSON.parse(request.mock.calls[0][1].body).materials).toHaveLength(6);
    expect(request.mock.calls[0][1]).toMatchObject({ mode: 'same-origin', redirect: 'error', cache: 'no-store' });
  });
});

describe('candidate merge payload', () => {
  const newNode = {
    id: 'new-node', order: 1, title: '归档', status: 'fog' as const, owner: null,
    system_ids: [], metric_summary: null, unknowns: [], citations: [],
  };

  it('carries completed work across a unique role ID change and preserves an omitted confirmed group', () => {
    const merged = mergeCandidateInterviewKit({
      groups: [
        { ...group, completed: true, linked_transcript_material_id: 'transcript' },
        {
          ...group, id: 'archived-inspector', stakeholder_role: '检查员', completed: true,
          target_node_ids: ['removed-node', 'new-node'],
          questions: [{ ...question, id: 'q-2', text: '实际如何检查？' }],
        },
      ],
    }, {
      groups: [
        { ...group, id: 'new-scheduler', target_node_ids: ['new-node'] },
        {
          ...group, id: 'scribe', stakeholder_role: '记录员',
          questions: [{ ...question, id: 'q-2' }],
        },
      ],
    }, [newNode]);

    expect(merged.groups.map(({ id, completed, linked_transcript_material_id, target_node_ids }) =>
      [id, completed, linked_transcript_material_id, target_node_ids]
    )).toEqual([
      ['new-scheduler', true, 'transcript', ['new-node']],
      ['scribe', false, null, []],
      ['archived-inspector', true, null, ['new-node']],
    ]);
    expect(merged.groups[2].questions[0].text).toBe('实际如何检查？');
    expect(new Set(merged.groups.flatMap(({ questions }) => questions.map(({ id }) => id))).size).toBe(3);
  });

  it('keeps progress on the original role when the model reuses its ID for a different role', () => {
    const kit = { groups: [{ ...group, completed: true, linked_transcript_material_id: 'transcript' }] };
    const replacement = { ...group, stakeholder_role: '接待员' };
    const merged = mergeCandidateInterviewKit(kit, { groups: [replacement] }, []);
    expect(merged.groups.map(({ stakeholder_role, completed, linked_transcript_material_id }) =>
      [stakeholder_role, completed, linked_transcript_material_id]
    )).toEqual([
      ['接待员', false, null],
      ['调度员', true, 'transcript'],
    ]);
    expect(new Set(merged.groups.map(({ id }) => id)).size).toBe(2);
  });

  it('uses the uniquely same role even if a different candidate role now owns its old ID', () => {
    const kit = { groups: [{ ...group, completed: true, linked_transcript_material_id: 'transcript' }] };
    const merged = mergeCandidateInterviewKit(kit, { groups: [
      { ...group, stakeholder_role: '接待员' },
      { ...group, id: 'new-scheduler', questions: [{ ...question, id: 'q-2' }] },
    ] }, []);
    expect(merged.groups.map(({ id, completed, linked_transcript_material_id }) =>
      [id, completed, linked_transcript_material_id]
    )).toEqual([
      ['grp-1', false, null],
      ['new-scheduler', true, 'transcript'],
    ]);
  });

  it('does not move historical progress to an ambiguous role', () => {
    const merged = mergeCandidateInterviewKit({
      groups: [{ ...group, completed: true, linked_transcript_material_id: 'transcript' }],
    }, {
      groups: [
        { ...group, id: 'new-one' },
        { ...group, id: 'new-two', questions: [{ ...question, id: 'q-2' }] },
      ],
    }, []);
    expect(merged.groups.map(({ id, completed, linked_transcript_material_id }) =>
      [id, completed, linked_transcript_material_id]
    )).toEqual([
      ['new-one', false, null],
      ['new-two', false, null],
      ['grp-1', true, 'transcript'],
    ]);
  });

  it('keeps the source versions independently reviewable when they use the same anchor', () => {
    const nodeRef = { material_id: 'current', anchor: 'p-1' };
    const questionRef = { material_id: 'historical', anchor: 'p-1' };
    const edgeRef = { material_id: 'edges', anchor: 'row-4' };
    const model = {
      ...world,
      nodes: [{ ...newNode, citations: [nodeRef] }],
      edges: [{
        from_node_id: newNode.id, to_node_id: newNode.id, status: 'verified' as const,
        label: '周期', friction_note: null, citations: [nodeRef, edgeRef],
      }],
    };
    const kit = { groups: [{ ...group, questions: [{ ...question, citations: [questionRef] }] }] };
    expect(discoveryBundleLocators(model, kit)).toEqual([nodeRef, edgeRef, questionRef]);
  });
});
