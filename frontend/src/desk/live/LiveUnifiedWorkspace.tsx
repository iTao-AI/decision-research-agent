import { useCallback, useEffect, useRef, useState } from 'react';
import '../desk.css';
import './liveDesk.css';
import { IconFileCheck, IconGitBranch, IconMic, IconPanelLeft, IconPanelRight, IconPlus } from '../icons';
import {
  diagnosisApi, diagnosisError, DiagnosisRequestError, type Draft,
} from '../../fieldwork/diagnosisClient';
import { activeDiagnosis } from '../../fieldwork/diagnosisProposals';
import { discoveryApi, DiscoveryApiError, generateKey } from './discoveryApi';
import type { BusinessHypothesis, IntakeResponse, InterviewKit, WorldModelEnvelope } from './discoveryTypes';
import { VisitPanel } from './VisitPanel';
import { LiveDiscoveryCanvas } from './LiveDiscoveryCanvas';
import { LiveEditorialCanvas } from './LiveEditorialCanvas';
import { LiveIntakeView } from './LiveIntakeView';
import { LiveInterviewCanvas } from './LiveInterviewCanvas';
import { LiveMaterialsRail } from './LiveMaterialsRail';
import { LivePartnerRail, type LiveRightTab } from './LivePartnerRail';
import { mergeCandidateInterviewKit } from './liveDiscoveryReview';
import { hasAuthorizedMaterial } from './liveProactive';
import type { Citation, DiagnosisProject, DraftSummary, ProjectSummary, Proposal, RunIntent } from './liveTypes';

type DraftEdit = { base: Draft; text: string; sourceIds: string[]; proposalIds: string[] };
type SynthesisIntent = Parameters<typeof discoveryApi.synthesizeWorldModel>[1];
type ReviewChoices = { omitCandidateId?: boolean; reviewedManualEdits?: boolean; preserveManualInterviews?: boolean };
type Surface = 'visit' | 'discovery' | 'interview' | 'diagnosis';

export function LiveUnifiedWorkspace() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [selected, setSelected] = useState('');
  const [listError, setListError] = useState('');
  const [listAttempt, setListAttempt] = useState(0);
  const [missingLink, setMissingLink] = useState(false);

  const open = useCallback((id: string) => {
    setSelected(id);
    setMissingLink(false);
    const url = new URL(window.location.href);
    url.searchParams.set('project', id);
    window.history.replaceState(null, '', url);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.projects(controller.signal).then((index) => {
        if (controller.signal.aborted) return;
        if (!Array.isArray(index.projects)) throw new Error('Invalid project index');
        setProjects(index.projects);
        setListError('');
        const requested = new URLSearchParams(window.location.search).get('project');
        const first = requested ? index.projects.find((project) => project.id === requested) : index.projects[0];
        if (first) open(first.id);
        else if (requested) setMissingLink(true);
      }).catch((failure: unknown) => {
        if (!controller.signal.aborted) setListError(`无法读取本地项目列表。${diagnosisError(failure)}`);
      });
    return () => controller.abort();
  }, [listAttempt, open]);

  function created(project: ProjectSummary) {
    setProjects((current) => [project, ...((current ?? []).filter((entry) => entry.id !== project.id))]);
    open(project.id);
  }

  return <LiveProjectDesk key={selected || 'no-project'} id={selected} projects={projects ?? []}
    loading={projects === null && !listError} listError={listError} missingLink={missingLink}
    onRetryList={() => { setListError(''); setListAttempt((value) => value + 1); }}
    onSelect={open} onCreate={created} />;
}

function LiveProjectDesk({ id, projects, loading, listError, missingLink, onRetryList, onSelect, onCreate }: {
  id: string;
  projects: ProjectSummary[];
  loading: boolean;
  listError: string;
  missingLink: boolean;
  onRetryList: () => void;
  onSelect: (id: string) => void;
  onCreate: (project: ProjectSummary) => void;
}) {
  const [project, setProject] = useState<DiagnosisProject | null>(null);
  const [working, setWorking] = useState(false);
  const [awaitingRead, setAwaitingRead] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [leftOpen, setLeftOpen] = useState(() => !compactDesk() || !id);
  const [rightOpen, setRightOpen] = useState(() => !compactDesk());
  const [rightTab, setRightTab] = useState<LiveRightTab>('partner');
  const [tab, setActiveTab] = useState<Surface | null>(null);
  const [visitDirty, setVisitDirty] = useState(false);
  const activeTab = tab ?? (project?.visit_available ? 'visit' : 'discovery');
  const [focusNode, setFocusNode] = useState<{ id: string; source: 'candidate' | 'confirmed'; version: number } | null>(null);
  const [showIntake, setShowIntake] = useState(false);
  const [submittingIntake, setSubmittingIntake] = useState(false);
  const [edit, setEdit] = useState<DraftEdit | null>(null);
  const [savingDraft, setSavingDraft] = useState(false);
  const [draftHistory, setDraftHistory] = useState<DraftSummary[] | null>(null);
  const [question, setQuestion] = useState('');
  const [runIntent, setRunIntent] = useState<RunIntent | null>(null);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [envelope, setEnvelope] = useState<WorldModelEnvelope | null>(null);
  const [envelopeError, setEnvelopeError] = useState('');
  const [synthesisIntent, setSynthesisIntent] = useState<SynthesisIntent | null>(null);
  const [reviewIssue, setReviewIssue] = useState<{ runId: string; code: string; message: string } | null>(null);
  const [interviewDirty, setInterviewDirty] = useState(false);

  const mounted = useRef(false);
  const locked = useRef(false);
  const projectSequence = useRef(0);
  const envelopeSequence = useRef(0);
  const historyRequest = useRef<AbortController | null>(null);
  const versionRequest = useRef<AbortController | null>(null);
  const rightToggle = useRef<HTMLButtonElement>(null);
  const serverDraft = project?.draft;
  const draftDirty = Boolean(edit && (edit.text !== edit.base.text || edit.sourceIds.length || edit.proposalIds.length));
  const draftText = draftDirty && edit ? edit.text : serverDraft?.text ?? '';
  const conflict = draftDirty && edit && serverDraft && edit.base.revision !== serverDraft.revision ? { serverDraft } : null;
  const activeRun = project?.runs.find((run) => activeDiagnosis.has(run.status));
  const activeSynthesis = envelope?.runs.find((run) => run.status === 'running');
  const intake = showIntake || (!id && !loading && !listError && !missingLink && projects.length === 0);
  const busy = working || awaitingRead;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      historyRequest.current?.abort();
      versionRequest.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!(visitDirty || draftDirty || interviewDirty || runIntent || synthesisIntent || working || submittingIntake)) return;
    function protect(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = '';
    }
    window.addEventListener('beforeunload', protect);
    return () => window.removeEventListener('beforeunload', protect);
  }, [visitDirty, draftDirty, interviewDirty, runIntent, synthesisIntent, working, submittingIntake]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const readProject = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++projectSequence.current;
    const latest = () => mounted.current && !signal?.aborted && sequence === projectSequence.current;
    try {
      const result = await diagnosisApi.project(id, signal);
      if (!latest()) return false;
      if (result.id !== id) throw new DiagnosisRequestError(409, '服务返回了与所选项目不同的记录。');
      setProject(result);
      return true;
    } catch (failure) {
      if (latest()) throw failure;
      return false;
    }
  }, [id]);

  const readEnvelope = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++envelopeSequence.current;
    const latest = () => mounted.current && !signal?.aborted && sequence === envelopeSequence.current;
    try {
      const result = await discoveryApi.getWorldModel(id, signal);
      if (latest()) {
        if (!Array.isArray(result.runs) || !Number.isInteger(result.revision)) {
          throw new Error('服务返回了无法识别的业务脉络。');
        }
        setEnvelope(result);
        setEnvelopeError('');
      }
    } catch (failure) {
      if (latest()) setEnvelopeError(`未能读取业务脉络。 ${discoveryMessage(failure)}`);
    }
  }, [id]);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    void readProject(controller.signal).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(diagnosisError(failure));
    });
    void readEnvelope(controller.signal);
    return () => controller.abort();
  }, [id, readEnvelope, readProject]);

  useEffect(() => {
    if ((!activeRun?.id && !activeSynthesis?.id) || busy) return;
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        await Promise.all([
          activeRun?.id && readProject(controller.signal),
          activeSynthesis?.id && readEnvelope(controller.signal),
        ]);
      } catch (failure) {
        if (!controller.signal.aborted) setError(`诊断状态读取失败。${diagnosisError(failure)}`);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(() => void poll(), 1600);
      }
    }
    timer = window.setTimeout(() => void poll(), 1600);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [activeRun?.id, activeSynthesis?.id, busy, readEnvelope, readProject]);

  function confirmLeave() {
    if (locked.current || submittingIntake) return false;
    if (!visitDirty && !draftDirty && !interviewDirty && !runIntent && !synthesisIntent) return true;
    return window.confirm(runIntent || synthesisIntent ? '有运行回执待确认。离开会清除浏览器的恢复信息及未保存编辑。继续吗？'
      : '当前有未保存的现场问题、工作稿或访谈编辑。离开并放弃这些编辑？');
  }

  async function create(title: string) {
    if (!confirmLeave()) return false;
    locked.current = true;
    setWorking(true);
    setError('');
    try {
      const created = await diagnosisApi.create(title);
      if (mounted.current) onCreate({ id: created.id, title: created.title });
      return true;
    } catch (failure) {
      if (mounted.current) setError(diagnosisError(failure));
      return false;
    } finally {
      locked.current = false;
      if (mounted.current) setWorking(false);
    }
  }

  async function refresh() {
    if (locked.current) return;
    locked.current = true;
    setWorking(true);
    setError('');
    try {
      const [latest] = await Promise.all([readProject(), readEnvelope()]);
      if (latest) setAwaitingRead(false);
    } catch (failure) {
      if (mounted.current) setError(diagnosisError(failure));
    } finally {
      locked.current = false;
      if (mounted.current) setWorking(false);
    }
  }

  async function mutate(task: () => Promise<unknown>, success: string, discoveryChanged = false) {
    if (locked.current || awaitingRead) return false;
    locked.current = true;
    ++projectSequence.current;
    if (discoveryChanged) ++envelopeSequence.current;
    setWorking(true);
    setError('');
    setNotice('');
    let accepted = false;
    let failed = '';
    try {
      await task();
      accepted = true;
    } catch (failure) {
      failed = discoveryMessage(failure);
      if (mounted.current) setError(failed);
    }
    try {
      if (mounted.current) {
        const [latest] = await Promise.all([readProject(), discoveryChanged && readEnvelope()]);
        if (latest && accepted) setNotice(success);
      }
    } catch (failure) {
      if (mounted.current) {
        setAwaitingRead(true);
        setError(accepted ? '本地服务已接受操作，最新状态尚未读回。请重新读取项目。'
          : `${failed} 最新项目状态也未能读回，请重新读取。`);
      }
    } finally {
      locked.current = false;
      if (mounted.current) setWorking(false);
    }
    return accepted;
  }

  function editText(text: string) {
    if (!serverDraft || savingDraft) return;
    versionRequest.current?.abort();
    setEdit(draftDirty && edit ? { ...edit, text } : { base: serverDraft, text, sourceIds: [], proposalIds: [] });
  }

  function append(text: string, proposal?: Proposal) {
    if (!serverDraft || busy || !text) return;
    versionRequest.current?.abort();
    const basis = draftDirty && edit ? edit : { base: serverDraft, text: draftText, sourceIds: [], proposalIds: [] };
    setEdit({
      ...basis,
      text: basis.text ? `${basis.text}\n\n${text}` : text,
      sourceIds: [...new Set([...basis.sourceIds, ...(proposal?.citations.map((item) => item.material_id) ?? [])])],
      proposalIds: proposal && !basis.proposalIds.includes(proposal.id) ? [...basis.proposalIds, proposal.id] : basis.proposalIds,
    });
    setNotice('已合入编辑框，请核对后保存工作稿。');
  }

  function adoptProposal(proposal: Proposal) {
    if (busy || !project?.proposals.some((entry) => entry.id === proposal.id)) return;
    append([`诊断建议（${proposal.id}）`, proposal.recommendation, `依据：${proposal.rationale}`, `验证：${proposal.test}`].join('\n'), proposal);
    setActiveTab('diagnosis');
  }

  async function save(override?: Draft) {
    if (!edit || !draftDirty || (conflict && !override) || locked.current || awaitingRead) return;
    versionRequest.current?.abort();
    setSavingDraft(true);
    try {
      await mutate(async () => {
        const saved = await diagnosisApi.draft(id, (override ?? edit.base).revision, edit.text, edit.sourceIds, edit.proposalIds);
        if (mounted.current) {
          setProject((current) => current && { ...current, draft: saved });
          setEdit(null);
        }
      }, '工作稿已保存。');
    } finally {
      if (mounted.current) setSavingDraft(false);
    }
  }

  async function readHistory() {
    historyRequest.current?.abort();
    const controller = new AbortController();
    historyRequest.current = controller;
    try {
      const versions = await diagnosisApi.drafts(id, controller.signal);
      if (!controller.signal.aborted) setDraftHistory(versions);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setDraftHistory(null);
        setError(diagnosisError(failure));
      }
    }
  }

  async function loadVersion(revision: string) {
    if (!serverDraft || busy || (draftDirty && !window.confirm('用这份历史工作稿替换编辑框内未保存的内容？'))) return;
    versionRequest.current?.abort();
    const controller = new AbortController();
    versionRequest.current = controller;
    try {
      const version = await diagnosisApi.draftVersion(id, revision, controller.signal);
      if (controller.signal.aborted) return;
      if (version.revision !== revision) throw new DiagnosisRequestError(409, '服务返回了不同的工作稿修订。');
      setEdit({ base: serverDraft, text: version.text, sourceIds: version.source_material_ids ?? [],
        proposalIds: version.proposal_basis?.map((item) => item.id) ?? [] });
      setNotice('已将历史稿载入编辑框。');
    } catch (failure) {
      if (!controller.signal.aborted) setError(diagnosisError(failure));
    }
  }

  async function startRun(intent: RunIntent) {
    if (locked.current || awaitingRead) return;
    setRunIntent(intent);
    await mutate(async () => {
      try {
        const receipt = await diagnosisApi.run(id, intent);
        if (mounted.current) {
          setRunIntent(null);
          setProject((current) => current && {
            ...current, runs: [receipt, ...current.runs.filter((run) => run.id !== receipt.id)],
          });
        }
      } catch (failure) {
        if (mounted.current && failure instanceof DiagnosisRequestError && failure.status < 500) setRunIntent(null);
        throw failure;
      }
    }, '已收到诊断运行回执。');
  }

  function onStartRun() {
    if (!project?.destination || !hasAuthorizedMaterial(project) || activeRun || runIntent ||
        activeSynthesis || synthesisIntent || !question.trim()) return;
    void startRun({ key: crypto.randomUUID(), question: question.trim(), destination: project.destination });
  }

  function acceptIntake(result: IntakeResponse) {
    if (mounted.current) onCreate({ id: result.project.id, title: result.project.title });
  }

  async function startSynthesis(intent: SynthesisIntent) {
    if (locked.current || awaitingRead || !mounted.current) return;
    setSynthesisIntent(intent);
    setReviewIssue(null);
    await mutate(async () => {
      try {
        const receipt = await discoveryApi.synthesizeWorldModel(id, intent);
        if (mounted.current) {
          setSynthesisIntent(null);
          setEnvelope((current) => current && {
            ...current, runs: [receipt, ...current.runs.filter((run) => run.id !== receipt.id)],
          });
        }
      } catch (failure) {
        if (mounted.current && failure instanceof DiscoveryApiError &&
            failure.status >= 400 && failure.status < 500 && failure.status !== 408) {
          setSynthesisIntent(null);
        }
        throw failure;
      }
    }, '已收到业务脉络生成回执。', true);
  }

  async function synthesize(customQuestion?: string) {
    if (!project?.destination || !hasAuthorizedMaterial(project) || !envelope || envelopeError ||
        activeRun || runIntent || activeSynthesis || synthesisIntent) return;
    await startSynthesis({ key: generateKey('wm'), revision: envelope.revision,
      destination: project.destination, question: customQuestion });
  }

  async function confirmCandidate(options: ReviewChoices) {
    const candidate = envelope?.candidate;
    if (!envelope || envelopeError || !candidate || candidate.run_id === envelope.confirmed?.candidate_run_id ||
        interviewDirty || busy) return;
    const stale = candidate.stale || candidate.materials_changed || candidate.authorization_changed;
    if (stale && !options.omitCandidateId) return;
    const previous = envelope.confirmed;
    const preserve = previous && (options.preserveManualInterviews || options.omitCandidateId);
    setReviewIssue(null);
    await mutate(async () => {
      try {
        const interviewKit = preserve ? mergeCandidateInterviewKit(previous.interview_kit,
          candidate.interview_kit, candidate.world_model.nodes) : candidate.interview_kit;
        await discoveryApi.saveWorldModel(id, {
          revision: envelope.revision,
          world_model: candidate.world_model,
          interview_kit: interviewKit,
          candidate_run_id: options.omitCandidateId ? undefined : candidate.run_id,
          reviewed_manual_edits: options.reviewedManualEdits,
        });
      } catch (failure) {
        if (!(failure instanceof DiscoveryApiError) || failure.status !== 409) throw failure;
        if (mounted.current) setReviewIssue({ runId: candidate.run_id, code: failure.code, message: failure.message });
        throw failure;
      }
    }, '已保存确认版业务脉络与访谈提纲。', true);
  }

  async function saveInterview(kit: InterviewKit, revision: number) {
    return mutate(async () => {
      await discoveryApi.saveInterviewKit(id, { revision, interview_kit: kit });
    }, '访谈进度已保存。', true);
  }

  function prepareQuestion(value: string) {
    if (runIntent || busy) return;
    setQuestion(value.slice(0, 4096));
    openRight('partner');
  }

  function bridgeHypothesis(hypothesis: BusinessHypothesis) {
    if (runIntent || busy) return;
    prepareQuestion(`请核查以下业务假设：「${hypothesis.statement}」。重点执行证伪检查：${hypothesis.disconfirming_check}`);
    setActiveTab('diagnosis');
    setNotice('已将可检验假设带入机会诊断，请核对问题后启动。');
  }

  function openRight(tab: LiveRightTab) {
    setRightTab(tab);
    setRightOpen(true);
    if (compactDesk()) setLeftOpen(false);
  }

  function closeRight() {
    setRightOpen(false);
    rightToggle.current?.focus();
  }

  function showSource(target: Citation) {
    setCitation(target);
    openRight('spotlight');
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(draftText);
      if (mounted.current) setNotice(draftDirty ? '已复制当前未保存的工作稿。' : '已复制工作稿。');
    } catch {
      if (mounted.current) setError('无法写入剪贴板。可在编辑框内手动复制。');
    }
  }

  const grantedCount = project?.materials.filter((material) => material.granted).length ?? 0;
  const candidateReview = reviewIssue?.runId === envelope?.candidate?.run_id ? reviewIssue : null;
  const fogCount = (envelope?.candidate?.world_model ?? envelope?.confirmed?.world_model)?.nodes
    .filter((node) => node.status === 'fog').length ?? 0;

  return (
    <div className="dra-root dra-live-workspace">
      <header className="dra-topbar">
        <div className="dra-topbar-group">
          <button type="button" className="dra-icon-btn" aria-label="展开或收起证据箱" aria-expanded={leftOpen}
            onClick={() => {
              setLeftOpen(!leftOpen);
              if (!leftOpen && compactDesk()) setRightOpen(false);
            }}><IconPanelLeft size={16} /></button>
          <div className="dra-brand">
            <div className="dra-logo" aria-hidden="true">D</div>
            <span className="dra-brand-title">DRA</span>
            <span className="dra-tag dra-tag-real">真实工作案头 v4.2</span>
          </div>
          {(!intake || id) && <button type="button" className={intake ? 'dra-btn dra-btn-indigo' : 'dra-btn dra-btn-soft-indigo'}
            disabled={loading || working || submittingIntake || !!listError} onClick={() => {
              if (intake) setShowIntake(false);
              else if (confirmLeave()) setShowIntake(true);
            }}><IconPlus size={13} />{intake ? '返回当前项目' : '接手新业务（冷收件）'}</button>}
          {activeRun && <span className="dra-tag dra-tag-indigo" role="status"><span className="dra-pulse" />诊断研判进行中</span>}
        </div>
        <div className="dra-topbar-group">
          <a className="dra-btn" href="/desk">
            返回 Vision 概念演示
          </a>
          <button type="button" className="dra-icon-btn" ref={rightToggle} disabled={!project || intake} aria-label="展开或收起协研抽屉" aria-expanded={!intake && rightOpen && !!project}
            onClick={() => { if (rightOpen) closeRight(); else openRight(rightTab); }}><IconPanelRight size={16} /></button>
        </div>
      </header>

      {(error || listError) && <div className="dra-live-error dra-live-actions" role="alert">
        <span>{error || listError}</span>
        {listError ? <button type="button" className="dra-btn" onClick={onRetryList}>重新读取项目列表</button>
          : id && <button type="button" className="dra-btn" disabled={working} onClick={() => void refresh()}>重新读取项目</button>}
        {!listError && !awaitingRead && <button type="button" className="dra-btn" onClick={() => setError('')}>关闭</button>}
      </div>}

      <div className="dra-body">
        <div className="dra-live-left" hidden={!leftOpen || intake}>
          <LiveMaterialsRail projects={projects} selected={id} project={project} loadingProjects={loading} busy={busy || !!listError}
            onSelectProject={(next) => { if (next !== id && confirmLeave()) onSelect(next); }} onCreateProject={create}
            onUploadTextOrCsv={(payload) => mutate(() => diagnosisApi.material(id, payload), payload.replaces ? '补件已保存。新版默认仅本地参考。' : '材料已保存。', true)}
            onUploadPdf={(file, title, replaces) => mutate(() => diagnosisApi.pdf(id, file, title, replaces ?? ''), '本地 PDF 已保存。', true)}
            onToggleGrant={(material, allowed) => mutate(() => diagnosisApi.materialGrant(id, material.id,
              allowed ? project?.destination ?? null : null, allowed), allowed ? '材料版本已授权。' : '材料版本授权已撤回。', true)}
            onReadMaterial={(material) => { if (material.anchors[0]) showSource({ material_id: material.id, anchor: material.anchors[0] }); }} />
        </div>

        <main className="dra-main">
          {intake && <LiveIntakeView onIntakeComplete={acceptIntake}
            onSubmittingChange={setSubmittingIntake} onCancel={id ? () => setShowIntake(false) : undefined} />}
          {!intake && !project && <div className="dra-paper dra-container">
              <h1 className="dra-h1">{loading || (id && !error) ? '正在读取本地项目…' : '本地诊断案头'}</h1>
              {!loading && !id && !listError && <p>{missingLink ? '链接中的项目在本地列表中不可用。'
                : projects.length ? '请选择本地项目。' : '在左侧新建项目，开始导入和核对现场材料。'}</p>}
          </div>}
          {project && <div className="dra-container dra-live-surfaces" hidden={intake}>
            <div className="dra-surface-bar">
              <div className="dra-surface-tabs" role="tablist" aria-label="业务认知与诊断连续工作视图">
                {project.visit_available && <button type="button" role="tab" id="desk-visit-tab" aria-controls="desk-visit"
                  aria-selected={activeTab === 'visit'} className={surfaceClass(activeTab, 'visit')}
                  onClick={() => setActiveTab('visit')}>现场下一问</button>}
                <button type="button" role="tab" id="desk-discovery-tab" aria-controls="desk-discovery"
                  aria-selected={activeTab === 'discovery'} className={surfaceClass(activeTab, 'discovery')}
                  onClick={() => setActiveTab('discovery')}>
                  <IconGitBranch size={14} /><span>业务脉络与假设</span>
                  {fogCount > 0 && <span className="dra-tag dra-tag-amber">{fogCount} 迷雾</span>}
                </button>
                <button type="button" role="tab" id="desk-interview-tab" aria-controls="desk-interview"
                  aria-selected={activeTab === 'interview'} className={surfaceClass(activeTab, 'interview')}
                  onClick={() => setActiveTab('interview')}>
                  <IconMic size={14} /><span>分角色访谈准备</span>
                </button>
                <button type="button" role="tab" id="desk-diagnosis-tab" aria-controls="desk-diagnosis"
                  aria-selected={activeTab === 'diagnosis'} className={surfaceClass(activeTab, 'diagnosis')}
                  onClick={() => setActiveTab('diagnosis')}>
                  <IconFileCheck size={14} /><span>诊断与工作稿</span>
                </button>
              </div>
            </div>

            {project.visit_available && <div role="tabpanel" id="desk-visit" aria-labelledby="desk-visit-tab" hidden={activeTab !== 'visit'}>
              <VisitPanel project={project} busy={busy} onSource={showSource} onDirty={setVisitDirty}
                onMaterials={() => { setLeftOpen(true); if (compactDesk()) setRightOpen(false); }} />
            </div>}

            <div role="tabpanel" id="desk-discovery" aria-labelledby="desk-discovery-tab" hidden={activeTab !== 'discovery'}>
              <LiveDiscoveryCanvas projectTitle={project.title} destination={project.destination}
                grantedCount={grantedCount} envelope={envelope} envelopeUnavailable={!!envelopeError}
                synthesisRunning={!!activeSynthesis} diagnosisRunning={!!(activeRun || runIntent)}
                pendingSynthesis={!!synthesisIntent} busy={busy}
                focusedNodeId={focusNode?.id} focusedNodeSource={focusNode?.source} focusRequestVersion={focusNode?.version}
                manualMergeNeeded={candidateReview?.code === 'discovery_manual_review_required'}
                conflictNotice={candidateReview?.code === 'discovery_conflict' ? candidateReview.message : null}
                staleCandidateNotice={candidateReview?.code === 'discovery_candidate_stale' ? candidateReview.message : null}
                onSynthesize={synthesize} onCancelSynthesis={async (runId) => {
                  await mutate(() => discoveryApi.cancelSynthesis(id, runId), '业务脉络取消请求已处理。', true);
                }}
                onRecoverSynthesis={async () => {
                  if (synthesisIntent && synthesisIntent.destination === project.destination) await startSynthesis(synthesisIntent);
                }}
                onClearSynthesis={() => setSynthesisIntent(null)}
                onConfirmCandidate={async (options) => {
                  if (interviewDirty) {
                    setError('先保存或放弃访谈提纲内尚未保存的编辑，再确认脉络。');
                    return;
                  }
                  await confirmCandidate(options);
                }}
                onInspectEvidence={showSource} onJumpToInterview={() => setActiveTab('interview')}
                onSendHypothesisToDiagnosis={bridgeHypothesis}
                onReloadEnvelope={() => readEnvelope()} />
            </div>

            <div role="tabpanel" id="desk-interview" aria-labelledby="desk-interview-tab" hidden={activeTab !== 'interview'}>
              <LiveInterviewCanvas envelope={envelope} textMaterials={project.materials.filter((material) => material.kind === 'text')}
                canSynthesize={!!project.destination && grantedCount > 0 && !activeRun && !runIntent && !activeSynthesis && !synthesisIntent}
                saving={working} busy={busy || !!envelopeError} onSaveInterviewKit={saveInterview} onDirtyChange={setInterviewDirty}
                onInspectEvidence={showSource} onJumpToNode={(nodeId, source) => {
                  setFocusNode((current) => ({ id: nodeId, source, version: (current?.version ?? 0) + 1 }));
                  setActiveTab('discovery');
                  window.requestAnimationFrame(() => document.getElementById(`discovery-node-${nodeId}`)?.focus());
                }}
                onResynthesizeFromTranscript={async () => {
                  setActiveTab('discovery');
                  await synthesize('结合最新访谈转写与已授权材料，更新业务脉络节点状态与待核未知。');
                }} />
            </div>

            <div role="tabpanel" id="desk-diagnosis" aria-labelledby="desk-diagnosis-tab" hidden={activeTab !== 'diagnosis'}>
              <LiveEditorialCanvas project={project} draftText={draftText} draftDirty={draftDirty}
                savingDraft={savingDraft} busy={busy} conflict={conflict} draftHistory={draftHistory} onChangeDraftText={editText}
                onSaveDraft={() => save()} onResolveConflictKeepMine={() => save(conflict?.serverDraft)}
                onResolveConflictUseServer={() => setEdit(null)}
                onToggleDraftGrant={async (allowed) => { await mutate(() => diagnosisApi.draftGrant(id, project.draft.revision,
                  allowed ? project.destination : null, allowed), allowed ? '当前保存稿已授权。' : '本项目工作稿授权已撤回。'); }}
                onLoadDraftHistory={readHistory} onRestoreDraftRevision={loadVersion} onAdoptProposal={adoptProposal}
                onInspectCitation={showSource} onPrepareSuggestedQuestion={prepareQuestion} onCopyDraft={() => void copy()} />
            </div>
          </div>}
        </main>

        {project && <LivePartnerRail project={project} activeTab={rightTab} hidden={!rightOpen || intake} questionInput={question}
          busy={busy} draftDirty={draftDirty} activeRun={activeRun} pendingIntent={runIntent} citation={citation}
          discoveryPending={!!(activeSynthesis || synthesisIntent)}
          onChangeTab={setRightTab} onClose={closeRight} onChangeQuestion={setQuestion} onStartRun={onStartRun}
          onRecoverRun={() => { if (runIntent && runIntent.destination === project.destination) void startRun(runIntent); }}
          onClearRun={() => setRunIntent(null)}
          onCancelRun={(runId) => void mutate(() => diagnosisApi.cancel(id, runId), '取消请求已处理。')}
          onInspectCitation={showSource} onAdoptProposal={adoptProposal} onAdoptResearchText={(value) => {
            if (busy) return;
            append(value);
            setActiveTab('diagnosis');
          }} />}
      </div>
      {project && !intake && activeTab !== 'diagnosis' && envelopeError &&
        <div className="dra-live-error dra-live-actions" role="alert">
          <span>{envelopeError}</span>
          <button type="button" className="dra-btn" disabled={busy} onClick={() => void readEnvelope()}>重新读取脉络</button>
        </div>}
      {notice && <div role="status" className="dra-toast indigo">{notice}</div>}
    </div>
  );
}

function compactDesk() {
  return window.matchMedia?.('(max-width: 900px)').matches ?? false;
}

function surfaceClass(active: Surface, target: Surface) {
  return `dra-surface-tab ${active === target ? 'active' : ''}`;
}

function discoveryMessage(failure: unknown) {
  return failure instanceof DiscoveryApiError ? failure.message : diagnosisError(failure);
}

export default LiveUnifiedWorkspace;
