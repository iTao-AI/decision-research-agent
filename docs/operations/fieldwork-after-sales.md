# Fieldwork 售后走查联调

本例使用虚构设备工单与客户回函。客户签认和展示许可来自原件，工作台采纳由操作者确认，向指定测试表登记还需另行授权。DRA 只登记一条准备两份脱敏样本的任务，工单关闭仍由有权人员完成。

## 先用本地模拟表走查

从解压后的发布源码或 checkout 根目录启动。按 [Fieldwork 回放指南](fieldwork-local.md#start-the-credential-free-replay) 安装锁定的 Python 和前端依赖并构建前端，跳过该指南的服务启动命令。另备一个已安装的 MKE CLI，须支持按 Source/Publication 检索、PDF 页浏览和 Evidence 精确读回。售后流程曾使用 MKE `3b9c8da7484f8bac65c2a07898d9c97ef015dab7` 验证。本节无需模型付费、模型凭据或飞书账号。

如果尚未安装 MKE，可在独立目录按对应版本的 Quick Verify 安装，再使用其虚拟环境中的 `mke`。[对应版本的 MKE 安装说明](https://github.com/iTao-AI/multimodal-knowledge-engine/blob/3b9c8da7484f8bac65c2a07898d9c97ef015dab7/README.md#quick-verify)

```sh
. .venv/bin/activate
# MKE 已加入 PATH 时使用这行。否则将下面的变量设为已安装 CLI 的绝对路径。
FIELDWORK_MKE="$(command -v mke)"
test -x "$FIELDWORK_MKE"
fieldwork_state="$PWD/output/fieldwork-after-sales-sandbox"
mkdir -p "$fieldwork_state"
"$FIELDWORK_MKE" --db "$fieldwork_state/mke-health.sqlite3" sources list --json
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root "$fieldwork_state" \
  --mode mke-replay --mke "$FIELDWORK_MKE" --port 7207 --sandbox-bitable
```

MKE 的独立检查应返回成功且新库无来源。另开终端检查 DRA，再用浏览器打开项目。MKE 探测库独立于应用的项目库。用新的状态目录从头练习。用同一个目录停启可恢复此前的采纳、任务和反馈。

```sh
curl --fail --silent http://127.0.0.1:7207/api/fieldwork/projects/northstar/health
```

[DRA Fieldwork](http://127.0.0.1:7207/fieldwork) 应显示 `MKE 实读 · 受控分析`，任务区显示「本地模拟」。这一组合真实读写本地项目与 MKE 库，按 PDF 的结构台账字段重放建议，测试任务写入同一状态目录下的模拟表。

1. 在「变更收件箱」分别上传 [round-02 工单](../../examples/fieldwork/after-sales/development/round-02/work-order.pdf) 和 [round-02 回函](../../examples/fieldwork/after-sales/development/round-02/correspondence.pdf)。选关联工单，在回函旁点「分析材料」。在「阶段评审」打开当前回函的签发、用途、场次、样本与限制原句。确认建议后，从「查看走查准备任务」核对 V2 预览。
2. 看到「本地模拟」后点「只读预检」。核对目标和字段，勾选本次授权并点「授权创建测试任务」。复制页面上的动作 ID。在另一个终端从同一源码根目录运行以下命令，模拟表侧反馈。

```sh
. .venv/bin/activate
fieldwork_state="$PWD/output/fieldwork-after-sales-sandbox"
# 将这里设为当前页面实际登记的动作 ID。
FIELDWORK_ACTION_ID=FW-...
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root "$fieldwork_state" \
  --sandbox-bitable --sandbox-complete "$FIELDWORK_ACTION_ID" YB-41 GC-41 YB-57 GC-57
```

3. 在工作台点「独立读回任务」，核对同一动作、完成状态和两份样本及依据。与工单比对后点「确认样本准备」，再点「复研回函与工单」。建议应改为与售后主管走查样本，实时接口仍等客户 IT，现场访谈可继续。采纳符合原件的安排后，回到「项目现场」查看当前行动，并保留 V2 供回查。
4. 若要练习创建回执丢失，另用全新的状态目录，在启动命令中加 `--sandbox-drop-create-receipt`。模拟表先登记再丢弃回执。重启后用「独立读回任务」查原动作。后续模拟反馈命令也使用这个新目录。

完成上述样本准备后，可 [从确认的行动发起补充研究](fieldwork-local.md#start-supplemental-public-research-from-an-action)。已有固定本机体验实例的数据库与快捷脚本留在原机器上。其他读者可从发布源码按上述步骤建立自己的实例。

## 许可与原文

联网模型模式见 [Fieldwork 本地运维](fieldwork-local.md#use-a-real-mke-library)。真实模型入口读取当前回函与工单的正文，回放字段留在本地原文账本。系统只在原件能明确对应批准人与时点、对客用途、适用范围和两份样本时提供外发预览。签认、处理、全范围复测、关键遗留和关单流水各按原件核对。正文被判待核时，按页面的事项和责任角色核对原件或补收材料。此前已确认的快照仍可查，首次外发需用当前资料重新分析和采纳。

在「阶段评审」查看「对客走查许可」，逐项打开当前回函的签发、权限、场次、样本和剩余限制原句。实时接口由回函所指的角色另行审批。采纳后从「查看走查准备任务」核对本地预览和两份样本的依据码，无需配置飞书。新材料使原预览不再适用时，可在历史确认版本回查原句。需要对外登记时，仍单独核对目标测试表并明确授权。

## 由操作者配置专用测试表

只有掌握专用测试表和应用权限的操作者需要本节。请用新的项目状态目录与测试表，排除模拟表已有的意图，按现场授权准备凭据。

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
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root "$PWD/output/fieldwork-after-sales-feishu" \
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

## 验证范围

- 本机端到端联调使用了真实 Fieldwork 和 Research HTTP 服务、MKE 实读、合成工单与回函。补充研究的模型与搜索通过受控 HTTP 返回，任务登记与反馈使用本地模拟表。
- 较早的独立联调在飞书专用测试表创建了一条合成准备任务，按同一动作独立读回，并验证完成反馈。保存的固定实例只供原机器恢复。
- 操作者个人可用性验收未完整进行。当前证据覆盖本地流程与前述专用表操作，生产部署、企业采用和真实模型泛化仍待各自验证。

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
