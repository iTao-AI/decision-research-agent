import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { WalkthroughPanel } from "./WalkthroughPanel";
import type { WalkthroughView } from "./fieldworkClient";

const endpoint = "/api/fieldwork/projects/northstar/walkthrough";
const samples = [
  { sample_id: "SAMPLE-A", evidence_code: "EV-A" },
  { sample_id: "SAMPLE-B", evidence_code: "EV-B" },
];
const preview = {
  preview_id: "preview-2",
  target_key: "test-1",
  version: 2,
  scope: "仅用于本次对客脱敏走查",
  approved_at: "2026-11-26 15:00",
  fields: { 动作ID: "FW-2", 任务标题: "准备走查样本", 负责人角色: "现场演示负责人", 任务状态: "待准备" },
};
const initial: WalkthroughView = {
  connection: "enabled", kind: "sandbox", target_key: "test-1", preflight: null, preview, action: null,
};
const action: NonNullable<WalkthroughView["action"]> = {
  action_id: "FW-2",
  target_key: "test-1",
  version: 2,
  state: "acknowledged",
  record_id: "recMock",
  fields: preview.fields,
  expected_samples: samples,
  create_receipt: { request_id: "write-receipt" },
  search_receipt: null,
  readback: null,
  readback_digest: null,
  applicable: true,
  progress_confirmed: false,
};
const verifiedReadback: NonNullable<WalkthroughView["action"]> = {
  ...action,
  state: "completed",
  search_receipt: { request_id: "read-receipt" },
  readback: { 任务状态: "已完成", record_id: "recMock", samples },
  readback_digest: "readback-1",
};

afterEach(() => vi.unstubAllGlobals());

test("previews an adopted sample pair without a connector and removes the current preview after a revision change", async () => {
  const disconnected = { connection: "disabled", kind: null, target_key: null, preflight: null, preview: null, action: null };
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json({
      ...disconnected, local_preview: { version: 2, scope: preview.scope, approved_at: preview.approved_at, samples },
    }))
    .mockResolvedValueOnce(Response.json({ ...disconnected, local_preview: null }));
  vi.stubGlobal("fetch", fetcher);
  const onResearch = vi.fn();
  const { rerender } = render(<WalkthroughPanel revision={4} onResearch={onResearch} />);
  const localPreview = within(await screen.findByRole("region", { name: "本地走查预览" }));
  expect(localPreview.getByRole("heading", { name: "本地走查预览 · V2" })).toBeVisible();
  expect(localPreview.getByText("仅用于本次对客脱敏走查")).toBeVisible();
  expect(localPreview.getByText("2026-11-26 15:00")).toBeVisible();
  const list = within(localPreview.getByRole("list", { name: "适用样本及依据" }));
  expect(list.getAllByRole("listitem")).toHaveLength(2);
  expect(list.getByText("SAMPLE-A · 证据 EV-A")).toBeVisible();
  expect(list.getByText("SAMPLE-B · 证据 EV-B")).toBeVisible();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "授权创建测试任务" })).not.toBeInTheDocument();

  rerender(<WalkthroughPanel revision={5} onResearch={onResearch} />);
  expect(await screen.findByText("当前无适用的本地预览，可在阶段评审核对已确认依据。")).toBeVisible();
  expect(screen.queryByRole("region", { name: "本地走查预览" })).not.toBeInTheDocument();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([endpoint, endpoint]);
});

test("preflight and explicit authorization gate the one create request, followed by separate readback and confirmation", async () => {
  const calls: string[] = [];
  let view: WalkthroughView = initial;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const step = url.slice(endpoint.length);
    calls.push(step || "state");
    if (step === "/preflight") {
      view = { ...view, preflight: { ok: true, request_id: "preflight-receipt" } };
    } else if (step === "/authorize") {
      expect(JSON.parse(String(init?.body))).toEqual({ preview_id: "preview-2", authorized: true });
      view = { ...view, preview: null, action };
    } else if (step === "/reconcile") {
      expect(JSON.parse(String(init?.body))).toEqual({ action_id: "FW-2" });
      view = { ...view, action: verifiedReadback };
    } else if (step === "/confirm") {
      expect(JSON.parse(String(init?.body))).toEqual({
        action_id: "FW-2", readback_digest: "readback-1", verified: true,
      });
      view = { ...view, action: { ...verifiedReadback, progress_confirmed: true } };
    } else {
      expect(url).toBe(endpoint);
      expect(init?.method).toBeUndefined();
    }
    return Response.json(view);
  });
  const user = userEvent.setup();
  const onResearch = vi.fn();
  render(<WalkthroughPanel revision={4} onResearch={onResearch} />);

  const authorize = await screen.findByRole("button", { name: "授权创建测试任务" });
  expect(screen.getByText("本地模拟")).toBeVisible();
  expect(screen.getByText("仅用于本次对客脱敏走查")).toBeVisible();
  expect(screen.getByText("2026-11-26 15:00")).toBeVisible();
  expect(screen.getByText("现场演示负责人")).toBeVisible();
  expect(authorize).toBeDisabled();
  expect(calls).toEqual(["state"]);

  await user.click(screen.getByRole("button", { name: "只读预检" }));
  expect(await screen.findByText(/写权限待实测/)).toBeVisible();
  expect(authorize).toBeDisabled();
  await user.click(screen.getByRole("checkbox", { name: /授权仅向这张测试表/ }));
  expect(authorize).toBeEnabled();
  await user.click(authorize);
  expect(await screen.findByText("recMock")).toBeVisible();
  expect(screen.queryByRole("button", { name: "确认样本准备" })).toBeNull();
  expect(calls).toEqual(["state", "/preflight", "/authorize"]);

  await user.click(screen.getByRole("button", { name: "独立读回任务" }));
  const confirm = await screen.findByRole("button", { name: "确认样本准备" });
  const result = screen.getByRole("list", { name: "独立读回的样本及依据" });
  expect(within(result).getByText(/SAMPLE-A.*EV-A/)).toBeVisible();
  expect(within(result).getByText(/SAMPLE-B.*EV-B/)).toBeVisible();
  expect(confirm).toBeDisabled();
  expect(screen.queryByRole("button", { name: "复研回函与工单" })).toBeNull();
  await user.click(screen.getByRole("checkbox", { name: /核对.*两份样本/ }));
  await user.click(confirm);
  await user.click(await screen.findByRole("button", { name: "复研回函与工单" }));
  expect(onResearch).toHaveBeenCalledOnce();
  expect(calls).toEqual(["state", "/preflight", "/authorize", "/reconcile", "/confirm"]);
});

test("failed read-only preflight displays diagnostics and keeps write authorization unavailable", async () => {
  vi.stubGlobal("fetch", async (url: string) => {
    if (url === endpoint) return Response.json({ ...initial, kind: "feishu" });
    expect(url).toBe(endpoint + "/preflight");
    return Response.json({
      ...initial, kind: "feishu",
      preflight: { ok: false, problem: "permission_denied", provider_code: 99991672, request_id: "safe-1" },
    });
  });
  render(<WalkthroughPanel revision={4} onResearch={vi.fn()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "只读预检" }));
  expect(await screen.findByText("permission_denied")).toBeVisible();
  expect(screen.getByText("99991672")).toBeVisible();
  expect(screen.getByText("safe-1")).toBeVisible();
  expect(screen.getByRole("button", { name: "授权创建测试任务" })).toBeDisabled();
});

test("a completed historical task remains readable after a revision change and cannot advance research", async () => {
  const view = { ...initial, preview: null, action: { ...verifiedReadback, progress_confirmed: true } };
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(view))
    .mockResolvedValueOnce(Response.json({ ...view, action: { ...view.action, applicable: false } }));
  vi.stubGlobal("fetch", fetcher);
  const onResearch = vi.fn();
  const { rerender } = render(<WalkthroughPanel revision={4} onResearch={onResearch} />);
  expect(await screen.findByRole("button", { name: "复研回函与工单" })).toBeVisible();

  rerender(<WalkthroughPanel revision={5} onResearch={onResearch} />);
  expect(await screen.findByText(/旧任务仅供回查/)).toBeVisible();
  expect(screen.getByRole("list", { name: "独立读回的样本及依据" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "确认样本准备" })).toBeNull();
  expect(screen.queryByRole("button", { name: "复研回函与工单" })).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(2);
});

test("an unknown result explains how to reconcile the registered action without offering another create", async () => {
  const view: WalkthroughView = {
    ...initial, preview: null, action: {
      ...action, state: "unknown", record_id: null, create_receipt: { problem: "timeout" },
      search_receipt: { problem: "not_found" },
    },
  };
  vi.stubGlobal("fetch", async (url: string) => {
    expect(url).toBe(endpoint);
    return Response.json(view);
  });
  render(<WalkthroughPanel revision={4} onResearch={vi.fn()} />);
  expect(await screen.findByRole("button", { name: "独立读回任务" })).toBeEnabled();
  expect(screen.getByText("not_found")).toBeVisible();
  expect(screen.queryByRole("button", { name: "授权创建测试任务" })).toBeNull();
});

test("a dropped create response reloads the recorded intent and offers only independent readback", async () => {
  const checked = { ...initial, preflight: { ok: true } };
  const unknown = {
    ...checked, preview: null, action: {
      ...action, state: "unknown", record_id: null, create_receipt: { problem: "response_unconfirmed" },
    },
  };
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(checked))
    .mockRejectedValueOnce(new TypeError("connection dropped"))
    .mockResolvedValueOnce(Response.json(unknown));
  vi.stubGlobal("fetch", fetcher);
  render(<WalkthroughPanel revision={4} onResearch={vi.fn()} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("checkbox", { name: /授权仅向这张测试表/ }));
  await user.click(screen.getByRole("button", { name: "授权创建测试任务" }));

  expect(await screen.findByRole("button", { name: "独立读回任务" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "授权创建测试任务" })).toBeNull();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([endpoint, endpoint + "/authorize", endpoint]);
});

test("requires the independently read sample and evidence codes to match the approved pair", async () => {
  const view: WalkthroughView = {
    ...initial, preview: null, action: {
      ...verifiedReadback,
      readback: { 任务状态: "已完成", record_id: "recMock", samples: [
        { sample_id: "SAMPLE-A", evidence_code: "EV-X" }, samples[1],
      ] },
    },
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(view)));
  render(<WalkthroughPanel revision={4} onResearch={vi.fn()} />);
  expect(await screen.findByText("已完成")).toBeVisible();
  expect(screen.queryByRole("button", { name: "确认样本准备" })).toBeNull();
});
