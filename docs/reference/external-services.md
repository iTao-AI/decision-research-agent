# 外部服务清单

## 当前运行时边界

| 服务 | 用途 | 超时 | 重试与降级 |
|---|---|---|---|
| Official DeepSeek provider integration | LLM 推理 | client `timeout=120` | 默认单模型 `deepseek-flash`；provider 错误按调用方契约处理 |
| Tavily Search | 公共网络搜索 | 单次 15s，并设置有界总超时 | 3 total attempts；成功结果进入短期 cache；无备用搜索引擎 |
| RAGFlow | 可选知识库检索 | 单次 60s | 非 timeout 异常最多 3 total attempts；terminal on timeout；失败返回有界错误文本 |
| MySQL | 通用 profile 的只读数据查询 | 连接 10s，读取/查询 30s | 连接池管理；无透明写入或跨服务 fallback |

这些数值来自 `tools/retry_utils.py`、`tools/tavily_tools.py`、
`tools/ragflow_tools.py` 和 `tools/mysql_tools.py` 的当前实现。本文不声明外部
provider SLA。

## DeepSeek And OpenAI-Compatible Providers

- `deepseek-*` model identifiers use the official LangChain DeepSeek integration.
  Ordinary Research defaults to `deepseek-flash`, the current official Flash
  alias, with thinking enabled and `LLM_REASONING_EFFORT=max`.
- DeepSeek configuration prefers `DEEPSEEK_API_BASE` and
  `DEEPSEEK_API_KEY`; `OPENAI_BASE_URL` and `OPENAI_API_KEY` remain
  compatibility aliases. Non-DeepSeek identifiers retain the OpenAI-compatible
  provider path. Ordinary OpenAI-compatible Research also supports the SDK's
  `OPENAI_API_BASE` alias when `OPENAI_BASE_URL` is unset.
- `LLM_QWEN_MAX` 仅在 `LLM_MODEL` 未设置时作为兼容配置读取。官方
  `api.deepseek.com` 的旧 DeepSeek 配置归一为 `deepseek-flash`，同一个
  Flash 的别名只启用一个模型。显式第三方端点保留所配置的模型 ID。
  独立 fallback 需要显式配置，
  `deepseek-v4-pro` 作 fallback 时禁用。模型对应关系见 [DeepSeek 官方模型表](https://api-docs.deepseek.com/quick_start/pricing/)。
- `LLM_THINKING_MODE` 的 effective value 只允许 `enabled` or `disabled`。
  既有 `off`、`none`、`false` aliases 归一化为 `disabled`。兼容端点仍可按
  `deepseek-chat` 和 `deepseek-reasoner` 的旧配置分别使用固定 non-thinking
  和 thinking 模式，这两个 ID 的官方服务于 2026-07-24 15:59 UTC 退役。固定
  模式冲突或非法模式在构建模型时拒绝。每个 DeepSeek 请求显式携带
  `thinking.type`。
- DeepSeek 的 sync/async client 和 tool-binding copies 设置 client request
  `timeout=120`。显式的独立 fallback 按调用方契约处理 provider 错误。
- Thinking 模式会原样回传历史工具调用的 `reasoning_content`。官方
  `deepseek-flash` 在当前请求携带工具时，也回传历史普通助手回复的
  `reasoning_content`。当 Flash 回复明确报告零 reasoning tokens 时保留服务端
  的空值语义。协议见 [DeepSeek Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)。
- Provider protocol state is not Evidence, application state, review,
  publication, or delivery authority.
- Thinking enabled 时，`None`、`False` 与 `auto` automatic selection 均通过
  省略 `tool_choice` 表达。`none` 或 forced/specific selection 需要显式
  `tool_choice` 时，双模式模型只对该次 tool binding 使用关闭
  thinking 的模型副本；fixed-thinking `deepseek-reasoner` 则在 transport 前
  fail closed。原模型保持配置的 thinking mode。
- Provider-free tests cover the protocol adapter and real DeepAgents
  composition. This does not prove a live provider result, research quality,
  cost, or production readiness.

## Optional LangSmith Diagnostics

- Local structured logs use only `deepseek_provider_selected`,
  `deepseek_reasoning_protocol_validated`,
  `deepseek_reasoning_protocol_rejected`, and
  `model_fallback_activated`. They contain bounded provider/protocol facts,
  counts, codes, and exception class names; they never contain reasoning,
  message/tool payloads, credentials, provider response bodies, exception
  text, or tracebacks.
- LangChain and DeepAgents already support automatic LangSmith tracing.
  DeepSeek model runs carry only the allowlisted provider family, model role,
  provider protocol, and thinking-mode tags/metadata added by this change.
- Checked-in configuration keeps `LANGSMITH_TRACING=false`,
  `LANGSMITH_HIDE_INPUTS=true`, and `LANGSMITH_HIDE_OUTPUTS=true`; no key is
  committed.
- The bounded-live producer continues to require tracing disabled, hidden
  inputs/outputs, and an empty LangSmith key.
- A privacy-first remote trace smoke is a separate operator authorization.
  It is not required for provider correctness and does not own ResearchRun,
  Evidence, review, publication, or delivery truth.

## Tavily Search

- 环境变量：`TAVILY_API_KEY`。
- 每次请求超时 15s；resilience wrapper 设置覆盖重试和退避的有界总超时。
- 请求最多执行 3 total attempts。成功响应进入 300s cache，并受 run/thread
  scoped search de-duplication 约束。
- 没有备用搜索 provider；最终失败作为有界工具错误返回。

## RAGFlow

- 环境变量：`RAGFLOW_API_URL`, `RAGFLOW_API_KEY`。
- 每次检索超时 60s。TimeoutError 是 terminal on timeout，不进入下一次尝试。
- 其他异常最多执行 3 total attempts，并使用有界退避。
- 没有备用知识库 provider；最终失败返回有界错误文本。

## MySQL

- 环境变量：`MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`,
  `MYSQL_DATABASE`, `MYSQL_PORT`, `MYSQL_QUERY_TIMEOUT_MS`。
- `MYSQL_QUERY_TIMEOUT_MS` 默认 `5000`，仅接受 `100..30000`。应用注入
  `MAX_EXECUTION_TIME`，由 MySQL server 有界终止 SELECT；连接读取超时仍是
  response ceiling。
- 表浏览使用 table whitelist；custom query 只接受 one-statement SELECT/CTE，
  在连接获取前拒绝 comment、多 statement 与危险 read-side construct。
- Custom query 最多返回 100 rows，以 25-row batch 获取，serialized output
  不超过 65,536 bytes；row/byte/time truncation metadata 为稳定 contract。
- Compose 通过 one-shot bootstrap drop/recreate application account，清除
  direct grants、grant option、granted/default roles，再收敛 exact
  schema-scoped SELECT-only principal；backend 在 runtime admission 前校验
  `CURRENT_USER()` 与 `SHOW GRANTS`，成功后才创建 pool。完全未配置 MySQL
  时保持 optional runtime，partial configuration 则 startup fail closed。
  External MySQL operator 必须提供同等 exact grant。
- 该 scanner is not a general SQL parser or parameter-binding authority。模型
  生成的任意 SQL 仍应视为不可信输入；数据库 SELECT-only principal 是最终
  write protection，application scanner 是独立的 fail-closed 前置边界。

## 安全注意事项

1. 密钥只通过环境变量或本地 `.env` 注入，不提交到 Git。
2. 外部服务 URL 属于 operator 配置；部署环境应限制可达网络，避免把内部地址
   暴露给不可信配置来源。
3. Tool output 在进入 application ledger 前仍是不可信文本，必须通过既有 schema、
   Evidence reference 和持久化边界。
4. MySQL 应以数据库账户权限作为最终写保护；应用层文本校验不是 SQL parser。
