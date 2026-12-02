import { useEffect, useRef, useState } from "react";

import { FieldworkRequestError, fieldworkApi } from "./fieldworkClient";
import type { ProviderReceipt, Sample, WalkthroughView } from "./fieldworkClient";

const diagnostics: Readonly<Record<string, string>> = {
  authentication_failed: "检查测试应用的鉴权配置和安装状态。",
  permission_denied: "检查应用的接口权限，以及它在这张测试表里的表、行和字段权限。",
  target_invalid: "检查服务端配置的测试多维表格和数据表。",
  field_mismatch: "检查测试表的字段名称、类型和状态选项。",
  health_row_mismatch: "确认测试表里唯一的 FW-HEALTH-V1 校验行及其标题可被应用读到。",
  response_unconfirmed: "创建结果待核对，可以独立读回该动作。",
  timeout: "飞书响应超时，可以稍后独立读回该动作。",
  not_found: "暂未读到该动作。检查测试表的可见范围后，可再次独立读回。",
  multiple_records: "读到多条同动作记录。请先查清测试表里的重复行，再独立读回。",
  record_mismatch: "记录编号或任务字段与已授权内容不同。请核查原动作和测试表。",
  sample_mismatch: "两份样本或依据代号与预期不一致。请在测试表核查后再读回。",
};

const actionStates: Record<NonNullable<WalkthroughView["action"]>["state"], string> = {
  unknown: "外部结果待核对",
  acknowledged: "收到创建回执，待独立读回",
  matched: "独立读回已对齐任务记录",
  completed: "独立读回已匹配两份样本及依据",
};

interface Props {
  revision: number;
  onResearch: () => void;
}

function Receipt({ title, receipt }: { title: string; receipt: ProviderReceipt | null }) {
  if (!receipt || !(receipt.problem || receipt.request_id || receipt.provider_code != null)) return null;
  return <p className="fw-muted" style={{ overflowWrap: "anywhere" }}>
    {title}
    {receipt.problem && <> · <code>{receipt.problem}</code></>}
    {receipt.provider_code != null && <> · 服务代码 <code>{receipt.provider_code}</code></>}
    {receipt.request_id && <> · 回执指纹 <code>{receipt.request_id}</code></>}
    {receipt.problem && <><br />{diagnostics[receipt.problem] ?? "请核查测试表配置和该次回执。"}</>}
  </p>;
}

function Fields({ fields }: { fields: Record<string, string> }) {
  return <ul className="fw-materials" aria-label="外发字段">
    {Object.entries(fields).map(([name, value]) => <li key={name}>
      <strong>{name}</strong><span style={{ overflowWrap: "anywhere" }}>{value}</span>
    </li>)}
  </ul>;
}

function SampleList({ label, samples }: { label: string; samples: Sample[] }) {
  return <>
    <p className="fw-muted">{label}</p>
    <ul className="fw-materials" aria-label={label}>
      {samples.map(({ sample_id, evidence_code }) => <li key={sample_id}>
        <span>{sample_id} · 证据 {evidence_code}</span>
      </li>)}
    </ul>
  </>;
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof FieldworkRequestError ? error.message : fallback;
}

export function WalkthroughPanel({ revision, onResearch }: Props) {
  return <Walkthrough key={revision} onResearch={onResearch} />;
}

function Walkthrough({ onResearch }: Pick<Props, "onResearch">) {
  const [view, setView] = useState<WalkthroughView | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [authorizedPreview, setAuthorizedPreview] = useState("");
  const [verifiedDigest, setVerifiedDigest] = useState("");
  const inFlight = useRef(false);

  useEffect(() => {
    let active = true;
    fieldworkApi.walkthrough().then(
      (result) => { if (active) setView(result); },
      (reason) => { if (active) setError(errorMessage(reason, "无法读取走查任务。")); },
    );
    return () => { active = false; };
  }, []);

  async function perform(label: string, request: () => Promise<WalkthroughView>, recover = true) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(label);
    setError("");
    setAuthorizedPreview("");
    setVerifiedDigest("");
    try {
      setView(await request());
    } catch (reason) {
      setError(errorMessage(reason, "这次操作的结果待核对。"));
      if (recover) {
        // A response can be lost after the server records the intent. Read local state before offering any action.
        setView(await fieldworkApi.walkthrough().catch(() => null));
      }
    } finally {
      setBusy("");
      inFlight.current = false;
    }
  }

  const connectionEnabled = view?.connection === "enabled";
  const action = view?.action;
  const localPreview = view?.local_preview;
  const preview = view?.preview;
  const readyToAuthorize = connectionEnabled && view.preflight?.ok && preview?.target_key === view.target_key;
  const canQuery = connectionEnabled && action?.target_key === view.target_key;
  const readSamples = action?.readback?.samples;
  const expected = action?.expected_samples;
  const pairedReadback = action?.readback?.["任务状态"] === "已完成" &&
    readSamples?.length === 2 && expected?.length === 2 &&
    expected.every((sample, i) =>
      sample.sample_id === readSamples[i]?.sample_id && sample.evidence_code === readSamples[i]?.evidence_code);
  const digest = action?.state === "completed" && pairedReadback && action.applicable && !action.progress_confirmed
    ? action.readback_digest : null;

  return <section className="fw-card fw-padded fw-stage-action" aria-labelledby="fw-walkthrough-title">
    <h2 id="fw-walkthrough-title">售后样本走查任务</h2>
    {!view && !error && !busy && <p className="fw-muted" role="status">正在读取走查任务。</p>}
    {busy && <p className="fw-muted" role="status">{busy}</p>}
    {error && <p className="fw-muted" role="alert">{error}</p>}
    {!view && error && <button className="fw-secondary" type="button" disabled={Boolean(busy)}
      onClick={() => void perform("正在读取走查任务。", fieldworkApi.walkthrough, false)}>重新读取工作台</button>}

    {localPreview && <section className="fw-local-preview" aria-label="本地走查预览">
      <h3>本地走查预览 · V{localPreview.version}</h3>
      <p className="fw-muted">客户许可签发时间 <strong>{localPreview.approved_at}</strong></p>
      <p className="fw-muted">适用范围 <strong>{localPreview.scope}</strong></p>
      <SampleList label="适用样本及依据" samples={localPreview.samples} />
    </section>}
    {localPreview === null && <p className="fw-muted">当前无适用的本地预览，可在阶段评审核对已确认依据。</p>}

    {view && !connectionEnabled && <p className="fw-muted">
      外部连接未启用。已登记的任务可回查。
    </p>}
    {connectionEnabled && <p className="fw-muted">
      专用联调表 · <strong>{view.kind === "sandbox" ? "本地模拟" : "飞书测试表"}</strong>
      {view.target_key && <> · 目标指纹 <code>{view.target_key}</code></>}
    </p>}
    {connectionEnabled && <div className="fw-buttons">
      <button className="fw-secondary" type="button" disabled={Boolean(busy)}
        onClick={() => void perform("正在预检测试表。", fieldworkApi.preflight)}>只读预检</button>
    </div>}
    {view?.preflight?.ok && <p className="fw-muted" role="status">
      已核对字段与校验行。写权限待实测。
    </p>}
    {view?.preflight && <Receipt title="预检回执" receipt={view.preflight} />}

    {connectionEnabled && !preview && !action && <p className="fw-muted">
      当前没有可外发的走查任务。核实范围并采纳走查建议后，可在这里核对外发内容。
    </p>}
    {preview && <>
      <p className="fw-muted"><strong>待授权外发 · V{preview.version}</strong></p>
      <p className="fw-muted">客户许可签发时间 <strong>{preview.approved_at}</strong></p>
      <p className="fw-muted">适用范围 <strong>{preview.scope}</strong></p>
      <Fields fields={preview.fields} />
      <div className="fw-buttons">
        <label>
          <input type="checkbox" checked={authorizedPreview === preview.preview_id}
            disabled={!readyToAuthorize || Boolean(busy)}
            onChange={(event) => setAuthorizedPreview(event.target.checked ? preview.preview_id : "")} />
          我已核对用途、目标和字段，授权仅向这张测试表创建此任务
        </label>
        <button className="fw-primary" type="button"
          disabled={!readyToAuthorize || authorizedPreview !== preview.preview_id || Boolean(busy)}
          onClick={() => void perform("正在登记已授权的测试任务。", () => fieldworkApi.authorize(preview.preview_id))}>
          授权创建测试任务
        </button>
      </div>
    </>}

    {action && <>
      <p className="fw-muted"><strong>任务依据 V{action.version} · {
        action.state === "completed" && !pairedReadback ? "读回的样本待复核" : actionStates[action.state]
      }</strong></p>
      <p className="fw-muted" style={{ overflowWrap: "anywhere" }}>
        动作 ID <code>{action.action_id}</code>
        {action.record_id && <> · 记录 ID <code>{action.record_id}</code></>}
        {" · "}原目标指纹 <code>{action.target_key}</code>
      </p>
      {!action.applicable && <p className="fw-muted">当前适用资料或确认安排已变化，旧任务仅供回查。</p>}
      {connectionEnabled && !canQuery && <p className="fw-muted">恢复原测试表配置后，可独立读回这条任务。</p>}
      <Receipt title="创建回执" receipt={action.create_receipt} />
      <details>
        <summary>查看已授权字段</summary>
        <Fields fields={action.fields} />
      </details>
      <SampleList label="预期样本及依据" samples={action.expected_samples} />
      <div className="fw-buttons">
        <button className="fw-secondary" type="button" disabled={!canQuery || Boolean(busy)}
          onClick={() => void perform("正在独立读回动作。", () => fieldworkApi.reconcile(action.action_id))}>
          独立读回任务
        </button>
      </div>
      <Receipt title="读回回执" receipt={action.search_receipt} />
      {action.readback && <p className="fw-muted">
        外部任务状态 <strong>{action.readback["任务状态"]}</strong> · 这里核对的是样本准备进度。
      </p>}
      {readSamples && <SampleList label="独立读回的样本及依据" samples={readSamples} />}
      {digest && <>
        <div className="fw-buttons">
          <label>
            <input type="checkbox" checked={verifiedDigest === digest} disabled={!canQuery || Boolean(busy)}
              onChange={(event) => setVerifiedDigest(event.target.checked ? digest : "")} />
            我已核对当前版本的两份样本和各自依据
          </label>
          <button className="fw-primary" type="button" disabled={!canQuery || verifiedDigest !== digest || Boolean(busy)}
            onClick={() => void perform("正在确认样本准备。", () => fieldworkApi.confirmSamples(action.action_id, digest))}>
            确认样本准备
          </button>
        </div>
      </>}
      {action.applicable && action.progress_confirmed && <>
        <p className="fw-muted">两份样本已核对并记录到当前项目，可以进入下一次分析。</p>
        <div className="fw-buttons">
          <button className="fw-primary" type="button" disabled={Boolean(busy)} onClick={onResearch}>
            复研回函与工单
          </button>
        </div>
      </>}
    </>}
  </section>;
}
