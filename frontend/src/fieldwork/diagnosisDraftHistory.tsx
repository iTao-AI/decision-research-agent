import { useEffect, useState } from "react";
import { diagnosisApi, diagnosisError, type Draft, type DraftSummary } from "./diagnosisClient";

export function DiagnosisDraftHistory({ projectId, currentRevision }: { projectId: string; currentRevision: string }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<DraftSummary[] | null>(null);
  const [selected, setSelected] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [historyError, setHistoryError] = useState("");
  const [versionError, setVersionError] = useState("");
  const error = historyError || versionError;
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!open) return;
    const request = new AbortController();
    void diagnosisApi.drafts(projectId, request.signal).then(
      (result) => { if (!request.signal.aborted) { setRows(result); setHistoryError(""); } },
      (failure: unknown) => { if (!request.signal.aborted) setHistoryError(diagnosisError(failure)); },
    );
    return () => request.abort();
  }, [attempt, currentRevision, open, projectId]);

  useEffect(() => {
    if (!open || !selected) return;
    const request = new AbortController();
    void diagnosisApi.draftVersion(projectId, selected, request.signal).then(
      (result) => { if (!request.signal.aborted) { setDraft(result); setVersionError(""); } },
      (failure: unknown) => { if (!request.signal.aborted) setVersionError(diagnosisError(failure)); },
    );
    return () => request.abort();
  }, [attempt, open, projectId, selected]);

  return <details className="fd-disclosure fd-history" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>历史工作稿</summary>
    {open && <>
      {error && <div className="fd-error" role="alert"><p>{error}</p>
        <button type="button" className="fd-secondary" onClick={() => { setHistoryError(""); setVersionError(""); setAttempt((index) => index + 1); }}>重新读取历史稿</button>
      </div>}
      {!rows && !error && <p role="status">正在读取历史版本…</p>}
      {rows?.length === 0 && <p className="fd-muted">暂时没有历史版本。</p>}
      {rows && rows.length > 0 && <ul className="fd-history-list" aria-label="工作稿历史版本">
        {rows.map((row) => <li key={row.revision}>
          <button type="button" className="fd-plain" aria-pressed={selected === row.revision}
            onClick={() => { if (selected !== row.revision) { setVersionError(""); setSelected(row.revision); } }}>
            <span>{row.preview || "（空白工作稿）"}</span><small>修订 {row.revision.slice(0, 12)}</small>
          </button>
        </li>)}
      </ul>}
      {selected && draft?.revision === selected && <label>历史工作稿正文<textarea readOnly value={draft.text} rows={5} /></label>}
      {selected && draft?.revision !== selected && !error && <p role="status">正在回读该版本的全文…</p>}
    </>}
  </details>;
}
