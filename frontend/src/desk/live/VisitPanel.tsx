import { useEffect, useRef, useState } from 'react';
import {
  diagnosisApi, diagnosisError, DiagnosisRequestError, type Citation, type Project, type Selection,
  type VisitEdit, type VisitPage, type VisitWords,
} from '../../fieldwork/diagnosisClient';
import { pairLabel, PairScope, PairSelector, ReviewWords } from './VisitComparison';
import { CarryDecision, changedCase, choices, describe, labels, position, Records, Supplement, type Carry } from './VisitDecisions';
import './visit.css';

function words(q: VisitWords): VisitWords {
  return { role: q.role, opening: q.opening, stop_condition: q.stop_condition,
    alternative: q.alternative, keep: q.keep, gap: q.gap };
}

function sameSelection(a: Selection, b: Selection) {
  return Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(k => a[k] === b[k]);
}

function savedSelection(page: VisitPage) {
  const note = page.current;
  if (!note || [note.case, note.comparison].some(r => r && !page.available.includes(r.material_id))) return null;
  if (!note.supplement || page.available.includes(note.supplement.material_id)) return note.selection;
  const { supplement, passage, ...base } = note.selection;
  return base;
}

type Props = { project: Project; busy: boolean; onSource: (ref: Citation) => void;
  onMaterials: () => void; onDirty: (dirty: boolean) => void };

export function VisitPanel({ project, busy, onSource, onMaterials, onDirty }: Props) {
  const [page, setPage] = useState<VisitPage | null>(null);
  const [edit, setEdit] = useState<VisitEdit | null>(null);
  const [proposal, setProposal] = useState<VisitWords | null>(null);
  const [comparison, setComparison] = useState<VisitPage | null>(null);
  const [carry, setCarry] = useState<Carry | null>(null);
  const [blocked, setBlocked] = useState('');
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(false);
  const dirty = useRef(false);
  const request = useRef<AbortController | null>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const retry = useRef({ body: '', key: '' });
  const id = project.id;
  const disabled = loading || busy;
  const previousProject = useRef(project);

  useEffect(() => {
    if (comparison?.suggestion?.supplement) sheet.current?.scrollIntoView?.({ block: 'start' });
  }, [comparison]);

  function mark(value: boolean) {
    dirty.current = value;
    onDirty(value);
  }

  async function load(selection: Selection = {}, explicit = false, preserve = false, added: string[] = []) {
    if (explicit && dirty.current && !window.confirm('换样本会放弃未保存的现场编辑，继续吗？')) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError('');
    setPreview(null);
    setProposal(null);
    setComparison(null);
    setNotice('');
    try {
      const next = await diagnosisApi.visit(id, selection, controller.signal);
      if (controller.signal.aborted) return;
      if (preserve && page && edit) {
        if (page.serial !== next.serial) {
          setBlocked('另一窗口已保存新版。当前编辑尚未写入，请先核对。');
          return;
        }
        const incoming = [...new Set([...(page.incoming ?? []), ...(next.incoming ?? []), ...added])];
        setPage({ ...next, incoming: incoming.filter(mid => next.available.includes(mid)) });
        setBlocked('');
        return;
      }
      setBlocked('');
      const last = next.current;
      const original = savedSelection(next);
      const saved = original && sameSelection(original, next.selection) ? last : null;
      const q = saved ?? next.suggestion;
      const source = explicit && page?.suggestion ? page.suggestion : last;
      const scope = saved?.scope ?? (explicit ? edit?.scope : last?.scope) ?? '';
      // Direct switches start a fresh question. Only the operator's scope travels.
      const prior = explicit && carry?.fields.includes('scope') ? carry : null;
      const origin = prior?.origin ?? source?.case;
      setCarry(!saved && scope && origin && q && changedCase(origin, q.case)
        ? { origin, from: prior?.from ?? describe(origin, project, explicit && page ? page : undefined), fields: ['scope'] }
        : null);
      setPage(next);
      setEdit(q ? { words: words(q), decision: saved?.decision ?? 'needed',
        reason: saved?.reason ?? next.why, observation: '', scope } : null);
      mark(false);
    } catch (e) {
      if (controller.signal.aborted) return;
      setError(diagnosisError(e));
      if (e instanceof DiagnosisRequestError && e.status === 409) {
        setPage(null);
        setEdit(null);
        mark(false);
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  useEffect(() => {
    const prior = previousProject.current;
    previousProject.current = project;
    if (!page || !edit) {
      void load();
    } else {
      // Re-read the exact selection, including a manually chosen middle row.
      // A new independent source does not invalidate the editor.
      const used = page.records.map(r => r.material_id);
      const withdrawn = used.some(mid => prior.materials.find(m => m.id === mid)?.grant_destination &&
        !project.materials.find(m => m.id === mid)?.grant_destination);
      const replaced = project.materials.some(m => m.replaces && used.includes(m.replaces));
      if (withdrawn) {
        setCarry(null);
        setPage(null);
        setEdit(null);
        setPreview(null);
        setProposal(null);
        setComparison(null);
        mark(false);
        setError('所选依据的授权已撤回，相关内容已隐藏。');
      } else if (replaced && dirty.current) {
        setPreview(null);
        setProposal(null);
        setComparison(null);
        setBlocked('所选材料已换版。下方保留手上这句，旧行号不会自动套用。请先核对新版。');
      } else if (replaced) void load();
      else {
        const added = project.materials.filter(m => !m.replaces && !prior.materials.some(p => p.id === m.id));
        void load(page.selection, false, true, added.map(m => m.id));
      }
    }
    return () => request.current?.abort();
  }, [project]);

  function change(patch: Partial<VisitEdit>) {
    if (!edit) return;
    setEdit({ ...edit, ...patch });
    setPreview(null);
    setNotice('');
    mark(true);
  }

  async function act(task: () => Promise<void>) {
    if (disabled) return;
    setLoading(true);
    setError('');
    setNotice('');
    try { await task(); }
    catch (e) {
      if (e instanceof DiagnosisRequestError && e.status === 409) {
        setPreview(null);
        setProposal(null);
        setPage(null);
      }
      setError(diagnosisError(e));
    } finally { setLoading(false); }
  }

  if (!page) return <div className="visit">
    {error ? <><p role="alert">{error}</p>
      {dirty.current && <p>编辑未写入，重新读取会放弃这次编辑。</p>}
      <button type="button" className="dra-btn" onClick={() => void load({}, true)}>重新读取现场问题</button>
    </> : <p>正在核对原件…</p>}
  </div>;
  const { records, suggestion, current, selection, options } = page;
  if (!suggestion || !edit) return <div className="visit">
    <h1>先选一笔能回放的记录</h1>
    <p>从证据箱导入一段原话或一张 CSV，就可以离线准备问题。撤回的资料不用于选样。</p>
    <button type="button" className="dra-btn" onClick={onMaterials}>打开证据箱</button>
  </div>;

  const material = suggestion.case.material_id;
  const available = project.materials.filter(m => page.available.includes(m.id));
  const extras = available.flatMap(m => m.anchors.filter(a => !records.slice(0, suggestion.comparison ? 2 : 1)
    .some(r => r.anchor === a && r.material_id === m.id))
    .map(anchor => ({ id: m.id, anchor, label: `${m.title} · v${m.version} · ${anchor}` })));
  const active = available.find(m => m.id === material);
  const incoming = available.filter(m => page.incoming?.includes(m.id) && m.id !== material &&
    m.id !== selection.supplement && !m.replaces && m.anchors.length);
  const pair = selection.left ? { left: selection.left, right: selection.right,
    ...(selection.mode ? { mode: selection.mode } : {}) } : undefined;
  const replacement = project.materials.find(m => m.replaces === material && m.active);
  const changedSupport = project.materials.find(m => m.replaces && m.replaces === selection.supplement && m.active);
  const same = current && sameSelection(current.selection, page.selection);
  const original = savedSelection(page);
  const missingSupport = original && current?.supplement && !original.supplement ? current.supplement : null;
  const recovered = missingSupport && original && sameSelection(original, selection);
  const newer = missingSupport && available.find(m => m.replaces === missingSupport.material_id);
  const shown = proposal && comparison ? comparison : page;
  const reviewingPair = !!(proposal && comparison?.pair && !comparison.selection.supplement && comparison.selection.mode);
  const reviewingSupport = !!(proposal && comparison?.suggestion?.supplement);
  const locked = !!(blocked || proposal || carry);
  const dismiss = () => { setProposal(null); setComparison(null); };
  const accept = (next: VisitPage, patch: Partial<VisitWords>, reason?: string) => {
    if (!next.suggestion) return;
    if (changedCase(suggestion.case, next.suggestion.case)) {
      const retained: Carry['fields'] = (Object.keys(labels) as (keyof VisitWords)[]).filter(k => !(k in patch));
      if (reason === undefined) retained.push('reason');
      if (edit.scope) retained.unshift('scope');
      if (edit.observation) retained.push('observation');
      if (edit.decision !== 'needed') retained.push('decision');
      setCarry(retained.length ? { origin: suggestion.case, from: describe(suggestion.case, project, page), fields: retained } : null);
    }
    setPage(next);
    change({ words: { ...edit.words, ...patch }, reason: reason ?? edit.reason });
    dismiss();
  };
  const fields = (keys: (keyof VisitWords)[]) => keys.map(k => <label key={k}>
    <span>{labels[k]}</span>
    <textarea aria-label={labels[k]} value={edit.words[k]} rows={k === 'role' ? 1 : 2} maxLength={360} onChange={e =>
      change({ words: { ...edit.words, [k]: e.target.value } })} />
  </label>);
  const choose = (patch: Selection) => void load(patch, true);
  const compare = (supplement: string, passage: string) => {
    const base: Selection = selection.run ? { run: selection.run } : { material, anchor: suggestion.case.anchor, ...pair };
    return review({ ...base, ...(supplement ? { supplement, passage } : {}) });
  };
  const review = (target: Selection) => void act(async () => {
    const next = await diagnosisApi.visit(id, target);
    if (next.revision !== page.revision || !next.suggestion) {
      throw new DiagnosisRequestError(409, '依据或选择已变化，请重新读取现场问题。');
    }
    setComparison(next);
    setProposal(words(next.suggestion));
    setPreview(null);
  });

  return <div className="visit">
    <header><h1>{project.title}</h1>
      <span>{recovered ? '已恢复原样本和问法 · 未附旧补件' : same ? `我的选择 · 第 ${current.revision} 版` : suggestion.origin === 'model'
        ? '模型提议 · 待核对' : suggestion.origin === 'inspection' ? '根据实读记录拟问' : '本机选样 · 未发送'}</span>
    </header>
    {error && <p role="alert">{error}</p>}
    {blocked && <div role="alert">{blocked}
      {(replacement || changedSupport) && <button type="button" className="dra-btn" disabled={disabled} onClick={() => void act(async () => {
        const target: Selection = replacement ? { material: replacement.id }
          : { ...selection, supplement: changedSupport!.id, passage: changedSupport!.anchors[0] };
        const next = await diagnosisApi.visit(id, target);
        if (next.serial !== page.serial) throw new DiagnosisRequestError(409, '另一窗口已保存新版。');
        setComparison(next);
      })}>核对新版样本</button>}
      {comparison && (replacement || changedSupport) && <>
        <Records page={comparison} onSource={onSource} />
        <Supplement page={comparison} onSource={onSource} onDismiss={dismiss} />
        <button type="button" className="dra-btn" onClick={() => {
          accept(comparison, {}); setBlocked('');
        }}>改用这笔依据，保留手写文字</button>
      </>}
      <button type="button" className="dra-btn"
      onClick={() => void load({}, true)}>重新读取现场问题</button></div>}
    <fieldset disabled={disabled}>
      <div className="visit-bar">
        <select aria-label="样本材料" value={material} onChange={e => choose({ material: e.target.value })}>
          {available.map(m => <option key={m.id} value={m.id}>{m.title} · v{m.version}</option>)}
        </select>
        <select aria-label="换一笔" value={suggestion.case.anchor} onChange={e => choose({ material, anchor: e.target.value, ...pair })}>
          {(options.length ? options : available.find(m => m.id === material)?.anchors.map(anchor =>
            ({ anchor, label: anchor })) ?? []).map(o => <option key={o.anchor} value={o.anchor}>{o.label}</option>)}
        </select>
        {suggestion.comparison && <button className="dra-btn" type="button" onClick={() =>
          choose({ material: suggestion.comparison!.material_id, anchor: suggestion.comparison!.anchor, ...pair })}>改看对照</button>}
        {page.model?.run_id && page.model.run_id !== selection.run && <button className="dra-btn dra-btn-soft-indigo" type="button"
          onClick={() => (current || dirty.current ? review : choose)({ run: page.model!.run_id! })}>看本轮诊断提议</button>}
      </div>
      {!blocked && active?.kind === 'csv' && <PairSelector key={[material, selection.left, selection.right, selection.mode].join('/')}
        columns={active.columns} selection={selection} onSelect={value =>
          (same || dirty.current ? review : choose)({ material, ...value })} />}
      {reviewingPair && active && <p role="status">预览 · {pairLabel(active.columns, shown.selection)} · {
        shown.options.find(o => o.anchor === shown.selection.anchor)?.label}。原问保留，可在下方勾选改动。</p>}
      {!blocked && incoming.length > 0 && <div className="visit-bar visit-incoming">
        <span>可对照的材料 · 你的问法已保留</span>
        {incoming.slice(-3).reverse().map(m => <button type="button" key={m.id} className="dra-btn"
          onClick={() => compare(m.id, m.anchors[0])}>用《{m.title}》对照{options.find(o => o.anchor === suggestion.case.anchor)?.label ?? suggestion.case.anchor}</button>)}
      </div>}
      {current && (!same || page.changed || proposal) && <div className="visit-prior">
        <strong>上次 · {choices[current.decision]}</strong> {current.role}　{current.opening}
        <p>当时的理由　{current.reason}</p>
        {page.changed && !missingSupport && <p>{original
          ? '依据有更新。旧选择仍在，核对后再决定。' : '依据已换版或不可用。保留上次问法，需重新核对样本。'}</p>}
        {missingSupport && <p>旧补件不可用 · {describe(missingSupport, project)}。{recovered && '保存时不会附上旧补件。'}
          {recovered && newer && newer.anchors.length > 0 && !proposal && !blocked &&
            <button type="button" className="dra-btn" onClick={() => compare(newer.id, newer.anchors[0])}>核对新版补件</button>}</p>}
        {!same && !recovered && original && !blocked &&
          <button type="button" className="dra-btn" onClick={() => choose(original)}>
            {missingSupport ? '恢复原问，不附旧补件' : '回到原选择'}</button>}
      </div>}

      <div className="visit-sheet" ref={sheet}>
        <div className="visit-lead">{fields(['role', 'opening'])}</div>
        {fields(['stop_condition'])}
        <Supplement page={shown} onSource={onSource} onDismiss={dismiss}
          previous={suggestion.supplement ? describe(suggestion.supplement, project) : undefined}
          onAttach={reviewingSupport ? () => {
            accept(shown, {});
            setNotice('补件已放入本版，原问和选择未改。请保存这次选择。');
          } : undefined} />
        <details><summary>另一种解释与待核项</summary>{fields(['alternative', 'gap', 'keep'])}</details>
        <p className="visit-why">{shown.why}</p>
        <PairScope page={shown} />
        {proposal && <div>
          {suggestion.supplement && comparison && !reviewingSupport &&
            <p>采用后，本版将不再附上「{describe(suggestion.supplement, project)}」。</p>}
          <ReviewWords key={JSON.stringify([proposal, shown.selection])} value={proposal}
            pairReason={reviewingPair ? shown.why : undefined} supplement={reviewingSupport}
            onApply={(patch, reason) => accept(shown, patch, reason)} onCancel={dismiss} />
        </div>}
        <Records page={shown} onSource={onSource} />
      </div>

      <label><span>带走范围</span><textarea aria-label="带走范围" value={edit.scope} maxLength={360} rows={1}
        placeholder="例如，只看副本，不改原单" onChange={e => change({ scope: e.target.value })} /></label>
      <div className="visit-footer">
        <label><span>下一步</span><select value={edit.decision}
          onChange={e => change({ decision: e.target.value as VisitEdit['decision'] })}>
          {Object.entries(choices).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </select></label>
        <label><span>为什么这样选</span><textarea aria-label="为什么这样选" rows={2} maxLength={600} value={edit.reason}
          onChange={e => change({ reason: e.target.value })} /></label>
      </div>

      <details className="visit-return" open={page.changed || undefined}>
        <summary>回来后 · 记一条观察或对照补件</summary>
        {current?.observation && <p>上次记下　{current.observation}</p>}
        <label><span>新增观察 · 只留本机</span><textarea aria-label="新增观察 · 只留本机" value={edit.observation} rows={2} maxLength={1200}
          placeholder="例如，划除一栏是后来照验收结果回填的，只有销售保存了原始询单。"
          onChange={e => { setProposal(null); setComparison(null); change({ observation: e.target.value }); }} /></label>
        <div className="visit-bar">
          <button type="button" className="dra-btn" disabled={!!blocked || !edit.observation.trim()} onClick={() => void act(async () => {
            setComparison(null);
            setProposal(await diagnosisApi.previewVisit(id, page, edit.observation));
          })}>据此另拟一问</button>
          <select disabled={!!blocked} aria-label="用一份补件对照" value={selection.supplement ? selection.supplement + '/' + selection.passage : ''}
            onChange={e => {
              const [supplement, passage] = e.target.value.split('/');
              compare(supplement, passage);
            }}>
            <option value="">对照已导入的补件</option>
            {extras.map(x => <option value={x.id + '/' + x.anchor} key={x.id + '/' + x.anchor}>{x.label}</option>)}
          </select>
          <button type="button" className="dra-btn" onClick={onMaterials}>打开证据箱</button>
        </div>
      </details>

      {carry && !proposal && !blocked && <CarryDecision carry={carry} target={describe(suggestion.case, project, page)}
        edit={edit} onConfirm={() => setCarry(null)} />}
      <div className="visit-bar">
        <button type="button" className="dra-btn dra-btn-indigo" disabled={locked} onClick={() => void act(async () => {
          const body = { ...edit, revision: page.revision, selection };
          const data = JSON.stringify(body);
          if (retry.current.body !== data) retry.current = { body: data, key: crypto.randomUUID() };
          const saved = await diagnosisApi.saveVisit(id, { ...body, key: retry.current.key });
          mark(false);
          await load();
          setNotice(`已保存第 ${saved.revision} 版，工作稿和日程未改。`);
        })}>保存这次选择</button>
        <button type="button" className="dra-btn" disabled={locked || edit.decision !== 'needed'} onClick={() => void act(async () => {
          await diagnosisApi.checkVisit(id, page);
          setPreview([position(records[0]), `${edit.words.role}　${edit.words.opening}`,
            edit.words.stop_condition, edit.scope, '仅供现场核对，不代表业务承诺。'].filter(Boolean).join('\n'));
        })}>预览带走</button>
        {dirty.current && <span>未保存</span>}
      </div>
      {!locked && preview !== null && <div className="visit-copy">
        <label><span>带走的文字</span><textarea aria-label="带走的文字" value={preview} onChange={e => setPreview(e.target.value)} rows={5} /></label>
        <button type="button" className="dra-btn dra-btn-ink" disabled={!preview.trim()} onClick={() => void act(async () => {
          await diagnosisApi.checkVisit(id, page);
          try { await navigator.clipboard.writeText(preview); setNotice('已复制预览文字。'); }
          catch { setNotice('剪贴板不可用，请手动选择预览文字。'); }
        })}>复制这段文字</button>
        <button type="button" className="dra-btn" onClick={() => setPreview(null)}>收起预览</button>
      </div>}
    </fieldset>
    {notice && <p role="status">{notice}</p>}
    {page.history.length > 0 && <details><summary>历次选择 · 最近 {page.history.length} 版</summary>
      {page.history.map(note => <article key={note.revision}><strong>第 {note.revision} 版　</strong>
        {'hidden' in note ? '依据已失效，内容已隐藏。' : <>
          {choices[note.decision]} · {note.role}　{note.opening}
          {note.selection.left && <p>{pairLabel(note.coverage[0].columns, note.selection)}</p>}
          <p>选择理由　{note.reason}</p><p>改变条件　{note.stop_condition}</p>
          <p>另一种解释　{note.alternative}</p><p>还缺什么　{note.gap}</p><p>仍然保留　{note.keep}</p>
          {note.scope && <p>带走范围　{note.scope}</p>}
          {note.observation && <p>当时观察　{note.observation}</p>}
          <div className="visit-bar">{[note.case, note.comparison, note.supplement].map((r, i) => r && <button className="dra-btn" type="button"
            key={r.material_id + r.anchor} onClick={() => onSource(r)}>
            {['样本', '对照', '补件 · 关联待核'][i]} · {describe(r, project)}</button>)}</div>
        </>}
      </article>)}
    </details>}
  </div>;
}
