import type { Citation, Project, VisitEdit, VisitPage, VisitQuestion, VisitWords } from '../../fieldwork/diagnosisClient';

export const choices = { needed: '仍需核实', deferred: '暂缓', cancelled: '取消这一问', declined: '不采纳提议' };
export const labels = { role: '找谁', opening: '第一句', stop_condition: '什么答案会改变方案',
  alternative: '另一种解释', gap: '还缺什么', keep: '仍然保留' };

export function position(row: VisitPage['records'][number]) {
  const place = row.kind === 'csv' && 'row' in row ? `第 ${row.row} 行`
    : row.kind === 'text' ? `第 ${row.line_start}–${row.line_end} 行`
    : row.kind === 'pdf' ? `第 ${row.page_start} 页` : row.anchor;
  return `${row.title} · v${row.version} · ${place}`;
}

export function Records({ page, onSource, support = false }: {
  page: VisitPage; onSource: (ref: Citation) => void; support?: boolean;
}) {
  const [first] = page.records;
  const paired = [page.selection.left, page.selection.right];
  const start = page.suggestion?.comparison ? 2 : 1;
  const rows = support ? page.records.slice(start) : page.records.slice(0, start);
  return <div className="visit-records">
    {rows.map((row, i) => <div className="visit-record" key={row.material_id + row.anchor}>
      <button type="button" onClick={() => onSource({ material_id: row.material_id, anchor: row.anchor })}>
        {support ? i ? '上下文' : '补件' : i ? '对照' : '样本'} · {position(row)} ↗
      </button>
      {'cells' in row ? <dl>{row.cells.map(({ column, value }, n) =>
        <div key={column} className={page.pair && first.material_id === row.material_id
          ? paired.includes(String(n)) ? 'paired' : ''
          : i === 1 && 'cells' in first && first.material_id === row.material_id && first.cells[n]?.value !== value ? 'diff' : ''}>
          <dt>{column}</dt><dd>{value.trim() ? value : '空白'}</dd></div>)}</dl>
      : 'text' in row && <blockquote>{row.text}</blockquote>}
    </div>)}
    {!support && <details><summary>{page.suggestion?.origin === 'local' ? '本机核查' : '模型实读'} · {page.suggestion?.coverage.map(c =>
      `${c.inspected.length} / ${c.total} ${c.kind === 'csv' ? '行' : c.kind === 'text' ? '段' : '页'}`).join('、')}</summary>
      {page.suggestion?.coverage.map(c => <p key={c.material_id}>
        v{c.version} · {c.material_id} · {c.inspected.join('、') || '未逐条读取'}<br />
        {c.columns.length > 0 && <>同行字段 {c.columns.join('、')}。</>}
        {c.calculations.length > 0 && <>另有单列汇总 {c.calculations.join('、')}，不计入整行。</>}
      </p>)}
      {page.suggestion?.local_coverage?.map(c => <p key={c.material_id}>另在本机对照 · v{c.version} · {c.inspected.join('、')}，不计入模型实读。</p>)}
      <p>{page.suggestion?.limit}</p>
    </details>}
  </div>;
}

type Locator = VisitQuestion['case'];

export function describe(ref: Locator, project: Project, page?: VisitPage) {
  const title = project.materials.find(m => m.id === ref.material_id)?.title ?? '原材料';
  const duplicate = project.materials.some(m => m.id !== ref.material_id && m.title === title && m.version === ref.version);
  const label = page?.options.find(o => o.anchor === ref.anchor)?.label;
  return `${title}${duplicate ? ' · ' + ref.material_id : ''} · v${ref.version} · ${label ?? ref.anchor}`;
}

export function changedCase(from: Locator, to: Locator) {
  return from.material_id !== to.material_id || from.version !== to.version || from.anchor !== to.anchor;
}

export type Carry = { origin: Locator; from: string; fields: (keyof VisitWords | Exclude<keyof VisitEdit, 'words'>)[] };
export function CarryDecision({ carry, target, edit, onConfirm }: {
  carry: Carry; target: string; edit: VisitEdit; onConfirm: () => void;
}) {
  const values = { ...edit, ...edit.words, decision: choices[edit.decision] };
  const names = { ...labels, scope: '带走范围', observation: '新增观察', decision: '下一步', reason: '为什么这样选' };
  return <div className="visit-prior visit-carry">
    <strong>换了样本，以下内容从原问带来</strong>
    <p>{carry.from} → {target}</p>
    <dl>{carry.fields.map(k => <div key={k}><dt>{names[k]}</dt><dd>{values[k] || '已清空'}</dd></div>)}</dl>
    <p>请先在编辑框中改掉不适用的内容。确认后才能保存或带走。</p>
    <button type="button" className="dra-btn" onClick={onConfirm}>确认沿用到这笔</button>
  </div>;
}

export function Supplement({ page, previous, onSource, onAttach, onDismiss }: {
  page: VisitPage; previous?: string; onSource: (ref: Citation) => void;
  onAttach?: () => void; onDismiss: () => void;
}) {
  const ref = page.suggestion?.supplement;
  if (!ref) return null;
  const count = page.records.length - (page.suggestion?.comparison ? 2 : 1);
  const scope = (page.suggestion?.local_coverage ?? page.suggestion?.coverage)?.find(c => c.material_id === ref.material_id);
  return <div className="visit-support">
    <strong>{onAttach ? '待对照' : '本版补件'} · 选中 {ref.anchor}{count > 1 && `，附后续 ${count - 1} 段上下文`}
      {scope && ` · 本机核查该材料 ${scope.inspected.length} / ${scope.total} ${scope.kind === 'text' ? '段' : scope.kind === 'pdf' ? '页' : '行'}`}</strong>
    <Records page={page} onSource={onSource} support />
    <p>仅供对照。是否同一件、是否满足上面的条件仍待核。</p>
    {onAttach && <>
      <p>每版只选一处补件。{previous && `收下或采用新问后将替换「${previous}」。`}</p>
      <div className="visit-bar">
        <button type="button" className="dra-btn dra-btn-indigo" onClick={onAttach}>只收补件，原问不变</button>
        <button type="button" className="dra-btn" onClick={onDismiss}>放弃这次对照</button>
      </div>
    </>}
  </div>;
}
