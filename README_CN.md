[English](README.md) | 中文

# Decision Research Agent (DRA)

> 面向现场交付工程师（FDE）的 **Decision Copilot**。**Fieldwork Vision 案头**将零散现场笔记、分角色访谈、动态补件与机会诊断收进同一个可溯源的本地工作台——联动 **MKE** 回查 PDF 原文，按需联动 **Decision Research** 补充公开研究。

[在线导览（Vision Desk）](https://itao-ai.github.io/decision-research-agent/) · [文档地图](docs/README.md) · [最新稳定版 v0.2.2](https://github.com/iTao-AI/decision-research-agent/releases/latest) · [系统架构](docs/architecture.md)

**[只有四分钟，先问谁？](docs/evidence/fieldwork-four-minute-visit.md)**　试点后分拣只花三分钟，店里真的省了人工吗？用当前源码的[本地案头](docs/operations/desk-vision-v4.md#现场下一问)比两行记录，带着自己的问题去现场。收到补件后，你可以只收证据，保留原问。选样、对照和保存都能离线完成。

![DRA v0.2.2 Vision 案头 — 业务脉络与竞争性解释](examples/fieldwork/vision-desk-tour/assets/discovery.png)

## 本地案头体验：从零散线索到可控交接

1. **冷启动接手（Cold Intake）**：导入现场笔记、访谈纪要或样本表，按版本显式授权模型可读的材料范围，生成围绕下一项业务决定的业务脉络、竞争解释、证据缺口与分角色访谈提纲。
2. **补件动态重判（Follow-up Review）**：新证据进入后，自动将新候选判断与已确认版本逐项对照，清晰呈现哪些旧判断发生改变，并支持一键回读原始段落（[补件核对视图](examples/fieldwork/vision-desk-tour/assets/evolved.png)）。
3. **机会诊断与人工交接（Opportunity Diagnosis & Handoff）**：将经核验的假设带入机会诊断工作区，由操作者审阅、编辑、复制并保存工作稿（[工作稿视图](examples/fieldwork/vision-desk-tour/assets/draft.png)）；重新打开项目可完整恢复证据链与草稿。

## 三个核心工程判断

- **业务状态由应用系统权威掌控**：UI 只负责可读投影，模型输出仅作为候选建议；`ResearchRun`、`EvidenceLedger`、审核状态与规范交付结果均由应用数据库与契约接口唯一持有。
- **证据、引用与核验是三道独立门禁**：来源绑定不等于事实已核验，视觉状态也不等于业务决策。正式业务判断与对外交接权始终保留给操作者。
- **失败必须可见且安全收口（Fail-Closed）**：当证据不足、引用无效或工具异常时，任务保持待复核状态并暴露有界 `failure_cause`，终态通过 fenced finalization 收口，绝不伪造规范报告。

## 架构分工与确定性验证体系

DRA 将框架运行时与业务权威严格解耦，并通过 `.github/workflows/ci.yml` 中的 9 项无外部模型依赖的确定性 CI Proof 守护核心契约：

| 层级 | 核心组件 | 职责边界 |
| :--- | :--- | :--- |
| **前端与案头** | React / TypeScript (`frontend`) + `fieldwork` | Vision 案头（`/desk?view=local`）、机会诊断与研究控制台；纯视图消费，不持有后端权威状态 |
| **编排与服务** | Python 3.11 · FastAPI · LangChain · DeepAgents · LangGraph | `run_id` 约束持久执行、可选 `Idempotency-Key` 对账与 LangGraph 持久化检查点 |
| **诊断与取证** | LangSmith（privacy-first 脱敏诊断）+ MKE CLI | 脱敏运行诊断与可回溯页码的本地 PDF 原文检索 |
| **应用权威层** | Application DB (`ResearchRun` / `EvidenceLedger`) | 持久化运行状态、版本授权、证据账本、审核记录与规范交付结果 |

**核心 CI Proof 亮点**（完整命令、CLI 参数、Core API 与 Loop Kernel 契约见 [运行与验证参考（中文）](docs/reference/runtime-and-verification-cn.md) / [English Reference](docs/reference/runtime-and-verification.md)）：
- **Agent Evaluation Regression Gate**（8 确定性场景、6 类评测器）与 **Sensitivity Gate v2**（3 组健康持久化回放 + 合成负向控制，防止评测器假阳性放行）。
- **Evidence-Gated Loop Kernel**、创建幂等与派发对账、崩溃安全恢复、有界 `failure_cause`、有界实时生产者契约检查及本地安全运行证明。

> **验证边界**：在线导览与 `/fieldwork` 回放基于合成业务记录与真实本地截图；本地 `/desk` 路由保留后续阶段的概念演示。公开演示用于展示产品交互与工程契约，不等同于多租户线上生产部署。

## 快速启动（Local Vision Desk）

需要 Python 3.11 以及 Node.js `22.22.2+`（22.x）或 `24.15.0+`（24.x）。收件、原文回读与草稿编辑无需配置模型密钥；**如需使用模型生成业务脉络、分角色访谈提纲、补件重判或机会诊断建议，则必须配置模型提供商，并按材料版本显式授权模型可读范围**（模型配置、MKE PDF 回读与可选公开研究服务的配置方式见 [Fieldwork 本地运行指南](docs/operations/fieldwork-local.md)）：

```bash
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps --requirement constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build

PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m fieldwork.web --mode replay --root output/vision-desk --port 7287
```

打开 `http://127.0.0.1:7287/desk?view=local` 即可运行本地 Vision 案头。

<details>
<summary>更多运行方式：完整 FastAPI 后端、CLI 工具与零依赖 Static Demo</summary>

- **完整后端与 CLI**：复制 `.env.example` 为 `.env` 并配置模型提供商，运行 `python api/server.py`，确认 `http://127.0.0.1:8000/health` 后执行：
  ```bash
  python tools/decision_research_agent_tool.py doctor
  python tools/decision_research_agent_tool.py run \
    --query "Compare the evidence behind the proposed decision" \
    --wait --result
  ```
  详见 [Getting Started](docs/getting-started.md) 与 [运行与验证参考（中文）](docs/reference/runtime-and-verification-cn.md) / [English Reference](docs/reference/runtime-and-verification.md)。
- **零依赖前端 Static Demo**：进入 `frontend/` 运行 `npm ci && npm run dev -- --host 127.0.0.1`，访问 `/?showcase=overview`、`/?showcase=evidence` 或 `/?showcase=blocked`。
- **MKE PDF 联动与补充公开研究**：详见 [Fieldwork 本地运行指南](docs/operations/fieldwork-local.md) 与 [售后走查指南](docs/operations/fieldwork-after-sales.md)。

</details>

## AI Native 研发协作

项目负责人主导产品方向、范围取舍、架构边界、评测标准与阶段验收；协同 **Gemini**（Vision 界面设计与交互实现）与 **Codex**（后端集成、既有 Harness 质量修正、自动化回归与 Chromium 端到端验证）完成交付。详见 [AGENTS.md](AGENTS.md) 与 [v0.2.2 发布说明](docs/releases/v0.2.2.md)。

## 文档导航与开源许可

- [文档地图](docs/README.md) · [系统架构](docs/architecture.md) · [框架与运行时边界](docs/decisions/framework-runtime-boundaries.md) · [运行与验证契约](docs/reference/runtime-and-verification-cn.md) · [评测与证据索引](docs/evidence/README.md) · [可检查研究发现](docs/operations/research-evidence-delivery.md)（[原生证明](docs/evidence/research-evidence-delivery-v1.md)） · [安全说明](SECURITY.md)
- License: [MIT](LICENSE)

<details>
<summary>更多参考契约与历史版本说明</summary>

- [API 契约](docs/reference/api-contract.md) · [Secure Local Runtime Operations](docs/operations/secure-local-runtime.md) ([Secure Local Runtime v1 Proof](docs/evidence/secure-local-runtime-v1.md)) · [Bounded Live Producer Evaluation](docs/reference/bounded-live-producer-evaluation.md) · [Evidence-Gated Loop Kernel](docs/reference/evidence-gated-loop-kernel.md) ([canonical JSON](docs/evidence/evidence-gated-loop-kernel-v1.json))
- [v0.2.2 发布说明](docs/releases/v0.2.2.md) · [v0.2.1 发布说明](docs/releases/v0.2.1.md) · [v0.2.0 Release Notes](docs/releases/v0.2.0.md) · [v0.1.9 Release Notes](docs/releases/v0.1.9.md) ([v0.1.9 tag](https://github.com/iTao-AI/decision-research-agent/releases/tag/v0.1.9)) · [v0.1.8 Release Notes](docs/releases/v0.1.8.md) · [v0.1.7 Release Notes](docs/releases/v0.1.7.md) · [v0.1.6 Release Notes](docs/releases/v0.1.6.md) · [v0.1.5 Release Notes](docs/releases/v0.1.5.md) · [v0.1.4 Release Notes](docs/releases/v0.1.4.md) · [v0.1.3 Release Notes](docs/releases/v0.1.3.md) · [v0.1.2 Release Notes](docs/releases/v0.1.2.md) · [v0.1.1 Release Notes](docs/releases/v0.1.1.md) · [v0.1.0 Release Notes](docs/releases/v0.1.0.md)

</details>

