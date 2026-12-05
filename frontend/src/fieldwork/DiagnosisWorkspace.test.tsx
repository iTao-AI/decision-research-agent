import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { DiagnosisWorkspace } from "./DiagnosisWorkspace";

const api = "/api/fieldwork/diagnosis";
const projectPath = `${api}/projects/pier`;
const baseProject = {
  id: "pier", title: "码头调度", materials: [], runs: [], proposals: [], latest_proposal: null,
  draft: { revision: "first", text: "", granted: false }, destination: null,
  research_destination: null, pdf_available: false,
};

function openProject(handler: (path: string, options?: RequestInit) => Response | Promise<Response>) {
  window.history.replaceState(null, "", "/fieldwork/diagnosis?project=pier");
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    if (path === `${api}/projects`) return Response.json({ projects: [{ id: "pier", title: "码头调度" }] });
    if (path === `${projectPath}/research` && !options?.method) return Response.json({ research: [] });
    return handler(path, options);
  });
  render(<DiagnosisWorkspace />);
  return userEvent.setup();
}

afterEach(() => vi.unstubAllGlobals());

test("creates an empty project and can enter material without any provider", async () => {
  const user = userEvent.setup();
  let created = false;
  let recorded: unknown;
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    if (path === `${api}/projects` && options?.method === "POST") {
      expect(JSON.parse(String(options.body))).toEqual({ title: "码头调度" });
      created = true;
      return Response.json(baseProject);
    }
    if (path === `${api}/projects`) return Response.json({ projects: created ? [{ id: "pier", title: "码头调度" }] : [] });
    if (path === `${projectPath}/materials` && options?.method === "POST") recorded = JSON.parse(String(options.body));
    if (path === `${projectPath}/research`) return Response.json({ research: [] });
    if (path === projectPath || path === `${projectPath}/materials`) return Response.json(recorded
      ? { ...baseProject, materials: [{ id: "m1", title: "夜班札记", kind: "text", anchors: ["p-1"],
        columns: [], version: 1, granted: false, active: true, replaces: null }] } : baseProject);
    throw new Error(`Unexpected request ${path}`);
  });
  render(<DiagnosisWorkspace />);

  await user.type(await screen.findByLabelText("项目名称"), "码头调度");
  await user.click(screen.getByRole("button", { name: "创建项目" }));
  await screen.findByRole("heading", { name: "码头调度" });
  await user.click(screen.getByText("添加材料"));
  await user.type(screen.getByLabelText("材料标题"), "夜班札记");
  await user.type(screen.getByLabelText("材料内容"), "调度交接时重复登记。");
  await user.click(screen.getByRole("button", { name: "保存材料" }));
  expect(await screen.findByText("夜班札记")).toBeVisible();
  expect(recorded).toEqual({ title: "夜班札记", kind: "text", content: "调度交接时重复登记。" });
  expect(screen.getByRole("button", { name: "启动诊断" })).toBeDisabled();
  expect(new URLSearchParams(window.location.search).get("project")).toBe("pier");
});

test("retains unstaged text after a revision conflict and copies the actual work draft", async () => {
  let draft = { ...baseProject.draft, text: "初稿" };
  const requests: unknown[] = [];
  const remoteDraft = { ...baseProject.draft, revision: "second", text: "同事已保存的新版" };
  const user = openProject((path, options) => {
    if (path === `${projectPath}/drafts`) return Response.json([{ revision: "second", preview: "同事已保存的新版" }]);
    if (path === `${projectPath}/drafts/second`) return Response.json(remoteDraft);
    if (path === `${projectPath}/draft` && options?.method === "PUT") {
      requests.push(JSON.parse(String(options.body)));
      if (requests.length === 1) {
        draft = remoteDraft;
        return Response.json({ detail: { code: "draft_conflict", message: "修订冲突" } }, { status: 409 });
      }
      draft = { ...draft, revision: "third", text: "我的本地修订" };
      return Response.json(draft);
    }
    return Response.json({ ...baseProject, draft });
  });

  const workDraft = await screen.findByRole("textbox", { name: "工作稿正文" });
  await user.clear(workDraft);
  await user.type(workDraft, "我的本地修订");
  await user.click(screen.getByRole("button", { name: "保存工作稿" }));
  expect(await screen.findByText(/你的未保存编辑已保留/)).toBeVisible();
  expect(workDraft).toHaveValue("我的本地修订");
  await user.click(screen.getByRole("button", { name: "复制工作稿" }));
  expect(await navigator.clipboard.readText()).toBe("我的本地修订");
  const latest = screen.getByRole("textbox", { name: "核对最新已保存文字" });
  expect(latest).toHaveValue("同事已保存的新版");
  await user.click(screen.getByRole("button", { name: "继续手动合稿" }));
  expect(latest).toBeVisible();
  await user.click(screen.getByRole("button", { name: "保存工作稿" }));
  expect(await screen.findByText("工作稿已保存。")).toBeVisible();
  expect(requests).toEqual([{ revision: "first", text: "我的本地修订" }, { revision: "second", text: "我的本地修订" }]);
  expect(workDraft).toHaveValue("我的本地修订");
  await user.click(screen.getByText("历史工作稿"));
  await user.click(await screen.findByRole("button", { name: /同事已保存的新版/ }));
  expect(await screen.findByRole("textbox", { name: "历史工作稿正文" })).toHaveValue("同事已保存的新版");
});

test("opens the cited observed CSV operands and saves only the selected suggestion with material linkage", async () => {
  const calc = { material_id: "m1", anchor: "calc-sum-0" };
  const proposal = { id: "proposal", recommendation: "调整排班记录流程", rationale: "两批记录耗时合计 12 分钟。",
    alternatives: "保持人工登记", test: "先走一遍交接", change_notes: "首次诊断", citations: [calc],
    public_question: null, read_log: [calc], omitted: [], source_material_ids: ["m1"] };
  let saved: unknown;
  const savedText = "交接备注\n\n两批记录耗时合计 12 分钟。\n\n引用\n班次记录 · calc-sum-0 · 第 1 版";
  const user = openProject((path, options) => {
    if (path === `${projectPath}/materials/m1/source?anchor=calc-sum-0`) return Response.json({ ...calc, kind: "csv", title: "班次记录",
      operation: "sum", column: "分钟", value: 12, sample_size: 2, total_rows: 3, empty_rows: [4],
      rows: [{ anchor: "row-2", row: 2, value: "5" }, { anchor: "row-3", row: 3, value: "7" }] });
    if (path === `${projectPath}/draft`) {
      saved = JSON.parse(String(options?.body));
      return Response.json({ ...baseProject.draft, revision: "saved", text: savedText,
        proposal_basis: [{ id: "proposal", citations: [calc] }] });
    }
    return Response.json({ ...baseProject, latest_proposal: proposal, proposals: [proposal],
      draft: { ...baseProject.draft, text: saved ? savedText : "交接备注",
        proposal_basis: saved ? [{ id: "proposal", citations: [calc] }] : [] },
      materials: [{ id: "m1", title: "班次记录", kind: "csv", anchors: ["row-2", "row-3", "row-4"],
        columns: ["分钟"], version: 1, granted: false, active: true, replaces: null }],
    });
  });

  const citations = await screen.findByRole("region", { name: "引用与核算" });
  await user.click(within(citations).getByRole("button", { name: /班次记录.*calc-sum-0/ }));
  const source = await screen.findByRole("region", { name: "来源回读" });
  expect(within(source).getByRole("table")).toHaveTextContent(/2\s*5/);
  expect(within(source).getByRole("table")).toHaveTextContent(/3\s*7/);
  expect(await within(source).findByText(/12/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "关闭来源" }));
  await user.click(screen.getByRole("button", { name: "将判断依据加入工作稿" }));
  expect(screen.getByRole("textbox", { name: "工作稿正文" })).toHaveValue(savedText);
  await user.click(screen.getByRole("button", { name: "保存工作稿" }));
  await screen.findByText("工作稿已保存。");
  expect(saved).toEqual({ revision: "first", text: savedText, source_material_ids: ["m1"], proposal_ids: ["proposal"] });
  await user.click(screen.getByText("工作稿依据"));
  const draftBasis = within(screen.getByRole("region", { name: "工作稿依据" }));
  await user.click(draftBasis.getByRole("button", { name: /班次记录.*calc-sum-0/ }));
  expect(await within(screen.getByRole("region", { name: "来源回读" })).findByText(/12/)).toBeVisible();
});

test("labels the exact launch revision, model input and difference from the saved draft", async () => {
  const older = { id: "older", recommendation: "旧的建议", rationale: "", alternatives: "", test: "", change_notes: "",
    citations: [], public_question: null, read_log: [], omitted: [], draft_revision: "launch-revision-1",
    draft_in_model_context: true };
  const latest = { ...older, id: "latest", recommendation: "当前建议", draft_revision: "launch-revision-2",
    draft_in_model_context: false };
  const user = openProject(() => Response.json({ ...baseProject, latest_proposal: latest, proposals: [latest, older],
    draft: { ...baseProject.draft, revision: "launch-revision-2", text: "我保存的稿件" } }));

  const current = within(await screen.findByRole("article", { name: "最新建议" }));
  expect(current.getByText(/启动时的已保存工作稿/)).toHaveTextContent("launch-revision-2");
  expect(current.getByText("与当前已保存稿是同一修订。")).toBeVisible();
  expect(current.getByText("该版工作稿正文未进入本轮模型输入。")).toBeVisible();
  await user.type(screen.getByRole("textbox", { name: "工作稿正文" }), " 临时编辑");
  expect(current.getByText("与当前已保存稿是同一修订。")).toBeVisible();
  await user.selectOptions(screen.getByLabelText("对照历史建议"), "older");
  const history = within(screen.getByRole("article", { name: "历史建议" }));
  expect(history.getByText(/启动时的已保存工作稿/)).toHaveTextContent("launch-revision-1");
  expect(history.getByText(/当前已保存稿已更新/)).toHaveTextContent("launch-revision-2");
  expect(history.getByText("该版工作稿正文已作为本轮模型输入。")).toBeVisible();
  expect(screen.getByRole("textbox", { name: "工作稿正文" })).toHaveValue("我保存的稿件 临时编辑");
});

test("sends only the reviewed public research question linked to the saved revision", async () => {
  let submitted: unknown;
  const destination = "http://127.0.0.1:7218";
  const question = "如何测量人工交接步骤的耗时？";
  const user = openProject((path, options) => {
    if (path === `${projectPath}/research` && options?.method === "POST") {
      submitted = JSON.parse(String(options.body));
      return Response.json({ id: "r1", project_id: "pier", revision: "first", question, destination, connection: "ready",
        status: "uncertain", run_id: null, run: null, findings: null });
    }
    return Response.json({ ...baseProject, research_destination: destination, draft: { ...baseProject.draft, text: "内部数据：残损 4 件" } });
  });

  const research = within(await screen.findByRole("region", { name: "公开研究" }));
  await user.type(research.getByRole("textbox", { name: "准备公开研究问题" }), ` ${question} `);
  const submit = research.getByRole("button", { name: "提交公开研究" });
  expect(submit).toBeDisabled();
  const preview = research.getByRole("region", { name: "实际外发请求" });
  expect(preview).toHaveTextContent(destination);
  expect(preview).toHaveTextContent(question);
  expect(preview).not.toHaveTextContent("内部数据");
  await user.click(research.getByLabelText("我已核对外发问题，确认发送"));
  await user.click(submit);
  expect(await research.findByRole("button", { name: "按原问题安全恢复" })).toBeVisible();
  expect(submitted).toEqual({ destination, confirmed: true, revision: "first", question, key: expect.any(String) });
});

test("withdraws a replaced material grant and the previous draft grants from the current project", async () => {
  const destination = "明确批准的模型";
  const old = { id: "old", title: "夜班札记", kind: "text", active: false, granted: true, version: 1,
    anchors: ["p-1"], columns: [], replaces: null };
  const current = { ...old, id: "new", active: true, granted: false, version: 2, replaces: "old" };
  let oldGranted = true;
  let historicalGrants = true;
  const user = openProject((path, options) => {
    if (path === `${projectPath}/materials/old/grant`) {
      expect(JSON.parse(String(options?.body))).toEqual({ allowed: false, destination });
      oldGranted = false;
      return Response.json({ ...old, granted: false });
    }
    if (path === `${projectPath}/draft/grant`) {
      expect(JSON.parse(String(options?.body))).toEqual({ allowed: false, destination, revision: "first" });
      historicalGrants = false;
    }
    return Response.json({ ...baseProject, destination, materials: [{ ...old, granted: oldGranted }, current],
      draft: { ...baseProject.draft, historical_grants: historicalGrants } });
  });

  await user.click(await screen.findByRole("button", { name: "撤回授权 夜班札记 第 1 版" }));
  await screen.findByText("材料的诊断授权已撤回。");
  expect(screen.queryByRole("button", { name: "撤回授权 夜班札记 第 1 版" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "回读 夜班札记 p-1 第 1 版" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "撤回此前工作稿授权" }));
  await screen.findByText("此前工作稿的诊断授权已撤回。");
  expect(screen.queryByRole("button", { name: "撤回此前工作稿授权" })).not.toBeInTheDocument();
});

test("allows withdrawing grants to an old destination even when the model has been disabled", async () => {
  const oldDestination = "旧模型目的地";
  const material = { id: "old", title: "夜班札记", kind: "text", active: false, granted: false, version: 1,
    anchors: ["p-1"], columns: [], replaces: null, grant_destination: oldDestination };
  const current = { ...material, id: "new", active: true, version: 2, replaces: "old", grant_destination: null };
  let materialDestination: string | null = oldDestination;
  let draftDestination: string | null = oldDestination;
  const user = openProject((path, options) => {
    if (path === `${projectPath}/materials/old/grant`) {
      expect(JSON.parse(String(options?.body))).toEqual({ allowed: false, destination: oldDestination });
      materialDestination = null;
    }
    if (path === `${projectPath}/draft/grant`) {
      expect(JSON.parse(String(options?.body))).toEqual({ allowed: false, destination: oldDestination, revision: "first" });
      draftDestination = null;
    }
    return Response.json({ ...baseProject, materials: [{ ...material, grant_destination: materialDestination }, current],
      draft: { ...baseProject.draft, text: "先核实分工", grant_destination: draftDestination } });
  });

  await user.click(await screen.findByRole("button", { name: "撤回授权 夜班札记 第 1 版" }));
  await screen.findByText("材料的诊断授权已撤回。");
  expect(screen.queryByRole("button", { name: /授权诊断 夜班札记/ })).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "撤回工作稿授权" }));
  await screen.findByText("工作稿的诊断授权已撤回。");
  expect(screen.queryByRole("button", { name: "撤回工作稿授权" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "启动诊断" })).toBeDisabled();
});

test("grants and revokes the exact replaced version that was imported without a model grant", async () => {
  const destination = "明确批准的模型";
  const previous = { id: "old", title: "夜班札记", kind: "text", active: false, granted: false, version: 1,
    anchors: ["p-1"], columns: [], replaces: null };
  const current = { ...previous, id: "new", active: true, version: 2, replaces: "old" };
  const unrelated = { ...previous, id: "other", title: "其他交接备注", active: true };
  const draft = { ...baseProject.draft, text: "留在项内的工作稿" };
  const requests: Array<{ path: string; body: unknown }> = [];
  let granted = false;
  const user = openProject((path, options) => {
    if (path === `${projectPath}/materials/old/grant` && options?.method === "PUT") {
      const body = JSON.parse(String(options.body));
      requests.push({ path, body });
      granted = body.allowed;
      return Response.json({ ...previous, granted, grant_destination: granted ? destination : null });
    }
    if (path !== projectPath) throw new Error(`Unexpected request ${path}`);
    return Response.json({ ...baseProject, destination, draft,
      materials: [{ ...previous, granted, grant_destination: granted ? destination : null }, current, unrelated] });
  });

  const materials = within(await screen.findByRole("region", { name: "项目材料" }));
  await user.click(await materials.findByRole("button", { name: "授权诊断 夜班札记 第 1 版" }));
  const revoke = await materials.findByRole("button", { name: "撤回授权 夜班札记 第 1 版" });
  expect(revoke.closest("li")).toHaveTextContent(/第 1 版.*历史版.*已授权给当前诊断目的地/);
  expect(materials.getByRole("button", { name: "授权诊断 夜班札记 第 2 版" }).closest("li"))
    .toHaveTextContent(/第 2 版.*当前版.*未授权给当前诊断目的地/);
  expect(materials.getByRole("button", { name: "授权诊断 其他交接备注 第 1 版" })).toBeEnabled();
  expect(screen.getByRole("textbox", { name: "工作稿正文" })).toHaveValue(draft.text);
  expect(screen.getByText(/1 份材料已授权.*含 1 份旧版.*无已授权稿/)).toBeVisible();

  await user.click(revoke);
  expect((await materials.findByRole("button", { name: "授权诊断 夜班札记 第 1 版" })).closest("li"))
    .toHaveTextContent(/历史版.*未授权给当前诊断目的地/);
  expect(materials.getByRole("button", { name: "回读 夜班札记 p-1 第 1 版" })).toBeVisible();
  expect(requests).toEqual([
    { path: `${projectPath}/materials/old/grant`, body: { allowed: true, destination } },
    { path: `${projectPath}/materials/old/grant`, body: { allowed: false, destination } },
  ]);
});

test("rejects a malformed UTF-8 file and preserves the existing material entry", async () => {
  const user = openProject(() => Response.json(baseProject));
  await user.click(await screen.findByText("添加材料"));
  const content = screen.getByRole("textbox", { name: "材料内容" });
  await user.type(content, "先保存我已填的文字");
  const invalid = Uint8Array.of(0xc3, 0x28);
  const picked = Object.assign(new File([invalid], "现场札记.txt", { type: "text/plain" }), {
    arrayBuffer: async () => invalid.buffer,
    text: async () => "�(",
  });
  await user.upload(screen.getByLabelText("从文件填入（CSV、TXT、Markdown）"), picked);
  expect(await screen.findByRole("alert")).toHaveTextContent(/UTF-8/);
  expect(content).toHaveValue("先保存我已填的文字");
});
