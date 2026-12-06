# DRA Vision v4.2 本地案头

v0.2.2 的 Vision 案头在 `/desk?view=local` 提供业务发现、分角色访谈准备与机会诊断。从自然记录出发，围绕下一项业务决定组织调查，并让补件修订可以回到原证。先看[在线导览](https://itao-ai.github.io/decision-research-agent/)或直接在本地试用。它基于 Vision v4.1 `d716d04`，使用仓库已有的 Node 和 Python 依赖。导入的 Gemini 包 SHA-256 为 `80ee06c55126873da502481456f66c706b81685a49f8e0842826a3831dacc16b`。`/desk` 保留华东履约中心概念演示。

## 启动

从该分支的仓库根目录运行。已有锁定的 Python 环境时可复用。

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  .venv/bin/python -m fieldwork.web --mode replay --root output/desk-v42-local --port 7287
```

- [本地工作案头](http://127.0.0.1:7287/desk?view=local) 可收件、回读材料和已保存版本、编辑及复制工作稿。运行脉络生成和机会诊断需要配置模型目的地并逐份授权材料。
- [概念演示](http://127.0.0.1:7287/desk) 始终使用虚构案例。交接摘要和 Agent 成果的复制文本带 Mock 标记。演示状态保存在当前页面内存中，刷新或选择「重置演示」可重新开始。
- [既有业务诊断](http://127.0.0.1:7287/fieldwork/diagnosis) 继续与本地案头使用同一工作区。按 [Fieldwork 本地运行指南](fieldwork-local.md) 配置本地 MKE、私有模型和隔离公开研究。复用同一 `--root` 可重开当前项目。
- [北辰演示](http://127.0.0.1:7287/fieldwork) 和 [决策研究入口](http://127.0.0.1:7287/) 沿用既有运行方式。以上启动命令无须模型或公开研究凭据。

## 业务发现到工作稿

1. 在「接手新业务（冷收件）」放入自然现场记录，可同时附上首批文本或 CSV。收件创建真实项目和材料版本。材料默认仅在本机可见。
2. 在证据箱核对并授权将交给模型的版本。生成脉络后，先读摘要里的下一项决定，再核对有哪些竞争解释、缺哪份证据、去问谁。可从节点、连线、实体或假设回读原文，再保存确认版。
3. 在「分角色访谈准备」查看候选或确认版，记录访谈进度并链接已导入的文本转写。补件后重新生成，核对哪些判断被新证据改变、哪些仍适用。合稿前确认已有的完成状态和转写仍然适用。
4. 从脉络里的假设跳转到「诊断与工作稿」，核对自动填入的核查问题，再明确启动研判。选择建议后回查证据，编辑、保存并复制工作稿。遇到另一个窗口已保存的修订，比较两份内容后选择处理方式。

脉络与访谈共用整数修订号，机会诊断的工作稿继续使用独立的字符串修订。启动回执丢失时，可在当前项目中恢复上次提交。重新打开项目书签会读取服务端已保存的版本与运行记录。 API 及授权规则见[业务发现接口](../reference/fieldwork-business-discovery.md)。

需求分期、ROI、Agent 委派、上线实绩、MKE 经验模式及跨客立项继续位于概念演示中。

## 示例与旧状态

[发票试跑首件](../../examples/fieldwork/vision-desk-tour/initial.txt)和[补件](../../examples/fieldwork/vision-desk-tour/followup.txt)可按顺序用于试跑。材料属于合成案例，[发布验收](../evidence/fieldwork-vision-release.md)记录了真实模型运行和独立评分。

升级前停止写入并备份原 Fieldwork 根目录。以同一 `--root` 打开可继续查看旧项目和工作稿；若回到 v0.2.1，保留新版本数据副本，脉络与访谈修订可在 v0.2.2 中重开。公开 Research 的回执恢复使用原 Research 存储。

## 检查

```sh
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest -q tests/test_fieldwork_diagnosis.py
```
