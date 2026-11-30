# Fieldwork 售后走查联调

本例使用虚构设备工单与客户回函。工单事实、客户签认、DRA 采纳和向专用测试表授权创建各有自己的依据。DRA 只登记一条准备两份脱敏样本的任务，工单关闭仍由有权人员完成。

## 先开全新环境

从同时含本轮代码和现有 Fieldwork 的 checkout 启动。准备 Python 3.11、前端锁文件支持的 Node.js、独立 MKE CLI。MKE 源码版本应支持按 Source/Publication 检索、PDF 页浏览和 Evidence 精确读回。已用 MKE `3b9c8da7484f8bac65c2a07898d9c97ef015dab7` 验证。安装使用项目锁定版本。

```sh
dra_python="$(command -v python3.11 || uv python find --offline 3.11)"
"$dra_python" --version
"$dra_python" -m venv .venv
. .venv/bin/activate
pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
export FIELDWORK_MKE=/absolute/path/to/multimodal-knowledge-engine/.venv/bin/mke
test -x "$FIELDWORK_MKE" && "$FIELDWORK_MKE" --help
fieldwork_state="$(mktemp -d)"
"$FIELDWORK_MKE" --db "$fieldwork_state/mke-health.sqlite3" sources list --json
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root "$fieldwork_state" \
  --mode mke-replay --mke "$FIELDWORK_MKE" --port 7207
```

若 MKE 已在 PATH，先用 `command -v mke` 取得路径，或从独立 MKE checkout 检查 `.venv/bin/mke`，再将绝对路径填入上面的变量。Python 已装在其他位置时，也可把 `dra_python` 直接设为该可执行文件的绝对路径，先确认它报告 Python 3.11。

MKE 的独立检查应返回成功且新库无来源。另开终端检查 DRA，再用浏览器打开项目。MKE 探测使用单独库，项目资料会进入应用自己的库。

```sh
curl --fail --silent http://127.0.0.1:7207/api/fieldwork/projects/northstar/health
```

[DRA Fieldwork](http://127.0.0.1:7207/fieldwork) 应显示 `MKE 实读 · 受控分析`。此处真实写入本地工作台与 MKE 库，分析器依据 PDF 的结构台账字段重放。联网模型模式需另配置模型和用量，见 [Fieldwork 本地运维](fieldwork-local.md)。飞书开关默认关闭。

真实模型入口读取当前回函与工单的正文，回放字段留在本地原文账本。系统只在正文能明确对应批准人与时点、对客用途、适用范围和两份样本时提供外发预览。签认、处理、全范围复测、关键遗留和关单流水各按正文核对。工单抬头和工作范围描述本身不能证明复测通过。当前只支持识别有限的文书表达，正文被判待核时，按页面的责任角色和事项核对原文或补收材料。此前已确认的快照仍可查，首次外发需用当前资料重新分析和采纳。

在「阶段评审」查看「对客走查许可」，逐项打开当前回函的签发、权限、场次、样本和剩余限制原句。实时接口由回函所指的角色另行审批。采纳后从「查看走查准备任务」核对本地预览和两份样本的依据码，无需配置飞书。新材料使原预览不再适用时，可在历史确认版本回查原句。需要对外登记时，仍单独核对目标测试表并明确授权。

## 由操作者配置专用测试表

真人联调开放后，由操作者本人进行本节的鉴权、读写和排障。之前可用文末本地模拟表练习。

建一张新的飞书多维表格测试表。文本字段设为 `动作ID`、`任务标题`、`负责人角色`、`确认版本`、`用途`、`样本甲`、`样本甲依据`、`样本乙`、`样本乙依据`。将 `任务状态` 设为单选，加入 `待准备` 和 `已完成`。负责人是角色文本，使用本案例的匿名数据。先手工加一条已知合成行，把动作 ID 填为 `FW-HEALTH-V1`，任务标题为 `Fieldwork 合成校验行`。预检查这一行和字段模式。

自建应用要具备字段读取 `base:field:read`、记录搜索 `base:record:retrieve`、新增记录 `base:record:create`，并在专用测试表资源侧拥有相应访问权限。启用扩展权限时同时核对该行、字段和新建记录权限。用应用发布后的权限和记录资源做测试。凭据由本人写到仓库外私有配置文件，设置为仅本人可读，再沿用同一个项目状态目录重启。实际调用仅使用飞书官方 OAuth 和多维表格接口。[自建应用鉴权](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/authentication-management/access-token/tenant_access_token.md) · [字段](https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-field/list.md) · [创建](https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-record/create.md) · [独立搜索](https://open.feishu.cn/document/docs/bitable-v1/app-table-record/search.md)

私有文件字段名如下，自行填值。

```dotenv
FIELDWORK_FEISHU_APP_ID=
FIELDWORK_FEISHU_APP_SECRET=
FIELDWORK_FEISHU_BASE_TOKEN=
FIELDWORK_FEISHU_TABLE_ID=
```

```sh
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root "$fieldwork_state" \
  --mode mke-replay --mke "$FIELDWORK_MKE" --port 7207 --feishu-env-file /private/path/to/test-table.env
```

项目状态与测试表各自用全新的专用实例完成首轮。测试只写一条任务记录。保存回执时可记录动作 ID、record_id、测试表指纹、状态、HTTP 结果及脱敏请求标识，凭据留在私有配置。

## 3–5 分钟走查

1. **0:00–1:00** 在收件箱分别上传 `examples/fieldwork/after-sales/development/round-02/` 的工单和回函。选关联工单，在回函行点「分析材料」。核对两个来源的原句、签认人及委托、时间、范围和待办。结论「具备关闭条件」仍需有权人员办理与留下关闭流水。
2. **1:00–2:00** 可先退回并填写要查的条件，再次分析后采纳。保存 V2。打开阶段工作区，点击只读测试表预检，核对目标指纹、合成行和字段。预检验证读取能力。单独核对实际用途和字段，再勾选并由本人授权创建。
3. **2:00–3:00** 在飞书表里核对这一行。回工作台按动作 ID 独立读回，对齐 record_id、负责人、确认版本和用途。去表里把样本甲、样本甲依据、样本乙、样本乙依据填为 `YB-41`、`GC-41`、`YB-57`、`GC-57`，把任务标为「已完成」。
4. **3:00–4:00** 在 DRA 独立读回，亲自比对两份样本及各自证据，再确认准备进度。复研应提议与售后主管走查样本，实时接口仍等客户 IT，访谈继续。关闭页面，停启同一命令并使用同一状态目录，从新会话回查 V2 和任务。若需要撤回对照，用 `round-05/correspondence.pdf` 作为原回函替换，历史任务只供回查。
5. **4:00–5:00** 复盘一次本人完成的可逆故障。可以在实际专用表预检前暂时用一份隔离配置填入该表的错写 table ID，观察失败类别、没有写意图，恢复正确配置再预检。若真实故障是表权限欠缺，通过已知合成行查字段、行权限与应用版本，修好后重试只读预检。保存失败和恢复各一条脱敏记录。

外发回执不明、查询空、多条结果、字段不符或权限错误时，工作台保留原动作，使用「独立读回任务」查同一 ID。外部故障或延迟都不触发第二条。成功读取无行也不能证明先前未执行。目标指纹变化时恢复最初授权的配置，再查已保存任务。存在关键遗留或签认权限疑点时继续查相应责任方，人工采纳或飞书打勾均不能消除这些条件。

首次授权会再次只读核对固定测试表、状态选项和合成校验行。复验失败时不新增意图或记录，修正后重新做只读预检。飞书仍可在复验完成后、创建请求送达前改表。本地会保留这次写入意图和实际回执，如结果不明则独立读回。

## 可先演练回执丢失

另用临时状态，以 `--sandbox-bitable --sandbox-drop-create-receipt` 替代飞书配置。真实 MKE 仍可使用。授权后本地模拟表先登记、再让回执超时，重启后独立读回同一动作。用另一个终端模拟人工在表侧填好样本。

```sh
python -m fieldwork.web --root "$fieldwork_state" --sandbox-bitable \
  --sandbox-complete "$FIELDWORK_ACTION_ID" YB-41 GC-41 YB-57 GC-57
```

`FIELDWORK_ACTION_ID` 由已授权任务页面复制。此故障及表侧变更均为模拟。

## 首轮人工与 AI 辅助记录

分别拿相同的两份合成资料、相同工单状态、同样的目标字段以及各自新建的测试状态。人工版用 PDF 阅读器、工作记录和测试表，人工作出同样的状态、范围和负责人判断。辅助版使用 Fieldwork。每臂从拿到可读资料和任务要求计时，到写意图、独立读回、复研决策与一次恢复证据都能回查时结束。各自记总用时和纯工作时间，按步骤暂停标出外部等待。顺序、熟悉度、使用的受控或真实模型和故障设置一并登记。真实联调无法完成时如实留空或记失败原因。

| 记录 | 人工 | Fieldwork 辅助 |
| --- | --- | --- |
| 资料、版本、顺序与计时起止 |  |  |
| 实际步骤、等待与总耗时 |  |  |
| 签认、权限、处理/验证与遗留判断 |  |  |
| 命中的原句、漏引或错引、人工改判 |  |  |
| 授权范围、字段、写入与独立读回 |  |  |
| 故障、恢复及重新启动结果 |  |  |
| 用到的模型或受控回放及限制 |  |  |
