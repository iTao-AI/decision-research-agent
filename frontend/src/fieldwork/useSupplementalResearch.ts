import { useCallback, useEffect, useRef, useState } from "react";
import { FieldworkRequestError, fieldworkApi, type SupplementalResearch } from "./fieldworkClient";

export function researchInProgress(record: SupplementalResearch) {
  const status = record.run?.execution_status;
  return record.status === "accepted" && record.connection === "ready" &&
    (status === "pending" || status === "running");
}

export function useSupplementalResearch(id: string) {
  const [record, setRecord] = useState<SupplementalResearch | null>(null);
  const [readError, setReadError] = useState(false);
  const [writeError, setWriteError] = useState("");
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  const writing = useRef(false);

  const read = useCallback(async (signal?: AbortSignal) => {
    const version = ++sequence.current;
    try {
      const next = await fieldworkApi.research(id, signal);
      if (!signal?.aborted && sequence.current === version) {
        setRecord(next);
        setReadError(false);
      }
    } catch {
      if (!signal?.aborted && sequence.current === version) setReadError(true);
    }
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal);
    return () => controller.abort();
  }, [read]);

  useEffect(() => {
    if (!record || busy || readError || !researchInProgress(record)) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => void read(controller.signal), 1800);
    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [busy, read, readError, record]);

  async function change(operation: () => Promise<SupplementalResearch>) {
    if (writing.current) return;
    writing.current = true;
    sequence.current += 1;
    setBusy(true);
    setWriteError("");
    try {
      setRecord(await operation());
      setReadError(false);
    } catch (error) {
      setWriteError(error instanceof FieldworkRequestError ? error.message :
        "暂未收到操作回执。请重新核对当前记录。");
      await read();
    } finally {
      writing.current = false;
      setBusy(false);
    }
  }
  return { record, busy, readError, writeError, read, change };
}

export function researchStatus(record: SupplementalResearch, readError = false) {
  if (readError || record.connection === "unavailable") return "研究服务暂不可用";
  if (record.connection === "changed") return "研究服务身份待核对";
  if (record.status === "draft") return "研究草稿";
  if (record.status === "uncertain") return "待核对受理回执";
  if (record.run?.execution_status === "failed") return "研究失败";
  if (record.findings && record.result) return "研究已交付";
  if (record.run?.delivery_status === "ready") return "成果暂不可读取";
  if (record.run?.delivery_status === "blocked") return "研究交付受阻";
  if (record.run?.delivery_status === "review_required") return "研究交付待评审";
  if (researchInProgress(record)) return "研究中";
  return "研究状态待核对";
}
