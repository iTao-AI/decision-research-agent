[English](./README.md) | [中文](./README_CN.md)

# Decision Research Agent

DRA 是面向现场交付工程师（FDE）的 Decision Copilot。Fieldwork 把零散现场记录、下一项业务决定和待查证据放在同一个项目案头。需要补充公开方法或行业依据时，按需使用 Decision Research。MKE 为本地项目提供可回查的 PDF 证据。

[看在线导览](https://itao-ai.github.io/decision-research-agent/) · [本地运行新版案头](docs/operations/desk-vision-v4.md) · [最新稳定发布](https://github.com/iTao-AI/decision-research-agent/releases/latest)

![Vision 案头根据补件更新业务判断，并保留已确认版本供对照](examples/fieldwork/vision-desk-tour/assets/evolved.png)

## 在本地推进一个项目

1. 在「接手新业务」放入现场笔记、访谈纪要或样本表。
2. 授权模型可使用的材料版本，生成围绕下一项业务决定的脉络、竞争解释、证据缺口和分角色访谈提纲。回读依据后确认保存。
3. 导入补件，对照哪些旧判断改变、哪些仍待核。把值得验证的假设带入机会诊断，编辑、保存和复制工作稿。重新打开项目可接着查原文和继续编辑。

需要 Python 3.11 和 Node.js 22.22.2 或更高的 22.x 版本，或 24.15.0 或更高的 24.x 版本。从发布源码或仓库根目录运行：

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps --requirement constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m fieldwork.web --mode replay --root output/vision-desk --port 7287
```

打开[本地 Vision 案头](http://127.0.0.1:7287/desk?view=local)。收件、回读及编辑无需模型凭据。生成建议需配置模型并按版本授权。通过 MKE 读 PDF、或单独确认后发起公开研究的配置见[本地运行指南](docs/operations/fieldwork-local.md)。

在线导览使用合成业务记录和真实本地界面的截图。本地 `/desk` 仍可体验后续工作阶段的概念演示。长期方向包括主动发现待推进事项与拓展交付闭环。当前工作台由操作者确认业务判断和交接内容。[产品范围](docs/prd.md) · [发布验收证据](docs/evidence/fieldwork-vision-release.md)

## AI Native 研发

项目负责人确定产品方向、范围与阶段验收。Gemini 主导 Vision 前端体验和实现，Codex 负责后端集成、原有 Harness 内的质量修正、回归验证和浏览器验收。发布记录分别呈现模型研判、工程验证和操作者最终取得的工作稿。[研发与验证过程](docs/development/ai-assisted-engineering.md#vision-desk-delivery)

## Fieldwork 项目工作台

原有 `/fieldwork` 用北辰装备的合成售后试点演示 PDF 取证、变更评审、人工确认和按版本交付。也可用已安装的 MKE CLI 和本地模拟表走查售后案例。原有 `/` 研究工作区可继续发起开放研究，原生结果也可通过 CLI 和 API 获取。

- [启动无需凭据的 Fieldwork 回放](docs/operations/fieldwork-local.md#start-the-credential-free-replay)
- [使用已安装的 MKE 和本地模拟表走查售后案例](docs/operations/fieldwork-after-sales.md)
- [从已确认事项发起并复核补充研究](docs/operations/fieldwork-local.md#start-supplemental-public-research-from-an-action)

## 浏览 Static Demo

三个确定性入口围绕同一个合成退款自动化案例：

- **总览**（`/?showcase=overview`）：先展示推荐方案，再比较两种处理方式并列出支撑资料。
- **查看依据**（`/?showcase=evidence`）：进入页面时选中第二条关联结论及其资料，便于核对两者关系。
- **阻塞状态**（`/?showcase=blocked`）：说明政策资料访问尚未确认、本次运行没有交付报告，以及需要人工先确认的事项。页面没有报告或下载操作，也不会自动重试。

在总览和依据页面，可用 **结论与比较** 聚焦推荐方案，**查看依据** 到达当前选中资料详情，**阅读完整报告** 打开现有报告阅读器。每条结论都可以打开对应资料，并返回原结论。宽屏上报告与资料并排显示，窄屏上按页面顺序纵向排列。示例报告的六个操作屏幕收在默认折叠的技术控制台中。

![研究工作区总览](docs/assets/console-showcase/research-workspace-overview.png)

![研究 Evidence 复核](docs/assets/console-showcase/research-evidence-review.png)

![研究阻断恢复](docs/assets/console-showcase/research-blocked-recovery.png)

capture source、viewport、locale、route/state mapping、disclosure 和
SHA-256 记录在 [showcase manifest](docs/assets/console-showcase/manifest.json)。

## 运行 Static Demo

```bash
git clone https://github.com/iTao-AI/decision-research-agent.git
cd decision-research-agent/frontend
npm ci
npm run dev -- --host 127.0.0.1
```

打开 `http://127.0.0.1:5173/?showcase=overview`，或访问上面的其他展示路由。Static Demo 使用内置合成资料，不需要 API key、backend、provider 或凭据，也不会向 Decision Research Agent backend 发送请求。

## 版本发布

v0.2.2 把业务发现、分角色访谈、补件研判和机会诊断接进本地 Vision 案头。
[v0.2.2 发布说明](docs/releases/v0.2.2.md) · [最新稳定版本](https://github.com/iTao-AI/decision-research-agent/releases/latest)

[v0.2.1 发布说明](docs/releases/v0.2.1.md)记录了现场调查后的初版机会诊断。
[v0.2.0 发布说明](docs/releases/v0.2.0.md) ·
[v0.1.9 历史版本](https://github.com/iTao-AI/decision-research-agent/releases/tag/v0.1.9)

## Research Delivery Flow

1. **问题**：明确一个有界的研究问题与决策语境。
2. **计划**：固定比较维度和可审查的来源边界。
3. **工具工作**：收集来源观察，并附加 run-scoped Evidence refs。
4. **判断**：分别复核 claim、citation 和 verification。
5. **交付**：只有 service-owned gate 允许时才返回 canonical result。

## 三个工程判断

- **Service-owned facts 保持权威。** UI 只组合可读 projection；application
  database、API 和 canonical result endpoint 仍是业务状态源。见
  [`App.tsx`](frontend/src/App.tsx)、console projection tests 和
  [demo console contract](tests/unit/test_demo_console_contracts.py)。
- **Evidence、citation、verification 是不同 gate。** 被引用不等于已核验，
  UI 不把视觉状态变成 decision。见
  [`consoleProjection.ts`](frontend/src/consoleProjection.ts) 和
  [showcase contract tests](tests/unit/test_console_showcase_contracts.py)。
- **失败保持可见且不交付。** Evidence 不足、citation 无效或 tool failure
  会保持 review-required；blocked frame 不能制造 canonical result。见
  blocked fixture 与 [`App.test.tsx`](frontend/src/App.test.tsx)。

## 使用 Backend 运行

```bash
git clone https://github.com/iTao-AI/decision-research-agent.git
cd decision-research-agent
cp .env.example .env
# 启动 backend 前，编辑 .env 并配置所选 model provider。
python3.11 -m venv .venv
source .venv/bin/activate
pip install --no-deps -r constraints.txt
python api/server.py
```

```bash
curl --fail --silent http://127.0.0.1:8000/health
python tools/decision_research_agent_tool.py doctor
python tools/decision_research_agent_tool.py run \
  --query "Compare the evidence behind the proposed decision" \
  --wait \
  --result
```

最后的 `run --wait --result` 会等待运行并获取 service-owned canonical result，
不需要另行设置未定义的 `$RUN_ID`。

完整的 [Getting Started tutorial](docs/getting-started.md) 说明 readiness、故障处理和 authenticated local runtime 边界。

## Authority And Runtime

- LangChain 是 Agent Framework；DeepAgents 是 research harness；LangGraph 是
  durable workflow runtime；LangSmith 是 privacy-first diagnostics；Application
  DB 是 business authority。
- `run_id` 约束 execution 和持久化交付；`thread_id` 保持调用方兼容身份。
- Console 消费 canonical API 与 result contract，不新增 backend state、DB
  table、API path、credential、review control、verification authority、public
  online execution 或 tenant model。
- 工作台默认选择证据研究（`generic-evidence-report@1`），可编辑 1–5 个明确问题。
  通用研究可选，接受一个有界的用户自定义研究问题，最多 4096 UTF-8 bytes。
  两种模式都通过现有 API contract 消费 service-owned state。证据研究中每项最多 4096 个 Unicode 字符，第一项同时作为 query；新增、删除和编辑保留
  问题 ID，丢响应重试保留完整冻结 scope。同时读取 findings JSON 与
  canonical Markdown。当前仓库、运行时
  配置、Tool Client、Docker 默认值和 health service ID 均使用
  `decision-research-agent`。
- Live Backend 仍限于 loopback，浏览器不接收或保存 API credential。详见
  [Demo Console](docs/demo-console.md) 与 [API Contract](docs/reference/api-contract.md)。

## 可检查来源的研究发现

`generic-evidence-report@1` 已实现原生候选产出、冻结 Evidence 引用绑定、fenced
终结、JSON/Markdown HTTP 读者与 Live 结构化展示。服务端和 CLI 的默认值保持不变，
Static Demo 是独立的合成案例。未解答问题可如实保留，矛盾仍为模型报告，来源绑定不证明真实性
或语义蕴含。

```bash
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python scripts/research_evidence_delivery_proof.py check
```

[操作说明与代码导航](docs/operations/research-evidence-delivery.md) 提供四组独立声明的
合成预期、真实 graph/file/stream/DB/HTTP 无 provider 证明、临时 fixture API 和单独
付费验证前置条件。[原生证明](docs/evidence/research-evidence-delivery-v1.md) 不声称
provider 质量或浏览器观察；历史发布与证据继续保留各自范围。

## Engineering Depth

实现将 interface clients 与应用拥有的 ResearchRun、EvidenceLedger、review、
verification、publication 和 result authority 分离。终态使用 fenced
finalization；release evidence 由显式 tests、proof scripts、benchmark reports
和 feature-flag limits 约束。

术语契约：

- LangChain = Agent Framework
- DeepAgents = research harness
- LangGraph = durable workflow runtime
- LangSmith = privacy-first tracing/evaluation
- Application DB = business authority

## 架构

[Architecture Deep Dive](docs/architecture.md) 映射 Interfaces、Application
Services、Domain Authority、Framework Runtime、Verification 和 local
deployment boundary。[Demo Console Design](DESIGN.md) 记录 presentation 与
non-authority 边界。

## 评估与发布

评估在仓库声明的范围内保持 provider-free；每个 benchmark 和 release record
保留自己的 evidence boundary。请先看
[evaluation references](docs/reference/agent-evaluation-regression-gate.md)、
[evidence index](docs/evidence/README.md)、当前已发布的
[v0.1.9 Release Notes](docs/releases/v0.1.9.md) 和不可变的历史 stable
[v0.1.8 release notes](docs/releases/v0.1.8.md)；showcase 不改写历史 release record。

## 验证

本次 surface 的 proportional local checks：

```bash
python -m pytest tests/unit/test_console_showcase_contracts.py \
  tests/unit/test_demo_console_contracts.py -q
cd frontend && npm run test && npm run lint && npm run build
cd .. && python scripts/console_showcase_contracts.py check --root . --allow-historical
```

显式 `--allow-historical` 按可达的历史 source commit/tree、独立发现的
输入路径与 fingerprint，以及精确 PNG 元数据/字节核对保留的 Static Demo 截图。
当前 structured reader 变更对应 `current_capture_inputs_match: false`；历史来源
验证不证明当前 Static Demo 渲染一致。不带该参数仍要求当前输入路径与 fingerprint
匹配，发生漂移后需要真实的新采集/manifest 才能证明当前渲染一致。历史来源不可达
时，该参数也不免除当前输入要求。[单独的 Live reader 记录](docs/evidence/research-evidence-delivery-reader-v1.md)
保存当前 native fixture 浏览器观察。

完整 CI proof inventory 仍见下方详细章节与 [CI workflow](.github/workflows/ci.yml)。

## 能力详情

- 使用 canonical `run_id` 执行研究任务。
- 在应用数据库中持久化 ResearchRun、EvidenceLedger、review、verification、publication 和 canonical result 状态。
- 通过可选的 durable `Idempotency-Key` 支持丢失响应后的 run identity reconciliation，并在 Agent invocation 前恢复单节点已提交工作；不声称 exactly-once execution。
- 通过增量的 [run status contract](docs/reference/api-contract.md) 为失败 run
  暴露有界 durable `failure_cause`；非失败 run 返回 `null`，历史失败返回
  `not_observed`。
- 通过 `GET /api/runs/{run_id}/result` 暴露有界交付 artifact。
- 以 Talent Hiring Signal 作为首个已验证 benchmark profile。
- 通过显式 feature flag 提供受控 durable review 和 evidence verification workflow。

本仓库发布 backend、API、CLI、测试、文档、运维脚本和基于 React 的研究运行演示控制台（Agent Research Operations Console）。控制台可以创建 ResearchRun、观察生命周期并获取 canonical result，同时展示 EvidenceLedger、review、verification 和 authority 边界。它保留静态 fallback，不新增后端状态，也不成为业务事实源。

## 工程深度详情

- 服务将 interface clients 与应用拥有的 ResearchRun、EvidenceLedger、review、
  verification、publication 和 result authority 分离。
- `run_id` 约束 execution、persistence、telemetry、artifacts 和最终交付；
  `thread_id` 保留为调用方会话兼容标识。
- 终态 run 通过 fenced finalization 收口，避免 completion、timeout、
  cancellation 或 stale writer 覆盖已冻结 Evidence。
- Web、CLI、REST 和 demo console 均消费同一套 canonical API 与 result
  contract，不维护并行业务逻辑。
- LangGraph 和 LangSmith 分别保留在 framework/runtime 与 diagnostics 层；
  application database 是 business ledger。
- Release evidence 由显式验证脚本、文档契约、benchmark 报告和 feature-flag
  边界约束。

## 架构参考

```mermaid
flowchart TB
    subgraph Interfaces["Interfaces"]
        CLI["Tool Client CLI"]
        REST["REST / WebSocket API"]
        Console["Agent Research Operations Console"]
    end

    subgraph Services["Application Services"]
        API["FastAPI boundary"]
        Execution["ResearchExecutionService"]
        Result["RunResultService"]
    end

    subgraph Domain["Domain Authority"]
        Runs[("ResearchRun")]
        Evidence[("EvidenceLedger")]
        Brief["DecisionBrief / canonical result"]
    end

    subgraph Runtime["Framework Runtime"]
        DeepAgents["DeepAgents harness"]
        LangChain["LangChain agent framework"]
        LangGraph["LangGraph workflow runtime"]
        Tools["Approved tools and profile adapters"]
    end

    subgraph Verification["Verification"]
        Tests["Contract / unit / integration tests"]
        Gates["Benchmarks and release proof scripts"]
        LangSmith["LangSmith diagnostics only"]
    end

    subgraph Deployment["Deployment Boundary"]
        Local["Loopback local service"]
        Flags["Default-disabled controlled features"]
        PublicDemo["Static showcase captures"]
    end

    CLI --> API
    REST --> API
    Console --> API
    API --> Execution
    Execution --> Result
    Execution --> Runs
    Execution --> Evidence
    Result --> Brief
    Execution --> DeepAgents
    DeepAgents --> LangChain
    LangChain --> LangGraph
    DeepAgents --> Tools
    Tests --> API
    Gates --> Domain
    LangSmith -. diagnostic correlation .-> Execution
    Local --> API
    Flags --> Execution
    PublicDemo -. contract demo .-> Console
```

服务端持久化状态是业务事实源。LangSmith 用于诊断，不替代 ResearchRun 或 EvidenceLedger。

- [Architecture Deep Dive](docs/architecture.md)
- [Demo Console](docs/demo-console.md)
- [公开项目展示](https://itao-ai.github.io/my-website/#/projects/decision-research-agent)

外部项目展示页提供精选截图及源码、release 链接；交互体验请运行上文的本地
Static Demo。展示资产不代表 live provider research recordings、公开生产服务或
在线多用户部署证明。

## 运行时快速开始详情

先 clone 仓库、创建本地 `.env`、按 constraints 安装依赖、启动后端，再做
healthcheck、doctor、创建 run 并读取 canonical result。

```bash
git clone https://github.com/iTao-AI/decision-research-agent.git
cd decision-research-agent
cp .env.example .env
# 启动 backend 前，编辑 .env 并配置所选 model provider。
python3.11 -m venv .venv
source .venv/bin/activate
pip install --no-deps -r constraints.txt
python api/server.py
```

健康检查：

```bash
curl --fail --silent http://127.0.0.1:8000/health
```

预期响应：

```json
{"status":"ok","service":"decision-research-agent"}
```

后续 Tool Client readiness、run 创建、result 获取和故障处理见完整的
[Getting Started tutorial](docs/getting-started.md)。
需要使用显式 API/MySQL 值、loopback-only host publication、health-gated
startup 和保留 volume 的 rollback 启动 authenticated container 时，请遵循
[Secure Local Runtime Operations](docs/operations/secure-local-runtime.md)。

## Demo Console

Static Demo 的运行方式见上文。Live Backend 和 service-contract 细节请阅读
[Demo Console Guide](docs/demo-console.md)。当前 console 不接收或保存 API 凭据。

Live Backend 只渲染真实的 service-owned state，来源仅限 run status 与
canonical result contracts。输入框的 draft 和临时 create intent 只存在于当前
browser session；问题会按输入原样发送，不会被 trim、normalize、翻译或暗中改写。
create response 不明确时，reconciliation 重用 same key 和 byte-equivalent request，
并保留 exact submitted question。保留的已知 `run_id` 可以在页面刷新后重新输入，
点击「按编号打开研究」可按编号查看。也可以复制报告链接，在新标签打开同一份报告。
两种方式都经过 health 检查后才允许 GET-only observation，编号遵循
精确格式 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`。浏览器只保存本地回环服务地址，
刷新页面会清除待确认的 create intent。获得运行编号后，observation resume 仅使用 GET。
Console 不拥有 review、verification、publication
或 delivery authority。

## Tool Client

```bash
python tools/decision_research_agent_tool.py healthcheck
python tools/decision_research_agent_tool.py doctor

python tools/decision_research_agent_tool.py run \
  --query "Research question" \
  --thread-id "demo-thread" \
  --wait

python tools/decision_research_agent_tool.py run \
  --query "Compare the evidence behind the proposed decision" \
  --wait \
  --result

python tools/decision_research_agent_tool.py run \
  --profile generic-strict-citation \
  --query "Research question" \
  --wait \
  --result

python tools/decision_research_agent_tool.py result \
  --run-id "$RUN_ID"
```

当 backend 已经运行时，`--wait --result` 是最短本地 golden path：它创建
run、使用有界客户端 deadline 等待完成，并只输出 canonical result payload。
如果 run 需要受控 review，Tool Client 会返回结构化 recovery error，而不是绕过
review gate。

配置项：

```dotenv
DECISION_RESEARCH_AGENT_URL=http://127.0.0.1:8000
DECISION_RESEARCH_AGENT_API_KEY=
DECISION_RESEARCH_AGENT_TIMEOUT_SECONDS=10
DECISION_RESEARCH_AGENT_DB_PATH=data/decision_research_agent.db
DECISION_RESEARCH_AGENT_CHECKPOINT_DB_PATH=data/review_checkpoints.db
```

## 核心 API

- `GET /health`
- `POST /api/runs`
- `GET /api/runs/{run_id}`
- `GET /api/runs/{run_id}/result`
- `GET /api/telemetry/runs/{run_id}`
- `GET /api/token-usage/runs/{run_id}`
- `WebSocket /ws/runs/{run_id}`

受控 review 与 evidence verification endpoints 见 [API Contract](docs/reference/api-contract.md)。

## 受控功能

Durable review 默认关闭：

```dotenv
DECISION_RESEARCH_AGENT_ENABLE_DURABLE_HITL=false
```

Evidence verification 默认关闭：

```dotenv
DECISION_RESEARCH_AGENT_ENABLE_EVIDENCE_VERIFICATION=false
```

除非后续 rollout 扩展部署模型，否则这两个功能仅支持文档中定义的单节点 SQLite 边界。

## 验证详情

以下命令仅为选定的本地验证子集，并非完整的 required CI proof 清单：

```bash
PYTHON_DOTENV_DISABLED=1 python scripts/agent_evaluation_gate.py check
PYTHON_DOTENV_DISABLED=1 python scripts/agent_evaluation_v2_gate.py check
PYTHON_DOTENV_DISABLED=1 python scripts/evidence_gated_loop_gate.py check
PYTHON_DOTENV_DISABLED=1 python scripts/run_failure_cause_proof.py check
PYTHON_DOTENV_DISABLED=1 python scripts/secure_local_runtime_proof.py check
PYTHON_DOTENV_DISABLED=1 python scripts/bounded_live_producer_proof.py check
PYTHON_DOTENV_DISABLED=1 python scripts/run_execution_recovery_proof.py check
python -m pytest -q
python scripts/check_canonical_identity.py --root .
python tools/decision_research_agent_tool.py doctor
```

### Required CI proof 清单

- Agent evaluation regression gate：`python scripts/agent_evaluation_gate.py check`
- Agent evaluation sensitivity gate v2：`python scripts/agent_evaluation_v2_gate.py check`
- Evidence-Gated Loop Kernel：`python scripts/evidence_gated_loop_gate.py check`
- Run creation idempotency proof：`python scripts/run_creation_idempotency_proof.py check`
- Run dispatch reconciliation proof：`python scripts/run_dispatch_reconciliation_proof.py check`
- Run failure cause proof：`python scripts/run_failure_cause_proof.py check`
- Secure local runtime proof：`python scripts/secure_local_runtime_proof.py check`
- Bounded live producer contract check：`python scripts/bounded_live_producer_proof.py check`
- Crash-safe execution recovery proof：`python scripts/run_execution_recovery_proof.py check`

required pytest 覆盖 downstream fixture/CLI behavior；该行为没有独立的
top-level workflow step。当前 required-gate authority 是
[`.github/workflows/ci.yml`](.github/workflows/ci.yml)。

Agent evaluation sensitivity v2: three pairs use independent healthy
persistence replays followed by post-traversal synthetic evaluator-input
controls. This provider-free evidence is not a runtime incident, not a
model-quality result, and not failure capture.

Bounded live producer 的 `check` 不使用 provider，也不启动 Docker。其需要
单独授权的 `observe-live` 命令不会被 tests 或 CI 调用。仓库保留了一次已审查的
[bounded DeepSeek producer 历史记录](docs/evidence/bounded-live-producer-v1.md)：
terminal `completed / not_required / ready`、result `supported / accept_draft`、
59 条 Evidence、`docs.python.org` 与 `peps.python.org` 均有 cited source，
cost/search cost 为 `not_observed`。它不是 required CI 或 current release
baseline，也不证明 source truth、research/provider quality、downstream
business acceptance、provider billing、exactly-once、production readiness
或 SLA。

## 文档

- [Documentation Index](docs/README.md)
- [Architecture Deep Dive](docs/architecture.md)
- [Demo Console Design](DESIGN.md)
- [Demo Console Guide](docs/demo-console.md)
- [公开项目展示](https://itao-ai.github.io/my-website/#/projects/decision-research-agent)
- [Getting Started](docs/getting-started.md)
- [Contributing](CONTRIBUTING.md)
- [Agent Integration](docs/AGENT_INTEGRATION.md)
- [API Contract](docs/reference/api-contract.md)
- [Strict Citation Profile](docs/reference/strict-citation-profile.md)
- [Data Models](docs/reference/data-models.md)
- [Agent Evaluation Regression Gate](docs/reference/agent-evaluation-regression-gate.md)
- [Agent Evaluation Sensitivity Gate v2](docs/reference/agent-evaluation-sensitivity-gate.md)
- [Bounded Live Producer Evaluation](docs/reference/bounded-live-producer-evaluation.md)
- [Durable Run Failure Cause Proof](docs/evidence/run-failure-cause-v1.md)
- [Secure Local Runtime v1 Proof](docs/evidence/secure-local-runtime-v1.md)
- [Secure Local Runtime Operations](docs/operations/secure-local-runtime.md)
- [Talent Hiring Signal Benchmark v1](benchmarks/talent-hiring-signal-v1/README.md)
- [v0.2.1 Release Notes](docs/releases/v0.2.1.md)
- [v0.2.0 Release Notes](docs/releases/v0.2.0.md)
- [v0.1.9 Release Notes](docs/releases/v0.1.9.md)
- [v0.1.8 Release Notes](docs/releases/v0.1.8.md)
- [v0.1.7 Release Notes](docs/releases/v0.1.7.md)
- [v0.1.6 Release Notes](docs/releases/v0.1.6.md)
- [v0.1.5 Release Notes](docs/releases/v0.1.5.md)
- [v0.1.4 Release Notes](docs/releases/v0.1.4.md)
- [v0.1.3 Release Notes](docs/releases/v0.1.3.md)
- [v0.1.2 Release Notes](docs/releases/v0.1.2.md)
- [v0.1.1 Release Notes](docs/releases/v0.1.1.md)
- [v0.1.0 Release Notes](docs/releases/v0.1.0.md)
- [Controlled Review Workflow](docs/operations/controlled-review-workflow.md)
- [Evidence Verification Workflow](docs/operations/evidence-verification-workflow.md)

## 已知边界

- Durable failure cause 仅以增量 status projection 暴露。Canonical result
  endpoint、`409 run_failed` envelope 与冻结的
  `dra.downstream-consumer.v1` fixture 保持不变；该有界证明不构成 provider
  diagnosis、billing record 或 exactly-once execution 声明。
- Bounded live producer harness 的 required gate 只证明确定性 contracts 与一次
  provider-free Docker lifecycle；单独审查的历史 observation 记录一次有界
  provider execution，但不升级为 required CI/release authority、provider 或
  research quality、research truth、billing、downstream acceptance、hosted
  deployment 或 SLA。
- Source launcher 仅在 direct-loopback 边界支持 credential-free 访问。
  Compose 要求认证，只把 backend/MySQL 发布到 `127.0.0.1`，并使用 required
  secrets，同时分离 MySQL server、一次性 SELECT-only principal bootstrap 与
  backend credential authority。Backend 启动时校验 exact grants；custom query
  最多返回 100 rows、65,536 bytes，statement limit 可配置为 100–30,000 ms
  （默认 5,000 ms）。Compose 继续使用 health declarations、warning-level logging、capability drop 与
  `no-new-privileges`。为兼容现有 volume，image 仍保留 root UID。
  Deterministic proof、required Docker lane 与后续 tag-archive smoke 是三层
  独立 local evidence；均不构成 TLS、identity/RBAC、hosted deployment、
  non-root operation 或 provider/research quality 声明。
- v0.1.3 dispatch contract 增加 Agent invocation 前由应用拥有的
  `run_dispatches_v1` reconciliation。历史 v0.1.2 identity proof 保持不变，
  其自身不证明 crash-before-schedule recovery；新的 dispatch proof 完成该
  有界证明。两者都不声称 exactly-once execution、running recovery、
  provider/tool side-effect exactly-once、multi-instance high availability
  或 live-provider result。
- v0.1.1 release surface 在既有 backend-and-CLI service 之外增加独立构建的
  Agent Research Operations Console 与确定性 contract gates；它不改变 runtime
  API、schema 或 database migration 要求。
- 普通首页的研究工作台可在 loopback backend 创建 ResearchRun，静态案例保留独立 showcase 路由。
- UI 交付必须消费 canonical API 与 result contract，不能重新引入并行 runtime。
- Canonical 研究结果通过 result endpoint 返回 Markdown artifact；可选
  `generic-evidence-report@1` 通过独立 findings endpoint 提供应用拥有的 JSON
  与冻结来源片段。来源绑定不证明真实性、语义蕴含或 Evidence 已核验。
- Durable review 与 evidence verification 是受控 feature-flag workflow，不是公开多用户生产功能。
- Evidence verification 记录人工决策和确定性 snapshot；不自动检索来源，也不使用 LLM 做证据核验。
- 已完成的实施历史保留在 Git 中；当前公开中性的项目计划保留在受控的
  Superpowers workspace 中。

### Evidence-Gated Loop Kernel

Evidence-Gated Loop Kernel v1 固化了三个已审查的失败或验证谱系，以固定、
provider-free 的保留集与安全检查复核候选，并把在线应用状态与离线变更决策分开。
它显式记录已审查验证状态、接受、拒绝、需要更多证据、不修改、发布保持 hold 与
有证据绑定的回滚建议。当前固定 profile 复核仓库保留状态，不 checkout 任意历史
候选，也不从当前 profile 失败自动推断人工 verdict。公开 schema 为
`dra.evidence-gated-loop-registry.v1`、`dra.evolution-case.v1` 和
`dra.evidence-gated-loop-report.v1`。
v0.1.6 selector 只验证不可变的 v0.1.6 release record，不执行历史 release 行为。
不可变的 v0.1.6 release 不包含该 kernel；v0.1.7 release
preparation 通过后续独立人工审查纳入它，canonical episode 的 hold 决策仍是历史证据。

```bash
PYTHON_DOTENV_DISABLED=1 python scripts/evidence_gated_loop_gate.py check
```

固定 profile 运行期间不会输出中间进度。它们共享
420 秒 aggregate profile deadline；该时限不包含冷启动环境准备或依赖安装，
也不是端到端 TTHW claim。
成功时 stdout 恰好为：

```json
{"match":true,"record_status":"valid","status":"valid"}
```

详情见 [Evidence-Gated Loop Kernel](docs/reference/evidence-gated-loop-kernel.md)
及其 [canonical JSON](docs/evidence/evidence-gated-loop-kernel-v1.json)。
这项 provider-free contract proof 不是运行时自修改，也不证明 live-provider
strict success 或生产可靠性。v0.1.7 release preparation 记录后续独立人工审查的
repository release decision，canonical episode 的 hold 决策仍是历史证据。

### Crash-safe startup convergence

v0.1.7 release preparation 纳入 process-lifetime DB-scoped exclusive writer
gate、application-owned `running` 状态的 startup-only convergence，以及显式、
认证、one-hop replacement。原 source 会成为 immutable failed；replacement
创建 new run, not resume。它没有 automatic retry、checkpoint replay、
heartbeat scanner、外部 side effect exactly-once、production HA 或
live-provider 成功 claim。

```bash
PYTHON_DOTENV_DISABLED=1 python \
  scripts/run_execution_recovery_proof.py check
```

该 provider-free real-process proof 覆盖 execution/finalization `SIGKILL`、
stale-owner fencing、keyed replay、migration restore 与 old-source rollback
verification。implementation phase 保留 release hold；v0.1.7 是后续独立人工
审查的 repository release decision；本 README 本身不证明 tag 或 GitHub Release
已发布。操作边界见 [runbook](docs/operations/run-execution-recovery.md)。

## License

MIT. See [LICENSE](./LICENSE).
