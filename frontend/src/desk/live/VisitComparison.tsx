import { useState } from 'react';
import type { Selection, VisitPage, VisitWords } from '../../fieldwork/diagnosisClient';

export function pairLabel(columns: string[], selection: Selection) {
  const a = columns[+selection.left], b = columns[+selection.right];
  if (!a || !b) return '';
  if (selection.mode === 'text') return `手选原文 · ${a} 与 ${b}`;
  if (selection.mode === 'identity') return `核对是否同一对象 · ${a} 与 ${b}`;
  return `${selection.mode === 'quantity' ? '手选数量' : '数量试算'} · ${b} 减 ${a}`;
}

export function PairSelector({ columns, selection, onSelect }: {
  columns: string[]; selection: Selection; onSelect: (value: Selection) => void;
}) {
  const [left, setLeft] = useState(selection.left ?? '0');
  const [right, setRight] = useState(selection.right ?? '1');
  const [mode, setMode] = useState(selection.mode ?? 'text');
  if (columns.length < 2) return null;
  const options = columns.map((c, i) => <option key={c} value={String(i)}>{c}</option>);
  return <details>
    <summary>{selection.left ? `核对两栏 · ${pairLabel(columns, selection)}` : '挑两栏找差异'}</summary>
    <div className="visit-bar">
      <select aria-label="比较方式" value={mode} onChange={e => setMode(e.target.value)}>
        <option value="text">比原文（含编号）</option>
        <option value="identity">比原文，核对是否同一对象</option>
        <option value="quantity">算数量差</option>
      </select>
      <select aria-label="比较基准列" value={left} onChange={e => setLeft(e.target.value)}>{options}</select>
      <span>与</span>
      <select aria-label="对比列" value={right} onChange={e => setRight(e.target.value)}>{options}</select>
      <button type="button" className="dra-btn" disabled={left === right}
        onClick={() => onSelect({ left, right, mode })}>找出不同的一笔</button>
    </div>
    <p>{left === right ? '请选择两个不同的栏位。' : mode !== 'quantity'
      ? '同一行逐字比，忽略首尾空白，区分内部空格、大小写和前导零。空白不比，0 照比。'
      : `同一行用「${columns[+right]}」减「${columns[+left]}」，优先看少见的差值。空白和非数值不比，0 照比。请核对单位与时点。`}</p>
  </details>;
}

function rowNumbers(anchors: string[]) {
  return anchors.length ? '第 ' + anchors.map(a => a.slice(4)).join('、') + ' 行' : '无';
}

export function PairScope({ page }: { page: VisitPage }) {
  if (!page.pair) return null;
  const { comparable, different, excluded } = page.pair;
  const text = ['text', 'identity'].includes(page.selection.mode);
  const result = !comparable.length ? '没有可比行' : !different.length ? '各可比行的两栏都相同'
    : `${different.length} 行不同`;
  return <details className="visit-range">
    <summary>{result} · 查看可比行与排除项</summary>
    <p>可比较　{rowNumbers(comparable)}</p>
    <p>{text ? '写法不同' : '差值非零'}　{rowNumbers(different)}</p>
    <p>未比较（{text ? '有空白' : '空白或非数值'}）　{rowNumbers(excluded)}</p>
    <p>{page.selection.mode ? '操作人选择栏位和比法。' : '本机试算，未记录人工确认。'}
      {text && '逐字核对，保留内部空格、大小写和前导零。'}记录人、含义与原因仍需另核。</p>
  </details>;
}

export function ReviewWords({ value, pairReason, onApply, onCancel, supplement }: {
  value: VisitWords; pairReason?: string; supplement?: boolean;
  onApply: (patch: Partial<VisitWords>, reason?: string) => void; onCancel: () => void;
}) {
  const [fields, setFields] = useState({ role: true, opening: true, gap: true,
    stop_condition: false, alternative: false, keep: false });
  const [replaceReason, setReplaceReason] = useState(false);
  const names = { role: '找谁', opening: '第一句', gap: '还缺什么',
    stop_condition: '什么答案会改变方案', alternative: '另一种解释', keep: '仍然保留' };
  const keys = (Object.keys(fields) as (keyof VisitWords)[]).filter(k =>
    pairReason || k === 'role' || k === 'opening' || k === 'gap');
  return <div className="visit-prior">
    <strong>{pairReason ? '采用时切换到下方样本 · 请核对保留的文字' : '另拟一问'} · 只替换勾选的内容</strong>
    {keys.map(k => <label className="visit-patch" key={k}>
      <input type="checkbox" checked={fields[k]} onChange={e => setFields({ ...fields, [k]: e.target.checked })} />
      <span>替换{names[k]}</span> {value[k]}
    </label>)}
    {pairReason && <label className="visit-patch">
      <input type="checkbox" checked={replaceReason} onChange={e => setReplaceReason(e.target.checked)} />
      <span>替换为什么这样选</span> {pairReason}
    </label>}
    <button type="button" className="dra-btn dra-btn-indigo" disabled={!keys.some(k => fields[k]) && !replaceReason}
      onClick={() => onApply(Object.fromEntries(keys.filter(k => fields[k]).map(k => [k, value[k]])),
        replaceReason ? pairReason : undefined)}>采用到编辑框</button>
    {!supplement && <button type="button" className="dra-btn" onClick={onCancel}>保留原问</button>}
  </div>;
}
