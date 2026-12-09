# AI Vision Observability And Diagnostics Boundaries

## Status

Accepted (Rev 6) · **Revision 8 Incremental Update** (synced with
`main@ea8b340`; Rev 6 formally approved by Tao and Aya on 2026-12-09; Rev 8
refines enqueue-vs-export shutdown draining, unchanged business shutdown
semantics, standalone pre-start config preflight separation from running-server
`doctor`, optional-SDK test-collection safety, and shared session authorization
boundaries pending Coco & Aya targeted review; runtime implementation has
**not** started and awaits explicit authorization from Tao). Current runtime behavior
remains governed by
[Framework And Runtime Boundaries](framework-runtime-boundaries.md),
[Fieldwork local authority and evidence](fieldwork-local-authority.md), and
[Privacy-Safe Observation Contract](../reference/observation-contract.md).

## Decision

Decision Research Agent may integrate **Ant AI Vision** as an optional,
self-hosted runtime observability and post-hoc diagnostics backend for
ordinary Research runs under a **Scoped Diagnostic Ladder** (`privacy`-only
single-exit server mode in Phase 1 & Phase 2 Track 2A; per-run ephemeral
`public_only=True` local diagnostic experiments in Phase 2 Track 2B; and
hard-isolated `0`-export surfaces), while keeping all business authority,
closed local telemetry, Fieldwork privacy isolation, dedicated Public Research
isolation, and deterministic release gates strictly unchanged.

### 1. Authority Non-Transfer

- AI Vision traces, spans, model-pricing estimates, and AgentLens
  `DiagnosisRecord` / Quality Board verdicts are **diagnostic signals only**.
- `ResearchRun`, `EvidenceLedger`, canonical artifacts, review decisions,
  verification records, failure-cause codes, and delivery readiness remain
  exclusively application-owned in the DRA database.

### 2. Startup Validation, HTTP Transport Closure, & Process-Exit Shutdown Budget

- Leaving `DRA_TRACING_BACKEND` unset preserves existing `LANGSMITH_*` /
  `LANGCHAIN_*` tracing switches and keeps AI Vision disabled.
- Explicitly selecting `DRA_TRACING_BACKEND=aivision` must **fail fast at
  startup** with a structured 4-element Agent-Ready diagnostic (`code`,
  `offending_vars` names only—**0 secret values**, `why`, `fix`) if:
  - `langfuse` is absent, credentials are missing, or `LANGFUSE_BASE_URL` is
    omitted/invalid (preventing accidental cloud fallback);
  - any active LangSmith/LangChain tracing alias is enabled
    (`LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING`,
    `LANGCHAIN_TRACING_V2`, `LANGSMITH_OTEL_ENABLED`);
  - conflicting OTel HTTP exporter environment variables are set
    (`OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_EXPORTER_OTLP_TRACES_HEADERS`,
    `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`);
  - any collection mode other than `privacy` is requested on the ordinary
    server.
- **Fixed HTTP transport**: Because a default `requests.Session` honors
  `NETRC` (replacing Basic auth) and `HTTP_PROXY`/`HTTPS_PROXY` (redirecting
  requests), `OTLPSpanExporter` must be constructed with an explicit
  `requests.Session()` having **`trust_env=False`**, locking destination,
  explicit Basic credentials, and fixed protocol headers strictly to the
  configured endpoint.
- When `aivision` is active, segment execution wraps in
  `langsmith.tracing_context(enabled=False)` to block inherited ambient
  LangSmith contexts (such as `tracing_v2_enabled`).
- Once startup configuration passes, runtime telemetry is strictly
  **fail-open**: sanitization errors drop the affected payload and increment a
  bounded counter without leaking raw data; collector unavailability, 401/403,
  429, 503, export timeouts, or SDK cleanup errors must never fail a
  `ResearchRun`, alter its terminal failure cause, hijack control flow (e.g.
  via `StreamClosedEarlyError`), or drop frozen Evidence.
- **Standalone pre-start config preflight vs. running-server `doctor`**:
  Pre-start observability validation must be runnable **independently before
  `api/server.py` starts**, inspecting only the target deployment environment's
  config, optional SDK availability, and env conflicts (**0 secret values**;
  exact CLI flag form left to implementation). Existing
  `tools/decision_research_agent_tool.py doctor` and `/health` remain strictly
  for **running-service checks** and must never present client-side environment
  state as running-server truth.
- **Process-exit monotonic shutdown budget (3-state sequence)**: Because
  `asyncio.to_thread` uses the default executor which blocks `asyncio.run`
  process exit until blocked worker threads finish, telemetry cleanup must
  **not** rely on the default executor. `api/server.py` `lifespan` cleanup must
  distinguish **new span enqueueing** from **sending already-queued batches**
  and preserve DRA's existing business settlement verbatim
  (`api/server.py L410-L465`): (1) **`STOP_ADMISSION`** — clear the runtime
  holder so new runs cannot attach tracers while already in-flight tracers may
  still close spans; (2) **`SETTLE_APP`** — execute existing worker/task
  settlement, conditional SQLite `writer.release()`, and exact
  exception/cancellation propagation unchanged; and (3) **`FREEZE_AND_DRAIN`**
  — inside an isolated fail-open `try/except` that never masks Step 2 business
  exceptions, **stop new span enqueueing** while keeping
  `SanitizingSpanExporter` **open to transmit already-queued batches** within
  the single monotonic deadline (`DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`,
  default `2.0s`) via dedicated daemon `client.shutdown()` (isolated provider
  `atexit` disabled/gated), dropping remaining queued batches and halting
  outbound attempts only upon deadline expiry (logged as partial trace).
  Healthy-drain acceptance must verify **actual receiver-side readback with
  `len(roots) == 1`** rather than relying solely on `force_flush()` returning
  `True`, and telemetry cleanup must never trigger
  `run_execution_shutdown_unavailable`.

### 3. Single-Exit `SanitizingSpanExporter`, Single-Root Invariant, & Scoped Diagnostic Ladder

- Ordinary Research integration reuses the optional, pinned Langfuse Python
  SDK (`langfuse==5.3.0` in a separate reproducible optional lock) wired via
  its public `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))`
  constructor parameter on an isolated `TracerProvider` held by a DRA-owned
  `AIVisionTracingRuntime` (initialized via shared `aivision_tracing_session()`
  strictly bounded to `privacy`-only ordinary Research and explicitly
  operator-authorized `public_only=True` Phase 0 / Track 2B runs—never
  weakening Tier 3 isolation—and injectable into `ResearchExecutionService` for
  tests; no process-wide auto-instrumentation, no `set_tracer_provider`, no
  callbacks bound onto shared model instances). Side-by-side `SpanProcessor` hooks are explicitly
  **rejected** because empirical testing proved the SDK's built-in exporter
  still emits un-sanitized spans.
- `ResearchExecutionService` owns trace selection and run/segment lifecycle;
  `DeepAgentsHarness.execute()` accesses any optional observer stream hook via
  `getattr(observer, "stream_scope", None)` (no-op fallback) so existing
  `ExecutionObserver` implementations remain untouched. Each segment root span
  attaches an explicit **fresh OTel `Context()`** and guarantees **exactly one
  root span per trace** (required by AI Vision's `FrameworkProjector` in
  `agentlens/src/agentlens/service/datasource/projection/projectors/framework/projector.py`
  `L51-L60`), correlated via DRA-owned `run_id + segment_id` (emitting a fixed,
  non-sensitive structured server log line with `run_id`, `segment_id`,
  `trace_id`, `profile_id`, and `collection_mode=privacy` without changing
  public `ResearchRun` API schemas, and using an opaque session alias or
  omitting caller-supplied `thread_id` labels).
- **Tier 1 (`privacy`, Phase 1 sole mode & permanent ordinary-server default)**
  enforces full HTTP transport/envelope (`trust_env=False`, fixed protocol
  headers + explicit credentials) and value-level closure in
  `SanitizingSpanExporter` before delegating a fresh `ReadableSpan` copy to
  the OTLP HTTP/protobuf exporter—preserving the exact keys verified in AI
  Vision's `observations.py` (`L17-L31`, `L165-L257`), `usage.py` (`L20-L64`,
  `L538-L650`), and `sdk_metadata.py` (`L14-L34`):
  `langfuse.observation.type`, `langfuse.observation.model.name`,
  `langfuse.observation.usage_details`, `langfuse.observation.level`,
  `langfuse.observation.completion_start_time`, `gen_ai.operation.name`,
  `gen_ai.provider.name`, `gen_ai.system`, `gen_ai.request.model`,
  `gen_ai.response.model`, `gen_ai.usage.*`, plus resource
  `telemetry.sdk.language=python`. It explicitly **strips**
  `langfuse.observation.cost_details` (`usage.py L362-L378`),
  `langfuse.observation.status_message` (`observations.py L256`), all inputs,
  outputs, tool args/results, paths, raw exception strings, `events`, `links`,
  `trace_state`, unknown `scope`/`resource` fields, `schema_url`, and media
  (`LANGFUSE_MEDIA_UPLOAD_ENABLED=false`).
- **Tier 2 (Phase 2 Track 2B — Per-Run Ephemeral Local Diagnostic Experiment,
  No Always-On Server Flag)**: Because `agent/main_agent.py` compiles ordinary
  Research with `public_only=False` (retaining MySQL and RAGFlow subagents in
  the graph) and startup flags cannot validate per-run input sensitivity or
  retention, IO-dependent diagnostics are **not** exposed as an always-on
  ordinary-server mode. Instead, Phase 2 validates them through an
  operator-triggered, per-run local diagnostic runner using
  `build_generic_harness(public_only=True)`, a fresh workspace, synthetic or
  operator-confirmed public input, an isolated loopback AI Vision instance,
  tiered selective IO (Step 2B-1 targeted tool IO for `stuck_loop` -> optional
  Step 2B-2 per-rule validation for `structured_output_contract`, intermediate
  Markdown preview, and `answer_grounding`), and verified post-run cleanup.
  Any future long-lived server IO mode requires a **separate post-experiment
  ADR**.

### 4. Strict Isolation Of Finalizer, Fieldwork, And Dedicated Public Research (Tier 3)

- `api/strict_citation_finalization.py` remains outside the harness trace
  scope; acceptance must verify **zero** AI Vision spans on the real finalizer
  path rather than relying solely on `callbacks=[]`.
- `fieldwork/diagnosis_runtime.py` keeps its existing strict isolation
  (`model.callbacks` rejection, fresh `Context()`,
  `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`)
  and is excluded from Phase 1/2 rollout.
- `agent/research_deployment.py` (`validate_public_research_environment`,
  invoked at import/startup via `agent/llm.py` **before** provider or tracer
  initialization) must evaluate switch allowlist variables
  (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) **before** the
  `LANGFUSE_*` any-non-empty prefix rule so defensive
  `LANGFUSE_TRACING_ENABLED=false` (and `none`/`off`/`disabled`) is permitted
  while `LANGFUSE_TRACING_ENABLED=true` and **any** non-empty value on
  `DRA_AIVISION_*`, remaining `LANGFUSE_*`, `AIVISION_*`, or
  `OTEL_EXPORTER_OTLP_*` prefixes (including `"false"` and loopback URLs) are
  strictly rejected. Both Fieldwork and Public Research must prove zero
  outbound OTLP requests.

### 5. Honest Usage Accounting And Diagnostic Scope Separation

- Missing provider usage or cancelled-stream usage remains `null` /
  `not_observed` in AI Vision's Native Query contract; stripping
  `langfuse.observation.cost_details` ensures SDK error-callback
  `cost_details.total=0` placeholders never masquerade as verified zero cost.
- Retroactive model pricing covers recorded LLM usage only; external search
  costs (e.g. Tavily) remain `not_observed` until independent unit, rate, and
  reconcilable call evidence exists.
- **Closed-shape tool outcomes under `privacy` (Track 2A)**: Because
  `tools/tavily_tools.py` (`L63-L69`) returns `"[tool_error ...]"` as a string
  and Agent `ToolCall` wraps it inside JSON `ToolMessage.content` (even with
  `ToolMessage.status == "success"`), `SanitizingSpanExporter` must **never**
  blindly mark non-exception tool spans `StatusCode.OK`. Phase 1 keeps
  non-exception tool spans `UNSET` (`"unknown"` per `labs_scan.py L21-L65`);
  Phase 2 Track 2A limits pre-strip extraction strictly to **known DRA tools
  and known SDK shapes** (top-level string or unpacked JSON
  `ToolMessage.content`), anchoring `"[tool_error "` at the start so normal
  search bodies quoting the phrase are never misclassified, and leaving unknown
  structures `UNSET`. Track 2A delivers **native outcomes and accurate
  `success / failure / unknown` counts** under `privacy`, treating AgentLens
  `matching_success_observed` retry-recovery verdicts (`tool_success.py L82-L87`)
  as **`unknown`** when IO is omitted (enabling recovery judgments only where
  semantics are guaranteed).
- **`common/stuck_loop` exclusion from `privacy` jobs**: Empirical testing with
  `FrameworkProjector` proved omitting IO causes `stuck_loop` to false-fire
  `BAD` (only explicit `"[REDACTED]"` triggers `privacy_redacted`). Therefore,
  `privacy`-mode AgentLens job configs must explicitly exclude `common/stuck_loop`
  and evaluate it only in Track 2B's targeted-IO local experiment.
- AgentLens never replaces DRA's deterministic CI release gates. **Run
  Forensic Brief** (full product spec, official CLI integration, static HTML
  renderer, and Ambient Watchdog—beyond an optional lightweight Phase 0 JSON
  delta prototype), Coding Agent hooks, OpenShell sandbox rules, Fieldwork
  summary spans, and MKE `TRACEPARENT` propagation remain decoupled from
  PR #199's shipping gate.

## Trade-offs

- **Closed-Shape Pre-Strip `[tool_error ` Extraction in Track 2A**: Limits
  extraction strictly to known DRA tools and recognized SDK shapes (top-level
  string / JSON `ToolMessage.content`) and keeps retry-recovery verdicts
  `unknown` under `privacy`, delivering trustworthy native outcomes and counts
  with zero payload leakage and zero false-positive risk on unknown schemas.
- **Per-Run `public_only=True` Local Experiment (Track 2B) vs. Always-On
  Server `full-local`**: Defers always-on IO collection until real AgentLens
  experiments prove concrete triage value, eliminating the risk of exposing
  MySQL/RAGFlow-wired server graphs or unauthorized user queries to full IO
  retention.

## Rejected / Deferred Alternatives

- **Side-by-side `SpanProcessor` before Langfuse SDK processor**: Rejected
  after empirical loopback testing showed un-sanitized spans still egressing.
- **Always-on server-wide `full-local` mode in ordinary `api/server.py`**:
  Deferred to a separate post-experiment ADR; ordinary server graphs retain
  MySQL/RAGFlow (`public_only=False`) and startup env flags cannot govern
  per-run input authorization, concurrent batch isolation, or retention.
- **Phase 1 manual observation-API mirror (`A0`), External Langfuse bridge,
  NVIDIA NeMo Relay, or global callback injection**: Rejected for low net-new
  value, AgentLens incompatibility, upstream bugs (`NR-001/002/003`), and
  cross-run leakage risk.

## Consequences

- Executable SDD implementation plan is tracked at
  [Implementation Plan: DRA x Ant AI Vision Observability Integration](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md).
- Phase 0 requires both the synthetic 4-trace control (retained as a reusable
  compatibility probe) and 2–3 real public research tasks validated by human
  UI and coding-agent `aiv query` readback with at least one documented
  triage action/finding before starting Phase 1.
- Phase 1 cannot close on loopback tests alone; it requires pytest
  collection-safe optional tests plus a provider-free CI job
  (`Observability Optional Contract Tests`) covering
  `requirements-observability.txt` over `constraints.txt`, at least one real
  AI Vision `v0.6.1` Native Query readback, the `trust_env=False` HTTP-envelope
  0-canary test, 3-state subprocess FastAPI exit & receiver-verified
  `len(roots) == 1` drain tests (preserving business settlement/exception
  semantics), standalone pre-start config preflight tests, and
  precedence-verified isolation proofs.

## References

- [Design Spec (Rev 8 — Targeted Contract Refinement over Rev 7): DRA x Ant AI Vision Observability And Diagnostics Integration](../superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)
- [Executable Implementation Plan](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md)
- [Observability Guide](../observability.md)
- [Privacy-Safe Observation Contract](../reference/observation-contract.md)
- [Framework And Runtime Boundaries](framework-runtime-boundaries.md)
- [Fieldwork Local Authority And Evidence](fieldwork-local-authority.md)
