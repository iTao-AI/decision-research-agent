import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import App from "../App";
import { findingsResponse, markdownResult, structuredRun } from "../test/researchFindingsFixture";
import Fieldwork from "./Fieldwork";
import type { ResearchAssessment, SupplementalResearch } from "./fieldworkClient";
import { researchInProgress, researchStatus } from "./useSupplementalResearch";

const api = "/api/fieldwork/projects/northstar";
const id = "research-demo-3";
const runId = "run_supplemental";
const action = {
  area: "demo", state: "proceed", priority: "high",
  action: "与售后主管走查两份脱敏样本", owner: "售后主管",
  reason: "两份样本已经备齐", question: "由谁确认验收目标？", evidence_ids: ["ev-letter"],
};
const interview = { ...action, area: "interview", action: "继续现场访谈" };
const evidence = [{
  id: "ev-letter", material_id: "letter-2", title: "客户当前回函", source_id: "source", publication_id: "publication",
  revision: 2, producer_run_id: "mke-ingest", consumer_run_id: "local-analysis",
  page_start: 2, page_end: 2, text: "只许可走查两份脱敏样本。本地材料标记 LOCAL-ONLY-711。",
  sha256: "a".repeat(64), byte_start: 0, byte_end: 24,
}];
const project = {
  id: "northstar", title: "测试 · 售后工作台", stage: "现场调查", revision: 7,
  sample_prepared: true, mode: "mke-replay", materials: [], deliverables: [],
  confirmed: { version: 3, proposal_id: "proposal-3", headline: "走查与访谈", summary: "", items: [action, interview], evidence },
  proposal: null,
};
const findings = findingsResponse(runId);
const postedRequest = {
  query: findings.report.questions[0].text,
  profile_id: "generic-evidence-report",
  scope: { questions: findings.report.questions, report_language: "zh-CN" },
};
const draft = {
  id, version: 3, revision: 7, applicable: true, action, proposal_id: "proposal-3", evidence,
  status: "draft", connection: "ready", request: null, run_id: null, run: null, findings: null, result: null, assessment: null as ResearchAssessment | null,
};
const delivered = {
  ...draft, status: "accepted", request: postedRequest, run_id: runId, run: structuredRun(runId),
  findings, result: markdownResult(runId),
};
const assessment: ResearchAssessment = {
  finding_ids: ["f1"], artifact_id: "research-findings.json", content_hash: "b".repeat(64),
  decision: "keep", note: "走查交接流程按原安排，验收目标请主管再核。", owner: "售后主管",
};

afterEach(() => vi.unstubAllGlobals());

test("a tagged research page shows local material separately and posts exactly the edited public scope only on Submit", async () => {
  window.history.replaceState(null, "", `/?fieldworkResearch=${id}`);
  const posts: Array<{ path: string; body: string }> = [];
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      posts.push({ path: url, body: String(init.body) });
      return Response.json({ ...draft, status: "uncertain", request: postedRequest });
    }
    if (url === api) return Response.json(project);
    if (url === `${api}/research/${id}`) return Response.json(draft);
    throw new Error(`Unexpected request ${url}`);
  });
  vi.stubGlobal("fetch", fetch);
  const user = userEvent.setup();

  render(<App />);
  expect(await screen.findByRole("link", { name: "返回原事项" })).toHaveAttribute("href", `/fieldwork?research=${id}`);
  const local = screen.getByRole("region", { name: "项目里供我参考的材料" });
  expect(within(local).getByText(action.action)).toBeInTheDocument();
  await user.click(within(local).getByText("客户当前回函"));
  expect(within(local).getByText(evidence[0].text)).toBeVisible();
  expect(posts).toHaveLength(0);

  fireEvent.change(screen.getByRole("textbox", { name: "研究问题" }), { target: { value: "  保留  用户的研究措辞  " } });
  const preview = screen.getByRole("region", { name: "即将发给研究服务的内容" });
  expect(within(preview).getAllByText("保留 用户的研究措辞")).toHaveLength(2);
  expect(within(preview).getByText("generic-evidence-report")).toBeVisible();
  expect(within(preview).getByText("zh-CN")).toBeVisible();
  expect(preview).not.toHaveTextContent("LOCAL-ONLY-711");

  await user.click(screen.getByRole("button", { name: "发送这份研究请求" }));
  expect(await screen.findByRole("button", { name: "核对原研究请求" })).toBeVisible();
  expect(posts).toHaveLength(1);
  expect(posts[0].path).toBe(`${api}/research/${id}/submit`);
  const request = JSON.parse(posts[0].body);
  expect(request.report_language).toBe("zh-CN");
  expect(request.questions).toHaveLength(3);
  expect(request.questions[0]).toEqual({ question_id: "q1", text: "保留  用户的研究措辞" });
  expect(posts[0].body).not.toContain("LOCAL-ONLY-711");
  expect(fetch.mock.calls.every(([url]) => url.startsWith(api))).toBe(true);
});

test("return focuses the confirmed action, renders all three evidence layers, and preserves an old decision without saving it again", async () => {
  window.history.replaceState(null, "", `/fieldwork?research=${id}`);
  let current = delivered;
  const recorded: Array<{ path: string; body: unknown }> = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === api) return Response.json(project);
    if (url === `${api}/research`) return Response.json({
      active_id: id, records: [{ id, version: 3, revision: 7, status: current.status, applicable: current.applicable }],
    });
    if (url === `${api}/research/${id}`) return Response.json(current);
    if (url === `${api}/research/${id}/assessment`) {
      recorded.push({ path: url, body: JSON.parse(String(init?.body)) });
      current = { ...delivered, assessment };
      return Response.json(current);
    }
    throw new Error(`Unexpected request ${url}`);
  });
  const user = userEvent.setup();
  const { unmount } = render(<Fieldwork />);
  const anchor = await screen.findByRole("heading", { name: "走查方法研究" });
  await waitFor(() => expect(anchor).toHaveFocus());
  expect(screen.getByRole("region", { name: "通用研究发现" })).toHaveTextContent("来源绑定的候选结论");
  expect(screen.getByRole("region", { name: "通用研究发现" })).toHaveTextContent("证据不足");
  expect(screen.getByRole("region", { name: "项目事实与原句" })).toHaveTextContent("售后主管");
  const projectCitation = within(screen.getByRole("region", { name: "项目事实与原句" })).getByRole("button", { name: "查看依据：客户当前回函" });
  await user.click(projectCitation);
  expect(screen.getByRole("region", { name: "冻结原句" })).toHaveTextContent("LOCAL-ONLY-711");
  await user.keyboard("{Escape}");
  expect(projectCitation).toHaveFocus();
  expect(recorded).toEqual([]);

  const judgment = screen.getByRole("region", { name: "本项目适用判断" });
  await user.click(screen.getByRole("checkbox", { name: "来源绑定的候选结论" }));
  fireEvent.change(within(judgment).getByRole("textbox", { name: "判断理由与下一步" }), { target: { value: assessment.note } });
  fireEvent.change(within(judgment).getByRole("textbox", { name: "负责角色" }), { target: { value: assessment.owner } });
  await user.click(within(judgment).getByRole("button", { name: "保存适用判断" }));
  expect(await within(judgment).findByText(assessment.note)).toBeVisible();
  expect(recorded).toEqual([{ path: `${api}/research/${id}/assessment`, body: { revision: 7, ...assessment } }]);

  unmount();
  current = { ...current, applicable: false };
  const reopened = render(<Fieldwork />);
  expect(await screen.findByText("依据已经变化，当前适用性需重核。")).toBeVisible();
  expect(screen.getByText(assessment.note)).toBeVisible();
  expect(screen.queryByRole("button", { name: "保存适用判断" })).not.toBeInTheDocument();
  expect(recorded).toHaveLength(1);
  reopened.unmount();
});

test("a failed linked run stays read-only, retains its origin and says which business activity may continue", async () => {
  window.history.replaceState(null, "", `/?fieldworkResearch=${id}`);
  const requests: (string | undefined)[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    requests.push(init?.method);
    if (url === api) return Response.json(project);
    return Response.json({ ...delivered, result: null, findings: null,
      run: { ...structuredRun(runId, "blocked"), execution_status: "failed",
        failure_cause: { schema_version: "dra.run-failure-cause.v1", observation_status: "observed", phase: "execution", code: "run_timeout", recorded_at: "2026-11-20T12:00:00Z" } },
    });
  });

  render(<App />);
  expect(await screen.findByText("停止原因")).toBeVisible();
  expect(screen.getByText("项目可按当前安排继续访谈。")).toBeVisible();
  expect(screen.getByRole("link", { name: "返回原事项" })).toHaveAttribute("href", `/fieldwork?research=${id}`);
  expect(requests.every((method) => method === undefined || method === "GET")).toBe(true);
});

test("unknown receipt requires an explicit same-intent retry after reload", async () => {
  window.history.replaceState(null, "", `/?fieldworkResearch=${id}`);
  const attempts: Array<{ path: string; body: string }> = [];
  let response = { ...draft as object, status: "uncertain", request: postedRequest };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === api) return Response.json(project);
    if (init?.method === "POST") {
      attempts.push({ path: url, body: String(init.body) });
      response = delivered;
    }
    return Response.json(response);
  });

  const page = render(<App />);
  expect(await screen.findByRole("button", { name: "核对原研究请求" })).toBeEnabled();
  expect(attempts).toEqual([]);
  page.unmount();

  render(<App />);
  const retry = await screen.findByRole("button", { name: "核对原研究请求" });
  expect(attempts).toEqual([]);
  await userEvent.setup().click(retry);
  expect(await screen.findByRole("heading", { name: "研究报告" })).toBeVisible();
  expect(attempts).toEqual([{ path: `${api}/research/${id}/retry`, body: "{}" }]);
});

test("an unconfigured research service keeps a navigable local draft but cannot send it", async () => {
  window.history.replaceState(null, "", `/?fieldworkResearch=${id}`);
  const post = vi.fn();
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") post();
    return Response.json(url === api ? project : { ...draft, connection: "unconfigured" });
  });
  const first = render(<App />);
  const input = await screen.findByRole("textbox", { name: "研究问题" });
  fireEvent.change(input, { target: { value: "保持草稿，等待配置" } });
  expect(screen.getByRole("button", { name: "发送这份研究请求" })).toHaveAttribute("aria-disabled", "true");
  await userEvent.setup().click(screen.getByRole("button", { name: "发送这份研究请求" }));
  first.unmount();
  render(<App />);
  expect(await screen.findByRole("textbox", { name: "研究问题" })).toHaveValue("保持草稿，等待配置");
  expect(await screen.findByText("独立研究服务尚未配置。草稿可以保留在本会话。")).toBeVisible();
  expect(post).not.toHaveBeenCalled();
});

test("a local follow-up records whom to ask before research and remains readable after its basis changes", async () => {
  window.history.replaceState(null, "", `/fieldwork?research=${id}`);
  let current = { ...draft, connection: "unavailable", follow_up: null as { note: string; owner: string } | null };
  const writes: Array<{ path: string; body: unknown }> = [];
  const note = "请核实此次走查究竟验收交接步骤还是实时告警。";
  const owner = "客户验收负责人";
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === api) return Response.json(project);
    if (init?.method === "POST") {
      writes.push({ path: url, body: JSON.parse(String(init.body)) });
      current = { ...current, follow_up: { note, owner } };
    }
    if (url === `${api}/research`) return Response.json({ active_id: id, records: [] });
    return Response.json(current);
  });
  const user = userEvent.setup();
  const first = render(<Fieldwork />);
  const judgment = await screen.findByRole("region", { name: "本项目适用判断" });
  await user.type(within(judgment).getByRole("textbox", { name: "请核实什么" }), note);
  await user.type(within(judgment).getByRole("textbox", { name: "请谁核实" }), owner);
  await user.click(within(judgment).getByRole("button", { name: "保存待核事项" }));
  expect(await within(judgment).findByText(note)).toBeVisible();
  expect(within(judgment).getByText(owner)).toBeVisible();
  expect(writes).toEqual([{ path: `${api}/research/${id}/follow-up`, body: { revision: 7, note, owner } }]);

  first.unmount();
  current = { ...current, applicable: false };
  render(<Fieldwork />);
  expect(await screen.findByText("依据已经变化，当前适用性需重核。")).toBeVisible();
  expect(screen.getByText(note)).toBeVisible();
  expect(screen.queryByRole("button", { name: "保存待核事项" })).not.toBeInTheDocument();
  expect(writes).toHaveLength(1);
});

test("an accepted receipt without an observed native run stays recoverable without polling", () => {
  const missing: SupplementalResearch = {
    ...draft, action: { ...action, area: "demo", state: "proceed", priority: "high" },
    status: "accepted", connection: "ready", run_id: runId,
  };
  expect(researchInProgress(missing)).toBe(false);
  expect(researchStatus(missing)).toBe("研究状态待核对");
});
