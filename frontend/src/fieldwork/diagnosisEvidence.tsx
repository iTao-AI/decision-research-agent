import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";

import { WorkspaceDialog } from "../presentation/workspaceDialog";
import { diagnosisApi, diagnosisError, type Citation, type Material, type Project, type Source } from "./diagnosisClient";

export type Mutate = (task: () => Promise<unknown>, success: string) => Promise<boolean>;
const kindLabels = { text: "短文本", csv: "CSV 表格", pdf: "PDF" };
const operationLabels: Record<string, string> = { count: "计数", sum: "合计", mean: "平均值", avg: "平均值", min: "最小值", max: "最大值" };

export function DiagnosisMaterials({ project, busy, mutate, onRead }: {
  project: Project; busy: boolean; mutate: Mutate; onRead: (citation: Citation) => void;
}) {
  const [kind, setKind] = useState<Material["kind"]>("text");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [replaces, setReplaces] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [epoch, setEpoch] = useState(0);
  const [pdfAuthorized, setPdfAuthorized] = useState(false);
  const [readingFile, setReadingFile] = useState(false);
  const [fileError, setFileError] = useState("");
  const active = project.materials.filter((material) => material.active);
  const blocked = busy || readingFile;
  const destination = project.destination;

  async function readFile(event: ChangeEvent<HTMLInputElement>) {
    const picked = event.target.files?.item(0);
    setFileError("");
    if (kind === "pdf") {
      setFile(picked ?? null);
      setPdfAuthorized(false);
      if (picked && !title.trim()) setTitle(picked.name.replace(/\.pdf$/i, ""));
      return;
    }
    if (!picked) return;
    if (picked.size > 96 * 1024) {
      setFileError("文件超过 96 KiB。请将相关段落或记录拆成小份后导入。");
      return;
    }
    setReadingFile(true);
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await picked.arrayBuffer());
      setContent(text);
      if (!title.trim()) setTitle(picked.name.replace(/\.[^.]+$/, ""));
      setKind(/\.csv$/i.test(picked.name) ? "csv" : "text");
    } catch {
      setFileError("无法读取文件。请使用有效的 UTF-8 文件，或将内容粘贴到下方。");
    } finally {
      setReadingFile(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked || !title.trim()) return;
    const action = kind === "pdf"
      ? file && project.pdf_available && pdfAuthorized && (() => diagnosisApi.pdf(project.id, file, title.trim(), replaces))
      : content.trim() && (() => diagnosisApi.material(project.id, {
        kind, title: title.trim(), content, ...(replaces ? { replaces } : {}),
      }));
    if (!action) return;
    if (await mutate(action, replaces ? "已保存新版本。旧版仍保留历史定位。" : "材料已保存。")) {
      setTitle("");
      setContent("");
      setReplaces("");
      setFile(null);
      setPdfAuthorized(false);
      setEpoch((value) => value + 1);
    }
  }

  return <section className="fd-card" id="fd-materials" aria-labelledby="fd-materials-title">
    <div className="fd-section-head"><h2 id="fd-materials-title">项目材料</h2><span>{active.length} 份当前材料</span></div>
    {project.materials.length ? <ul className="fd-material-list">
      {project.materials.map((material) => {
        const hasGrant = !!(material.grant_destination || material.granted);
        const otherDestination = hasGrant && !material.granted;
        const label = `${material.title} 第 ${material.version} 版`;
        const grantStatus = material.granted ? "已授权给当前诊断目的地"
          : otherDestination ? `仍授权给此前目的地 ${material.grant_destination}`
            : destination ? "未授权给当前诊断目的地" : "未授权模型处理";
        return <li key={material.id}>
          <div className="fd-row">
            <div>
              <strong>{material.title}</strong>
              <p className="fd-muted">{kindLabels[material.kind]} · 第 {material.version} 版 · {material.active ? "当前版" : "历史版（已替换）"}</p>
              <p className="fd-muted">{grantStatus}</p>
            </div>
            <div className="fd-actions">
              {hasGrant && <button type="button" className="fd-secondary" disabled={busy} aria-label={`撤回授权 ${label}`}
                onClick={() => void mutate(() => diagnosisApi.materialGrant(project.id, material.id, material.grant_destination ?? destination, false),
                  "材料的诊断授权已撤回。")}>撤回授权</button>}
              {destination && !material.granted && <button type="button" className="fd-secondary" disabled={busy}
                aria-label={`授权诊断 ${label}`}
                onClick={() => void mutate(() => diagnosisApi.materialGrant(project.id, material.id, destination, true),
                  "这个版本已授权给当前诊断目的地。")}>{otherDestination ? "改为授权当前模型" : "授权诊断"}</button>}
            </div>
          </div>
          {material.anchors.length > 0 && <MaterialRead material={material} onRead={onRead} />}
        </li>;
      })}
    </ul> : <p className="fd-muted">可以直接导入访谈段落、观察笔记和用于核算的样本表。</p>}
    <details className="fd-disclosure fd-intake">
      <summary>添加材料</summary>
      <form onSubmit={(event) => void submit(event)} className="fd-form">
        <div className="fd-form-pair">
          <label>材料标题<input value={title} maxLength={120} disabled={blocked} onChange={(event) => setTitle(event.target.value)} required /></label>
          <label>材料格式<select value={kind} disabled={blocked} onChange={(event) => {
            setKind(event.target.value as Material["kind"]);
            setFile(null);
            setPdfAuthorized(false);
            setFileError("");
            setEpoch((value) => value + 1);
          }}><option value="text">短文本 / Markdown</option><option value="csv">CSV 表格</option><option value="pdf">PDF</option></select></label>
        </div>
        <label>版本关系<select value={replaces} disabled={blocked} onChange={(event) => setReplaces(event.target.value)}>
          <option value="">新增独立材料</option>
          {active.map((material) => <option key={material.id} value={material.id}>替换 {material.title}（第 {material.version} 版）</option>)}
        </select></label>
        {replaces && <p className="fd-muted">旧版保留引用。新旧版均可单独授权或撤回。</p>}
        {kind === "pdf" ? <>
          <label>PDF 文件<input key={epoch} type="file" accept=".pdf,application/pdf" disabled={blocked || !project.pdf_available}
            onChange={(event) => void readFile(event)} /></label>
          {project.pdf_available ? <label className="fd-check"><input type="checkbox" checked={pdfAuthorized} disabled={blocked}
            onChange={(event) => setPdfAuthorized(event.target.checked)} />允许在本地使用 MKE 处理此 PDF 的文本层</label>
            : <p className="fd-muted">本地 PDF 处理未配置。可在材料格式中切换到短文本或 CSV。</p>}
        </> : <>
          <label>从文件填入（CSV、TXT、Markdown）<input key={epoch} type="file" disabled={blocked}
            accept=".csv,.txt,.md,.markdown,text/csv,text/plain,text/markdown" onChange={(event) => void readFile(event)} /></label>
          <label>材料内容<textarea value={content} disabled={blocked} rows={5} onChange={(event) => setContent(event.target.value)}
            required placeholder={kind === "csv" ? "首行填写列名，其后每行一条样本。" : "粘贴现场原始段落或观察笔记。"} /></label>
        </>}
        {fileError && <p role="alert" className="fd-error">{fileError}</p>}
        <div className="fd-actions"><button type="submit" disabled={blocked || !title.trim() ||
          (kind === "pdf" ? !file || !project.pdf_available || !pdfAuthorized : !content.trim())}>保存材料</button></div>
      </form>
    </details>
  </section>;
}

function MaterialRead({ material, onRead }: { material: Material; onRead: (citation: Citation) => void }) {
  const [anchor, setAnchor] = useState(material.anchors[0]);
  return <div className="fd-read-control">
    <select aria-label={`定位 ${material.title} 第 ${material.version} 版`} value={anchor} onChange={(event) => setAnchor(event.target.value)}>
      {material.anchors.map((item) => <option key={item} value={item}>{item}</option>)}
    </select>
    <button type="button" className="fd-plain" aria-label={`回读 ${material.title} ${anchor} 第 ${material.version} 版`}
      onClick={() => onRead({ material_id: material.id, anchor })}>回读来源</button>
  </div>;
}

type SourceResult = { source: Source } | { error: string };

export function DiagnosisSourceReader({ project, citation, onRead, onClose }: {
  project: Project; citation: Citation; onRead: (citation: Citation) => void; onClose: () => void;
}) {
  const [result, setResult] = useState<SourceResult | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { material_id, anchor } = citation;
  const material = project.materials.find((item) => item.id === material_id);
  const active = material?.active;
  const granted = material?.granted;
  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.source(project.id, { material_id, anchor }, controller.signal).then(
      (source) => { if (!controller.signal.aborted) setResult({ source }); },
      (error: unknown) => { if (!controller.signal.aborted) setResult({ error: diagnosisError(error) }); },
    );
    return () => controller.abort();
  }, [active, granted, anchor, attempt, material_id, project.id]);

  return <WorkspaceDialog title="来源回读" onClose={onClose}>
    <section className="fd-source" aria-label="来源回读">
      <p className="fd-muted">{material?.title ?? material_id} · {anchor}{material && ` · 第 ${material.version} 版`}
        {material && !material.active && " · 已替换"}{material && !material.granted && " · 未授权给当前诊断目的地"}</p>
      {!result && <p role="status">正在回读原始记录…</p>}
      {result && "error" in result && <div className="fd-error" role="alert"><p>{result.error}</p>
        <button type="button" className="fd-secondary" onClick={() => { setResult(null); setAttempt(attempt + 1); }}>重新回读</button></div>}
      {result && "source" in result && <SourceContent source={result.source} onRead={(target) => { setResult(null); onRead(target); }} />}
    </section>
    <div className="fd-actions"><button className="fd-secondary" type="button" onClick={onClose}>关闭来源</button></div>
  </WorkspaceDialog>;
}

export function SourceContent({ source, onRead }: { source: Source; onRead: (target: Citation) => void }) {
  if (source.kind === "text" || source.kind === "pdf") {
    const start = source.kind === "pdf" ? source.page_start : source.line_start;
    const end = source.kind === "pdf" ? source.page_end : source.line_end;
    return <><p className="fd-muted">{source.kind === "pdf" ? "页码" : "原文行"} {start}{start !== end && `–${end}`}</p>
      <blockquote className="fd-quote">{source.text}</blockquote></>;
  }
  if ("cells" in source) {
    return <table><caption>原表第 {source.row} 行</caption><thead><tr><th scope="col">列</th><th scope="col">原值</th></tr></thead>
      <tbody>{source.cells.map((cell, index) => <tr key={index}><th scope="row">{cell.column}</th><td>{cell.value || "（空）"}</td></tr>)}</tbody>
    </table>;
  }
  const empty = Array.isArray(source.empty_rows) ? source.empty_rows.length : source.empty_rows;
  return <>
    <p><strong>{source.column} · {operationLabels[source.operation] ?? source.operation} {source.rounded ? "≈" : "="} {source.value}</strong></p>
    <p className="fd-muted">参与计算 {source.sample_size} 行 · 全表 {source.total_rows} 行 · 所选列空值 {empty} 行</p>
    <table><caption>参与计算的原始值</caption><thead><tr><th scope="col">原表行</th><th scope="col">{source.column}</th></tr></thead>
      <tbody>{source.rows.map((row) => <tr key={row.anchor}><th scope="row"><button type="button" className="fd-plain"
        onClick={() => onRead({ material_id: source.material_id, anchor: row.anchor })}>{row.row}</button></th><td>{row.value}</td></tr>)}</tbody>
    </table>
    {Array.isArray(source.empty_rows) && source.empty_rows.length > 0 && <p className="fd-muted">跳过的空值行 {source.empty_rows.join("、")}</p>}
  </>;
}
