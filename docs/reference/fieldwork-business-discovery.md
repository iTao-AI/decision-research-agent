# Fieldwork 业务发现接口

Vision v4.2 的[真实案头](../operations/desk-vision-v4.md)通过本页接口处理冷收件、业务脉络和访谈准备，并继续使用 Diagnosis API 完成机会诊断。能力定义和状态以 [后端路由](../../fieldwork/web.py)、[领域结构](../../fieldwork/diagnosis_discovery.py) 与 [契约测试](../../tests/test_fieldwork_discovery.py) 为准。

## 从现场记录到人工确认

1. 操作者提交自然记录，可同时带首批文本、Markdown 或 CSV。服务原子地创建本地项目和资料版本，默认均未授权给模型。收件回执中的 `suggested_title` 是本地占位名称或输入的名称，`initial_world_model` 为 `null`。生成的标题建议随后出现在候选里。
2. 使用项目详情中实际返回的 `destination`，通过既有材料授权接口为将要使用的版本逐份确认授权。至少授权一份材料后，操作者选择生成。未配置诊断模型时，仍可收件、回读、查看保存版本及编辑人工产物。
3. 本机服务使用同一套 DeepAgents 和来源工具，先从来件判断下一项值得推进的业务决定。候选摘要指出当前取舍和关键证据缺口，脉络与访谈围绕可区分的解释、应找的角色及可核对的记录展开。操作者回读原文后可保存确认版本。
4. 补充权限允许的访谈转写或现场记录后再次生成。候选说明新证据改变了哪项判断、哪些仍适用以及什么还待确认，同时报告稳定节点 ID 上的状态变化。原确认版本、手工稿和历史材料继续可读。

## 端点

共同前缀为 `/api/fieldwork/diagnosis`。表中 `P` 代表 `/projects/{project_id}`。使用本机 Fieldwork 同源请求，写入发送 `application/json`。

| 方法与路径 | 请求 | 响应 |
| --- | --- | --- |
| `POST /intake` | `{key, title?, notes?, materials?: [{title, kind, content}]}` | 201，`{project, suggested_title, initial_world_model: null}`。原键与相同归一化资料重取同一项目，改内容后复用键返回 409。 |
| `GET P/world-model` | 无 | `{revision, confirmed, candidate, runs}`。初始 `revision: 0`，`confirmed` 与 `candidate` 均为空。 |
| `GET P/world-model?revision=N` | 已保存的整数修订号 | 该时点的完整确认产物。无此修订返回 404。 |
| `POST P/world-model/synthesize` | `{key, revision, destination, question?}`。不传问题使用专业业务发现默认问题。 | 202，`{id, question, destination, status, error}`。通过 `GET P/world-model` 的 `runs` 观察。 |
| `POST P/world-model/runs/{id}/cancel` | 可提交 `{}` | 实际运行状态。取消和重启均保留先前已生成或已确认的产物。 |
| `PUT P/world-model` | `{revision, world_model, interview_kit, candidate_run_id?, reviewed_manual_edits?}` | 200，直接返回新保存的完整确认产物。一次提交同时核对节点与访谈的关联。 |
| `GET P/interview-kit` | 无 | 同一修订及访谈投影。最新候选包含 `run_id`、`base_revision`、`interview_kit` 和状态标记。 |
| `GET P/interview-kit?revision=N` | 已保存的整数修订号 | `{revision, interview_kit, candidate_run_id}`。 |
| `PUT P/interview-kit` | `{revision, interview_kit}`，已有确认脉络 | 保存为共同的新修订，返回完整确认产物。该修订复制原业务脉络，并保存更新后的访谈。 |

首批收件支持一至六份文本或 CSV，现场记录计一份。每份最多 96 KiB。PDF 使用已有的单材料接口，并走单独的本机 MKE 授权，见[启动及材料指南](../operations/fieldwork-local.md)。材料、授权与来源继续使用 [Diagnosis 客户端](../../frontend/src/fieldwork/diagnosisClient.ts)，例如 `GET P/materials/{material_id}/source?anchor=p-1`。一次生成沿用现有的材料数、调用数、可读证据和超时上限。

## 结果形状与状态

- **确认产物**包含 `revision`、`world_model`、`interview_kit`、`candidate_run_id`、`has_manual_edits` 与 `based_on_material_ids`。脉络与提纲共享外层整数 `revision`。Diagnosis 工作稿仍用自己的字符串版本号。
- **候选**包含 `run_id`、`base_revision`、`previous_candidate_run_id`、`world_model`、`interview_kit`、`diff`、`based_on_material_ids`、`read_log`、`omitted`、`runtime` 和三个读时标记。 `stale` 表示确认修订已不同。 `materials_changed` 表示活跃材料版本清单已变化。 `authorization_changed` 表示原目的地或本轮所用授权已变化。已有候选仍可本机查看。
- **业务脉络**包含 `suggested_title`、`summary`、`entities`、`nodes`、`edges`、`hypotheses`。节点有 `id`、`order`、`title`、`owner`、`system_ids`、`status`、`metric_summary`、`unknowns`、`citations`。关系和实体也有证据状态。假设包括 `statement`、`target_node_ids`、`disconfirming_check`、`citations`。
- **访谈准备**的 `groups` 包含角色、关联节点、问题和人工完成状态。每组有 `stakeholder_role`、`target_node_ids`、`questions`、`completed`、`linked_transcript_material_id`。问题含 `text`、`why_it_matters` 和来源。模型候选一律由操作者决定何时完成。绑定转写使用本项目的文本版本。
- **状态变化**用 `{added_node_ids, removed_node_ids, status_changes: [{node_id, from, to}]}`。比较对象是生成开始时的确认脉络；未确认时，使用仍有授权的前一候选。不同 ID 分别记作移除或新增。变化是候选的读回信息，操作者仍需核对。
- **证据**使用 `{material_id, anchor}`。标为 `verified`、`bottleneck` 或 `compliance_locked` 的条目需要确切引用。后端核对模型在本轮确实见过这些定位，并校验版本、图关系和问题关联。 `fog`、`hypothesis` 允许无引用。来源校验为人核对业务判断提供依据，正式结论和授权仍由相关人员决定。

运行状态为 `running`、`ready`、`failed`、`cancelled` 或 `interrupted`。运行失败可查看 `error`，并保留上一候选及确认版本。存在活动诊断时，生成与机会诊断互斥。丢失回执时，使用原 `key`、`revision`、`question` 和 `destination` 重取回执。刷新、回读和历史查看通过 GET。服务重启后，操作者明确启动新一轮。

模型提交的候选结构有误时，既有运行会向模型提供有界的字段位置和修复说明。反馈只使用产物契约的字段名、索引和错误类型。修复沿用同一个模型、授权上下文和调用预算。

错误通常通过 `detail.code` 和 `detail.message` 返回。较旧修订得到 `409 discovery_conflict` 及 `detail.latest_revision`。保留尚未保存的内容，再回读服务端版本。

- `409 discovery_candidate_stale` 表示候选的材料版本清单或授权已变化。直接关联此候选被拒绝。操作者可重新生成，也可在读回证据后手动保存所选产物，省略 `candidate_run_id`。
- `409 discovery_manual_review_required` 表示已有确认产物含人工修改。前端应并列展示当前确认版和候选，保留操作者选择的人工作业修改、访谈完成状态和转写关联，再带 `reviewed_manual_edits: true` 保存合稿。当前确认产物中的人工修改只留在本机。生成可读仍获批准的早期模型候选，服务端按现行确认版计算本地差异。
- 引用外项目的材料或候选返回 404。空产物、无效关联和未经本轮读取的模型引用无法形成候选。 `503` 表示生成路径未配置或不可用，仍可继续人工作业。

## 同源调用示例

以下示例从已启动 Fieldwork 的同源页面发出，每次写入应绑定明确的用户操作。等待运行时继续读取项目脉络，直到右侧运行离开 `running`。模型或数据尚未授权时，可先执行收件和读取。

```js
const root = "/api/fieldwork/diagnosis";

async function send(path, body, method = "POST") {
  const response = await fetch(root + path, {
    method,
    mode: "same-origin",
    redirect: "error",
    cache: "no-store",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)
  });
  const payload = await response.json();
  if (!response.ok) {
    throw Object.assign(new Error(payload.detail?.message ?? "提交失败"), {
      status: response.status,
      latestRevision: payload.detail?.latest_revision
    });
  }
  return payload;
}

const intakeIntent = {
  key: crypto.randomUUID(),
  title: "捐赠收件观察",
  notes: "志愿者登记后检查封条。破损例外由谁接手还要确认。"
};
const {project} = await send("/intake", intakeIntent);
const path = "/projects/" + encodeURIComponent(project.id);
const current = await fetch(root + path + "/world-model", {cache: "no-store"}).then(r => r.json());

// 操作者核对实际模型目的地及待授权材料版本后执行。
const source = project.materials[0];
await send(path + "/materials/" + encodeURIComponent(source.id) + "/grant",
  {destination: project.destination, allowed: true}, "PUT");
const runIntent = {key: crypto.randomUUID(), revision: current.revision, destination: project.destination};
const run = await send(path + "/world-model/synthesize", runIntent);

// 操作者核对证据并采用本次候选时执行。读取流程可以轮询 GET。
const latest = await fetch(root + path + "/world-model", {cache: "no-store"}).then(r => r.json());
const candidate = latest.candidate;
if (candidate?.run_id === run.id && !candidate.stale && !candidate.materials_changed &&
    !candidate.authorization_changed && !latest.confirmed?.has_manual_edits) {
  await send(path + "/world-model", {
    revision: latest.revision,
    candidate_run_id: candidate.run_id,
    world_model: candidate.world_model,
    interview_kit: candidate.interview_kit
  }, "PUT");
}
```

复用依据见[本机权责设计](../decisions/fieldwork-local-authority.md#business-discovery-candidates)。跨客雷达、自动分派和远期合规交互仍可在概念演示中查看。
