# Research 可观测性

普通 Research 可选 LangSmith 或自托管 AI Vision。AI Vision 默认关闭，默认安装无需 Langfuse。使用 AI Vision 时直接跳到[自托管配置](#ai-vision)。

## 默认策略

本项目采用隐私优先的 LangSmith Tracing 配置：

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-workspace-scoped-service-key
LANGSMITH_PROJECT=decision-research-agent-dev
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_HIDE_INPUTS=true
LANGSMITH_HIDE_OUTPUTS=true
```

该配置用于观察 Agent 调用树、节点耗时、错误、状态和元数据，但不上传研究问题、工具输入、工具输出或生成报告正文。

Terminology contract: LangSmith = privacy-first tracing/evaluation. These are
the privacy-first trace defaults for this release.

后端 Tracing 推荐使用仅授权给目标 workspace 的 **Service Key**。它代表服务身份，适合本地后端、自动运行和未来 CI；不要使用继承个人用户全部权限的 Personal Access Token 作为应用凭证。

Personal Access Token 只适合操作者本人通过 CLI 执行个人脚本、查询或管理操作。真实 `LANGSMITH_API_KEY` 只写入被 Git 忽略的 `.env` 或运行环境变量，不得写入仓库、命令参数、日志或 Agent 对话。

## 启用步骤

1. 从 `.env.example` 同步上述 LangSmith 配置到本地 `.env`。
2. 在 LangSmith Settings 创建限制到目标 workspace 的 Service Key，由操作者手动填写 `LANGSMITH_API_KEY`。
3. 启动后端并执行一次低敏感度测试任务。
4. 使用 CLI 验证项目和 Trace：

```bash
langsmith --version
langsmith project list
langsmith trace list --project decision-research-agent-dev --limit 5 --show-hierarchy
```

已有未跟踪 `.env` 不会自动修改；操作者需要显式设置
`LANGSMITH_PROJECT=decision-research-agent-dev`。

如果 `langsmith project list` 返回 `401 Unauthorized`，检查本地 API Key 是否有效。不得通过 `--api-key` 参数传递密钥。

## 完整 Trace 切换门槛

只有在隐私优先 Trace 无法定位具体模型输入输出问题，并且测试任务不包含私密数据时，才临时使用完整 Trace：

```dotenv
LANGSMITH_HIDE_INPUTS=false
LANGSMITH_HIDE_OUTPUTS=false
```

完整 Trace 使用完毕后，应恢复隐藏配置。真实企业数据、候选人数据、密钥、内部文档和未脱敏报告不得进入完整 Trace。

## 当前边界

- LangSmith 是调试与评估工具，不替代 ResearchRun、EvidenceLedger 或服务端审计记录。
- 隐藏 inputs/outputs 后，无法直接在 LangSmith 中检查 Prompt、工具参数和报告正文。
- 没有有效 `LANGSMITH_API_KEY` 时，Tracing 配置不会形成可查询的 LangSmith 项目。

项目自有 WebSocket、现有 LangGraph `stream_writer`、console 和 retained
telemetry/API 采用 [closed observation contract](reference/observation-contract.md)。
Public source: `docs/reference/observation-contract.md`.
Raw LangSmith inputs/outputs are not a fallback for missing closed telemetry.
该边界不实现 hosted tracing，也不声称第三方 SDK 或通用 process logs 具备
generic DLP、PII 或 secret-scanning 保证。

## AI Vision

### 普通 Research 快速开始

准备独立的 Python 3.11 环境和[自托管 AI Vision 实例](evidence/ai-vision-phase0.md)。在专用 Space 中创建 Langfuse Agent 项目。将项目 UUID 作为 `LANGFUSE_PUBLIC_KEY`，SpaceKey 作为 `LANGFUSE_SECRET_KEY`，由服务进程的秘密管理机制注入。使用 Web 入口，示例假设它只绑定本机 15174 端口。

在同一 shell 注入普通 Research 所需的模型、检索及服务配置。清除 LangSmith 和 LangChain 追踪开关及 OTLP 导出环境覆盖。示例关闭 dotenv，确保独立预检和启动读取相同的环境。

```sh
python -m pip install --no-deps -r constraints.txt -r requirements-observability.txt
python scripts/check_dependency_compatibility.py
export PYTHON_DOTENV_DISABLED=1
export DRA_TRACING_BACKEND=aivision
export LANGFUSE_BASE_URL=http://127.0.0.1:15174
export DRA_AIVISION_COLLECTION_MODE=privacy
export LANGFUSE_MEDIA_UPLOAD_ENABLED=false
python -m agent.aivision_config && python -m api.server
```

预检只检查当前部署进程的环境与可选 SDK，无需启动服务器，也不访问收集端。`aivision_ready` 表示本地配置可用，`aivision_disabled` 表示未启用。错误退出码为 2，JSON 的 `code` 标识原因，`offending_vars` 只列变量名，`why` 和 `fix` 说明影响和修复方式。服务在 lifespan 入口再次检查。现有 `doctor` 和 `/health` 仅检查运行中的服务，无法验证部署环境。

### 环境变量

| 变量 | 行为 |
| --- | --- |
| `DRA_TRACING_BACKEND` | 不设置或使用 `langsmith` 时沿用现有 LangSmith 开关。`none` 在普通 harness 内关闭继承的 LangSmith 追踪。`aivision` 仅启用自托管出口。 |
| `DRA_AIVISION_COLLECTION_MODE` | 默认且仅允许 `privacy`。 |
| `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS` | 正有限秒数，默认 2.0。从业务收尾完成时开始计时。 |
| `LANGFUSE_BASE_URL` | 必填。回环 HTTP 或自托管 HTTPS 的 origin，不带凭据、路径、查询参数或片段。 |
| `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY` | 必填。仅用于专用项目，禁止写入命令参数或日志。 |
| `LANGFUSE_MEDIA_UPLOAD_ENABLED` | 关闭媒体上传。不可启用 SDK 调试日志。 |

AI Vision 与 `LANGSMITH_TRACING`、`LANGSMITH_TRACING_V2`、`LANGCHAIN_TRACING`、`LANGCHAIN_TRACING_V2`、`LANGCHAIN_HANDLER` 及 `LANGSMITH_OTEL_ENABLED` 互斥。建议直接取消设置，旧版回调管理器会将 `off` 视为开启。清除 `OTEL_EXPORTER_OTLP_*` 的地址、标头及证书覆盖，保留 SDK 默认的 2048 项队列。启用后直接在服务生命周期之外调用 `run_deep_agent` 会告警一次并跳过导出。

### 按轨迹排障

仅采集 `generic`、`generic-strict-citation` 的 harness 段、`generic-evidence-report` 和 `talent-hiring-signal`。从 `agent.aivision_tracing` 的 INFO 级 `segment_start` 记录取得 `trace_id`。在 AI Vision 查看 `dra.research_segment`，用根元数据中的 `run_id`、`segment_id`、`profile_id` 和 `collection_mode` 核对。无正式运行标识的旧入口使用本次生成的标识。列表可能同名。v0.6.1 对比页展示汇总，打开两侧完整轨迹定位慢工具或取消节点，再用 [Native Query 和 CLI](evidence/ai-vision-phase0.md) 核对。

隐私模式有意留空正文预览。单一出口仅保留受限名称、调用树、计时、模型、已观测用量和状态。禁止导出问题、正文、工具参数或结果、异常原文、调用方 `thread_id` 和本地路径。取消时查看 `ERROR`、`stream_cancelled=true` 和 `stream_complete=false`。缺失用量保持未知。严格引用最终处理、Fieldwork 诊断和专用 Public Research 进程均禁止导出。

停机先关闭新追踪，再等待业务任务并按原规则释放写锁，最后冻结入队并限时排空。遇到 `partial_trace` 时按运行标识和未确认数量排查收集端，避免从残缺树判断研究结果。ResearchRun 和 EvidenceLedger 仍由应用数据库管理。[本机验证与限制](evidence/ai-vision-research.md)记录了接收端和平台回读的不同范围。

### 核对用量与工具状态

先按[兼容探针](evidence/ai-vision-phase0.md)配置本机 CLI 路径和三项只用于该测试 Space 的环境变量。以下命令逐条限定时间和轨迹过滤条件，用 `trace get` 与 `trace metrics` 交叉检查。

```sh
python scripts/aivision_metrics.py --aiv "$AIV" --port 15174 "$TRACE_ID"
```

- 同时看 `coverage.knownUsageCalls`、`billableCalls` 和总用量。`knownTokens` 仅累加已知用量，零可能表示尚无观测。模型费率估算只对有记录的调用有效。Tavily 费用为 `not_observed`。
- 仅对已知工具的确定输出标记成功。工具抛错或返回以 `[tool_error ` 开头的受支持结果会标记失败。格式未知、截断或达到 64 KiB 的结果保持未知。判别发生在净化前，正文不出站。
- 在隔离合成项目中按[计价和 Job 验证记录](evidence/ai-vision-research.md#privacy-calibration)选取精确轨迹，使用 `common/total_latency` 和工具计数。隐私轨迹缺少参数，无法判断重试是否恢复。禁止在普通隐私 Job 启用 `common/stuck_loop`。

- 架构决策：[AI Vision Observability And Diagnostics Boundaries](decisions/ai-vision-observability-boundaries.md)（Accepted · Rev 8）
- 设计规格：[DRA x Ant AI Vision Observability And Diagnostics Integration](superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)（Approved · Rev 8）
- 实施计划：[Implementation Plan: DRA x Ant AI Vision Observability Integration](superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md)（Approved SDD Plan · Rev 8）
