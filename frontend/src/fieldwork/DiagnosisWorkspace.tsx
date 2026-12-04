import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { diagnosisApi, diagnosisError, type Citation, type Draft, type Project, type ProjectIndex } from "./diagnosisClient";
import { DiagnosisDraftHistory } from "./diagnosisDraftHistory";
import { DiagnosisMaterials, DiagnosisSourceReader } from "./diagnosisEvidence";
import { activeDiagnosis, DiagnosisCitationList, DiagnosisProposals, DiagnosisRun } from "./diagnosisProposals";
import { DiagnosisResearch } from "./diagnosisResearch";
import "./diagnosisWorkspace.css";

export function DiagnosisWorkspace() {
  const [selected, setSelected] = useState(() => new URLSearchParams(window.location.search).get("project") ?? "");
  const [index, setIndex] = useState<ProjectIndex | null>(null);
  const [indexError, setIndexError] = useState("");
  const [indexAttempt, setIndexAttempt] = useState(0);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [dirty, setDirty] = useState(false);
  const [navigationError, setNavigationError] = useState("");
  const createLock = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.projects(controller.signal).then(
      (value) => { if (!controller.signal.aborted) { setIndex(value); setIndexError(""); } },
      (error: unknown) => { if (!controller.signal.aborted) setIndexError(diagnosisError(error)); },
    );
    return () => controller.abort();
  }, [indexAttempt]);

  useEffect(() => {
    if (!dirty) return;
    function protectEdit(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", protectEdit);
    return () => window.removeEventListener("beforeunload", protectEdit);
  }, [dirty]);

  function open(id: string) {
    if (dirty && selected !== id) {
      setNavigationError("工作稿有未保存编辑。请先保存或明确放弃这些编辑，再切换项目。");
      return;
    }
    const address = new URL(window.location.href);
    if (id) address.searchParams.set("project", id);
    else address.searchParams.delete("project");
    window.history.replaceState(null, "", address);
    setNavigationError("");
    setSelected(id);
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title.trim() || createLock.current) return;
    createLock.current = true;
    setCreating(true);
    setIndexError("");
    try {
      const project = await diagnosisApi.create(title.trim());
      setIndex((old) => old && { ...old, projects: [...old.projects, { id: project.id, title: project.title }] });
      setTitle("");
      open(project.id);
    } catch (error) {
      setIndexError(diagnosisError(error));
      setIndexAttempt((value) => value + 1);
    } finally {
      setCreating(false);
      createLock.current = false;
    }
  }

  return <div className="fd-shell">
    <a className="fd-skip" href="#fd-main">跳到主要内容</a>
    <header className="fd-top">
      <a className="fd-brand" href="/fieldwork/diagnosis"><span aria-hidden="true" className="fd-mark">D</span><strong>DRA</strong><span>现场工作台</span></a>
      <div className="fd-top-actions">
        {index && <label className="fd-project-select"><span>本地项目</span><select value={selected} disabled={creating}
          onChange={(event) => open(event.target.value)}>
          <option value="">{selected ? "＋ 新建项目" : "选择已有项目"}</option>
          {selected && !index.projects.some((item) => item.id === selected) && <option value={selected}>当前链接的项目</option>}
          {index.projects.map((item) => <option value={item.id} key={item.id}>{item.title}</option>)}
        </select></label>}
        <a href="/fieldwork">北辰演示</a>
        <a href="/">决策研究</a>
      </div>
    </header>
    <main id="fd-main" tabIndex={-1}>
      {indexError && <div className="fd-banner fd-error" role="alert"><p>{indexError}</p>
        <button type="button" className="fd-secondary" onClick={() => setIndexAttempt((value) => value + 1)}>重新读取项目列表</button>
      </div>}
      {navigationError && dirty && <p className="fd-banner fd-error" role="alert">{navigationError}</p>}
      {selected ? <ProjectSession key={selected} id={selected} onDirty={setDirty} /> : <section className="fd-empty" aria-labelledby="fd-empty-title">
        <div className="fd-hero">
          <h1 id="fd-empty-title">业务诊断与机会评估</h1>
          <p>带上现场记录和样本表，判断这周先验证什么。你可以回读建议依据，并把有用的部分整理进自己的工作稿。</p>
        </div>
        {index ? <form className="fd-card fd-form fd-new" onSubmit={(event) => void create(event)}>
          <h2>从自己的项目开始</h2>
          <label>项目名称<input value={title} disabled={creating} maxLength={100} onChange={(event) => setTitle(event.target.value)}
            autoComplete="off" placeholder="例如，仓库交接改善" required /></label>
          <div className="fd-actions"><button type="submit" disabled={creating || !title.trim()}>{creating ? "正在创建…" : "创建项目"}</button></div>
          {index.projects.length > 0 && <><h3>继续已有项目</h3><ul className="fd-citations">
            {index.projects.map((item) => <li key={item.id}><button className="fd-secondary" type="button" disabled={creating}
              onClick={() => open(item.id)}>{item.title}</button></li>)}
          </ul></>}
        </form> : !indexError && <p role="status">正在读取项目列表…</p>}
      </section>}
    </main>
  </div>;
}

type DraftEdit = { base: Draft; text: string; addedSources: string[]; addedProposals: string[]; comparison?: Draft };

function ProjectSession({ id, onDirty }: { id: string; onDirty: (dirty: boolean) => void }) {
  const [project, setProject] = useState<Project | null>(null);
  const [edit, setEdit] = useState<DraftEdit | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [working, setWorking] = useState(false);
  const [awaitingRead, setAwaitingRead] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [copyMessage, setCopyMessage] = useState("");
  const [copyError, setCopyError] = useState("");
  const trigger = useRef<HTMLElement | null>(null);
  const draftBox = useRef<HTMLTextAreaElement>(null);
  const locked = useRef(false);
  const sequence = useRef(0);
  const dirty = !!edit && (edit.text !== edit.base.text || edit.addedSources.length > 0 || edit.addedProposals.length > 0);
  const serverDraft = project?.draft;
  const text = dirty ? edit.text : serverDraft?.text ?? "";
  const conflict = !!(dirty && serverDraft && serverDraft.revision !== edit.base.revision);
  const comparison = dirty ? conflict ? serverDraft : edit.comparison : undefined;
  const hasRunning = !!project?.runs.some((run) => activeDiagnosis.has(run.status));
  const blocked = working || awaitingRead;
  const currentDraftHasGrant = !!(serverDraft?.granted || serverDraft?.grant_destination);
  const canRevokeDraft = currentDraftHasGrant || !!serverDraft?.historical_grants;

  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);

  const read = useCallback(async (signal?: AbortSignal) => {
    const token = ++sequence.current;
    try {
      const value = await diagnosisApi.project(id, signal);
      if (!signal?.aborted && token === sequence.current) {
        setProject(value);
        return true;
      }
    } catch (failure) {
      if (!signal?.aborted && token === sequence.current) throw failure;
    }
    return false;
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal).catch((failure: unknown) => setError(diagnosisError(failure)));
    return () => controller.abort();
  }, [read]);

  useEffect(() => {
    if (!hasRunning || blocked) return;
    const controller = new AbortController();
    let timer: number;
    async function observe() {
      try {
        await read(controller.signal);
      } catch (failure) {
        if (!controller.signal.aborted) setError(`诊断状态读取失败。${diagnosisError(failure)}`);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(() => void observe(), 1_500);
      }
    }
    timer = window.setTimeout(() => void observe(), 1_500);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [blocked, hasRunning, read]);

  async function refresh() {
    if (working || locked.current) return;
    setError("");
    const result = await read().catch((failure: unknown) => { setError(diagnosisError(failure)); return false; });
    if (result) setAwaitingRead(false);
  }

  async function mutate(task: () => Promise<unknown>, success: string) {
    if (locked.current || awaitingRead) return false;
    locked.current = true;
    setWorking(true);
    setError("");
    setNotice("");
    let accepted = false;
    let mutationError = "";
    try {
      await task();
      accepted = true;
    } catch (failure) {
      mutationError = diagnosisError(failure);
      setError(mutationError);
    }
    try {
      const updated = await read();
      if (accepted && updated) setNotice(success);
      return accepted && updated;
    } catch (failure) {
      if (accepted) {
        setAwaitingRead(true);
        setError("服务已接受操作，但当前回读失败。请先重新读取项目，核对最新状态。");
      } else {
        setError(`${mutationError} 重新读取项目时也遇到问题。${diagnosisError(failure)}`);
      }
      return false;
    } finally {
      locked.current = false;
      setWorking(false);
    }
  }

  function editText(value: string) {
    if (!serverDraft) return;
    const basis = dirty ? edit : { base: serverDraft, text, addedSources: [], addedProposals: [] };
    setCopyMessage("");
    setCopyError("");
    setEdit({ ...basis, text: value });
  }

  function append(value: string, sourceIds: string[] = [], proposalId?: string) {
    if (!serverDraft || blocked) return;
    const basis = dirty ? edit : { base: serverDraft, text, addedSources: [], addedProposals: [] };
    setEdit({ ...basis, text: basis.text ? `${basis.text}\n\n${value}` : value,
      addedSources: [...new Set([...basis.addedSources, ...sourceIds])],
      addedProposals: proposalId ? [...new Set([...basis.addedProposals, proposalId])] : basis.addedProposals });
    setCopyMessage("");
    setCopyError("");
    draftBox.current?.focus({ preventScroll: false });
  }

  async function save() {
    if (!edit || !project || !dirty || conflict) return;
    await mutate(async () => {
      const saved = await diagnosisApi.draft(id, edit.base.revision, edit.text, edit.addedSources, edit.addedProposals);
      setProject((current) => current && { ...current, draft: saved });
      setEdit(null);
    }, "工作稿已保存。");
  }

  async function copy() {
    setCopyMessage("");
    setCopyError("");
    try {
      await navigator.clipboard.writeText(text);
      setCopyMessage(dirty ? "已复制当前未保存的工作稿。" : "已复制工作稿。");
    } catch {
      draftBox.current?.select();
      setCopyError("浏览器未能写入剪贴板。已选中工作稿正文，可以手动复制。");
    }
  }

  function readSource(target: Citation) {
    if (!citation) trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setCitation(target);
  }

  return <>
    {error && <div className="fd-banner fd-error" role="alert"><p>{error}</p>
      <button type="button" className="fd-secondary" disabled={working} onClick={() => void refresh()}>重新读取项目</button></div>}
    {!project && !error && <p className="fd-banner" role="status">正在读取项目…</p>}
    {project && <>
      <div className="fd-project-head">
        <div><h1>{project.title}</h1><p>业务诊断与机会评估</p></div>
        <nav aria-label="项目工作区"><a href="#fd-materials">材料</a><a href="#fd-diagnosis">诊断</a>
          <a href="#fd-editor">工作稿</a><a href="#fd-public">公开研究</a></nav>
      </div>
      <div className="fd-layout">
        <div className="fd-lane">
          {project.destination && <p className="fd-model-note">诊断目的地 <strong>{project.destination}</strong>。下方授权只用于此项目的诊断。</p>}
          <DiagnosisMaterials project={project} busy={blocked} mutate={mutate} onRead={readSource} />
          <DiagnosisRun project={project} dirty={dirty} busy={blocked} mutate={mutate} />
          <DiagnosisProposals project={project} busy={blocked} onRead={readSource} append={append} />
          <DiagnosisResearch project={project} busy={blocked} append={append} />
        </div>
        <aside className="fd-editor fd-card" id="fd-editor" aria-labelledby="fd-editor-title">
          <div className="fd-section-head"><h2 id="fd-editor-title">我的工作稿</h2><span>{dirty ? "未保存" : "已保存"}</span></div>
          {comparison && <div className={conflict ? "fd-compare-draft fd-error" : "fd-compare-draft fd-context"}>
            {conflict ? <p role="alert">工作稿已有更新。你的未保存编辑已保留。</p>
              : <p>可以从下方文字复制所需内容。再次保存时，将以「工作稿正文」的全文作为新版本。</p>}
            <label>核对最新已保存文字<textarea value={comparison.text} readOnly rows={5} placeholder="（空白稿件）" /></label>
            {conflict && <div className="fd-actions">
              <button type="button" className="fd-secondary" disabled={blocked} onClick={() => setEdit(null)}>使用最新已保存稿</button>
              <button type="button" className="fd-secondary" disabled={blocked}
                onClick={() => setEdit({ ...edit!, base: project.draft, comparison: project.draft })}>继续手动合稿</button>
            </div>}
          </div>}
          <label>工作稿正文<textarea ref={draftBox} rows={12} maxLength={24000} value={text} readOnly={blocked} onChange={(event) => editText(event.target.value)}
            placeholder="记录你准备交接的判断、依据、待核问题和下一步。" /></label>
          <div className="fd-actions">
            <button type="button" disabled={!dirty || conflict || blocked} onClick={() => void save()}>保存工作稿</button>
            <button type="button" className="fd-secondary" disabled={!text} onClick={() => void copy()}>复制工作稿</button>
            {dirty && !conflict && <button type="button" className="fd-plain" disabled={blocked} onClick={() => setEdit(null)}>放弃未保存编辑</button>}
          </div>
          {copyMessage && <p className="fd-feedback" role="status">{copyMessage}</p>}
          {copyError && <p className="fd-error" role="alert">{copyError}</p>}
          {!!project.draft.proposal_basis?.length && <section aria-label="工作稿依据">
            <details className="fd-disclosure">
              <summary>工作稿依据</summary>
              {project.draft.proposal_basis.map((basis) => <div className="fd-draft-basis" key={basis.id}>
                <p className="fd-muted">诊断运行 {basis.id}</p>
                <DiagnosisCitationList citations={basis.citations} project={project} onRead={readSource} />
              </div>)}
            </details>
          </section>}
          <DiagnosisDraftHistory projectId={id} currentRevision={project.draft.revision} />
          {(project.destination || canRevokeDraft) && <div className="fd-draft-permission">
            <p className="fd-muted">{project.draft.granted ? "当前已保存版本已授权诊断。" : currentDraftHasGrant
              ? `当前已保存版本仍授权给此前目的地 ${project.draft.grant_destination}。` : "当前已保存版本仅留在项目内。"}
              {project.draft.historical_grants && "此项目还有已授权的旧稿。撤回工作稿授权将撤回所有版本的授权。"}
              {dirty && project.destination && "保存新的修订后，可授权该版本。"}</p>
            {project.destination && !project.draft.granted && <button type="button" className="fd-secondary"
              disabled={blocked || dirty || !project.draft.text.trim()}
              onClick={() => void mutate(() => diagnosisApi.draftGrant(id, project.draft.revision, project.destination, true),
                "当前工作稿已授权给诊断目的地。")}>{currentDraftHasGrant ? "改为授权当前工作稿给此模型" : "授权当前工作稿"}</button>}
            {canRevokeDraft && <button type="button" className="fd-secondary" disabled={blocked}
              onClick={() => void mutate(() => diagnosisApi.draftGrant(id, project.draft.revision,
                project.draft.grant_destination ?? project.destination, false), currentDraftHasGrant
                ? "工作稿的诊断授权已撤回。" : "此前工作稿的诊断授权已撤回。")}>{currentDraftHasGrant
                ? "撤回工作稿授权" : "撤回此前工作稿授权"}</button>}
          </div>}
        </aside>
      </div>
      {(notice || working) && <p className="fd-toast" role="status">{working ? "正在处理并核对项目状态…" : notice}</p>}
      {citation && <DiagnosisSourceReader key={`${citation.material_id}:${citation.anchor}`} project={project} citation={citation}
        onRead={readSource} onClose={() => { setCitation(null); window.requestAnimationFrame(() => trigger.current?.focus()); }} />}
    </>}
  </>;
}
