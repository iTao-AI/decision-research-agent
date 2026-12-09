# AI Vision Observability And Diagnostics Boundaries

## Status

Proposed — **Revision 4** (audited and hardened against AI Vision `v0.6.1`
(`faf1080e`) source code and DRA runtime/isolation modules; pending Coco
re-review and Tao/Aya approval). Current runtime behavior remains governed by
[Framework And Runtime Boundaries](framework-runtime-boundaries.md),
[Fieldwork local authority and evidence](fieldwork-local-authority.md), and
[Privacy-Safe Observation Contract](../reference/observation-contract.md).

## Decision

Decision Research Agent may integrate **Ant AI Vision** as an optional,
self-hosted runtime observability and post-hoc diagnostics backend for
ordinary Research runs under a **Three-Tier Trust Model** (`privacy` default
in Phase 1, four-lock guarded `full-local` opt-in in Phase 2 for loopback
public-source runs only, and hard-isolated `0`-export surfaces), while keeping
all business authority, closed local telemetry, Fieldwork privacy isolation,
dedicated Public Research isolation, and deterministic release gates strictly
unchanged.

### 1. Authority Non-Transfer

- AI Vision traces, spans, model-pricing estimates, and AgentLens
  `DiagnosisRecord` / Quality Board verdicts are **diagnostic signals only**.
- `ResearchRun`, `EvidenceLedger`, canonical artifacts, review decisions,
  verification records, failure-cause codes, and delivery readiness remain
  exclusively application-owned in the DRA database.

### 2. Startup Validation vs. Runtime Fail-Open

- Leaving `DRA_TRACING_BACKEND` unset preserves existing `LANGSMITH_TRACING`
  behavior and keeps AI Vision disabled.
- Explicitly selecting `DRA_TRACING_BACKEND=aivision` must **fail fast at
  startup** with a fixed diagnostic if `langfuse` is absent, credentials are
  missing, `LANGFUSE_BASE_URL` is omitted or invalid (preventing accidental
  cloud fallback), a conflicting active LangSmith switch is enabled, or an
  unsupported collection mode is requested (Phase 1 accepts `privacy` only;
  Phase 2 `full-local` requires all four guardrails below).
- Once startup configuration passes, runtime telemetry is strictly
  **fail-open**: sanitization errors drop the affected payload and increment a
  bounded counter without leaking raw data; collector unavailability, 401/403,
  429, 503, export timeouts, or SDK cleanup errors must never fail a
  `ResearchRun`, alter its terminal failure cause, hijack control flow (e.g.
  via `StreamClosedEarlyError`), or drop frozen Evidence.
- Export queues and shutdown drains must be bounded. Inside `api/server.py`
  `lifespan` cleanup, tracer `flush()`/`shutdown()` must run in an isolated
  fail-open `try/except` block so telemetry drain failures never set
  `shutdown_exception` or trigger `run_execution_shutdown_unavailable`.

### 3. Single-Exit `SanitizingSpanExporter`, Single-Root Invariant, And Three-Tier Trust

- Ordinary Research integration reuses the optional, pinned Langfuse Python
  SDK (`langfuse==5.3.0` in a separate reproducible optional lock) wired via
  its public `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))`
  constructor parameter on an isolated `TracerProvider` held by a DRA-owned
  `AIVisionTracingRuntime` (initialized in `api/server.py` `lifespan` and
  injectable into `ResearchExecutionService` for tests; no process-wide
  auto-instrumentation, no `set_tracer_provider`, no callbacks bound onto
  shared model instances). Side-by-side `SpanProcessor` hooks are explicitly
  **rejected** because empirical testing proved the SDK's built-in exporter
  still emits un-sanitized spans.
- `ResearchExecutionService` owns trace selection and run/segment lifecycle;
  `DeepAgentsHarness.execute()` accesses any optional observer stream hook via
  `getattr(observer, "stream_scope", None)` (no-op fallback) so existing
  `ExecutionObserver` implementations remain untouched. Each segment root span
  attaches an explicit **fresh OTel `Context()`** and guarantees **exactly one
  root span per trace** (required by AI Vision's `FrameworkProjector` in
  `agentlens/src/agentlens/service/datasource/projection/projectors/framework/projector.py`
  `L51-L60`, which fails on missing or ambiguous roots), correlated via
  DRA-owned `run_id + segment_id` (using an opaque session alias or omitting
  caller-supplied `thread_id` labels).
- **Tier 1 (`privacy`, Phase 1 sole mode & permanent default)** enforces
  value-level closure in `SanitizingSpanExporter` before delegating a fresh
  `ReadableSpan` copy to the explicitly configured OTLP HTTP/protobuf
  exporter—preserving the exact keys verified in AI Vision's
  `observations.py` (`L17-L31`, `L165-L257`), `usage.py` (`L20-L64`,
  `L538-L650`), and `sdk_metadata.py` (`L14-L34`):
  `langfuse.observation.type`, `langfuse.observation.model.name`,
  `langfuse.observation.usage_details`, `langfuse.observation.level`,
  `langfuse.observation.completion_start_time`, `gen_ai.operation.name`,
  `gen_ai.provider.name`, `gen_ai.system`, `gen_ai.request.model`,
  `gen_ai.response.model`, `gen_ai.usage.*`, plus resource
  `telemetry.sdk.language=python` (for Langfuse Python v5 JSON metadata
  decoding). It explicitly **strips** `langfuse.observation.cost_details`
  (`usage.py L362-L378`, preventing SDK error-callback `cost_details.total=0`
  placeholders from entering storage), `langfuse.observation.status_message`
  (`observations.py L256`, preventing raw exception text leaks), all inputs,
  outputs, tool args/results, paths, raw exception strings, `events`, `links`,
  `trace_state`, unknown `scope`/`resource` fields, `schema_url`, and media
  (`LANGFUSE_MEDIA_UPLOAD_ENABLED=false`).
- **Tier 2 (`full-local`, Phase 2 opt-in)** permits Langfuse IO attributes
  only when **all four guardrails** pass: (1) `LANGFUSE_BASE_URL` is a strict
  literal loopback URL (`http://127.0.0.1:<port>` or `http://[::1]:<port>`, no
  DNS/hostname, no userinfo/query/fragment, no redirects, and no proxy env
  vars), (2) zero private connectors are configured (reusing
  `agent/research_deployment.py`'s `_PRIVATE_CONNECTOR_PREFIXES`: `MYSQL_*`,
  `RAGFLOW_*`, `FIELDWORK_*`, `DRA_FIELDWORK_*`, `MKE_*`, `FEISHU_*`), (3)
  execution profile is in `PUBLIC_RESEARCH_PROFILES` (`generic` or
  `generic-evidence-report` only—`talent-hiring-signal` and
  `generic-strict-citation` are excluded in code and forced to `privacy`
  projection even if `full-local` is enabled), and (4) the operator explicitly
  sets both `DRA_AIVISION_COLLECTION_MODE=full-local` and
  `DRA_AIVISION_FULL_LOCAL_ACK_PUBLIC_ONLY=true` acknowledging non-sensitive
  public inputs only.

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
  initialization) must reject non-disabled switch variables
  (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) and **any** non-empty
  AI Vision, Langfuse, or OTLP configuration variable (both HTTPS and loopback).
  Both Fieldwork and Public Research must prove zero outbound OTLP requests.

### 5. Honest Usage Accounting And Diagnostic Scope Separation

- Missing provider usage or cancelled-stream usage remains `null` /
  `not_observed` in AI Vision's Native Query contract; stripping
  `langfuse.observation.cost_details` in `SanitizingSpanExporter` ensures SDK
  error-callback `cost_details.total=0` placeholders never masquerade as
  verified zero cost, letting AI Vision compute cost strictly from its pricing
  table + normalized `usage_details`.
- Retroactive model pricing covers recorded LLM usage only; external search
  costs (e.g. Tavily) remain `not_observed` until independent unit, rate, and
  reconcilable call evidence exists.
- Structural rules that depend on unredacted tool arguments or result progress
  (`common/stuck_loop`, verified in `stuck_loop.py L58-L86`) are excluded from
  `privacy`-mode claims and reserved for `full-local` / synthetic evaluation;
  `common/tool_success` (`tool_success.py L60-L73`) and native tool-outcome
  scoring (`apps/core/views/labs_scan.py L21-L65`) require explicit
  `StatusCode.OK`/`ERROR` or structured output metadata rather than inferring
  success from `UNSET`.
- AgentLens never replaces DRA's deterministic CI release gates. Coding Agent
  hooks, OpenShell sandbox rules, Fieldwork summary spans, and MKE
  `TRACEPARENT` propagation remain decoupled from DRA's shipping gate.

## Trade-offs

- **Preserving AI Vision Parser Core Keys in `SanitizingSpanExporter`**:
  Maintaining an explicit allowlist aligned to `observations.py` / `usage.py` /
  `sdk_metadata.py` requires re-verification on AI Vision upgrades, but
  prevents sanitized spans from silently losing `GENERATION`/`TOOL`
  classification, Langfuse v5 metadata decoding, provider-keyed pricing, TTFT,
  or token metrics.
- **Four-Lock Guarded `full-local` Tier (Phase 2) vs. Synthetic-Only `full`**:
  Enforcing strict literal loopback + no-proxy + shared
  `_PRIVATE_CONNECTOR_PREFIXES` + `PUBLIC_RESEARCH_PROFILES` allowlist
  (forcing `talent-hiring-signal` and `generic-strict-citation` to `privacy`) +
  explicit public-only operator acknowledgement adds startup and run-selection
  checks in Phase 2, but unlocks AI Vision's core IO debugging and diagnostic
  value on real public-source runs without weakening candidate or private-data
  isolation.

## Rejected Alternatives

- **Side-by-side `SpanProcessor` before Langfuse SDK processor**: Rejected
  after empirical loopback testing showed un-sanitized spans still egressing.
- **Permanently exiling `full` mode to synthetic fixtures only**: Rejected
  because it surrenders Prompt/Tool IO debugging, Markdown preview, and
  `stuck_loop`/`answer_grounding` even on local loopback public-source runs.
- **Phase 1 manual observation-API mirror (`A0`), External Langfuse bridge,
  NVIDIA NeMo Relay, or global callback injection**: Rejected for low net-new
  value, AgentLens incompatibility, upstream bugs (`NR-001/002/003`), and
  cross-run leakage risk.

## Consequences

- Executable SDD implementation plan is tracked at
  [Implementation Plan: DRA x Ant AI Vision Observability Integration](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md).
- Phase 1 cannot close on loopback tests alone; it requires at least one real
  AI Vision `v0.6.1` Native Query readback proving `trace_id` -> `GENERATION`/
  `TOOL` classification -> slow/cancelled child localization alongside the
  0-canary wire test and isolation proofs.

## References

- [Candidate Design Spec (Rev 4): DRA x Ant AI Vision Observability And Diagnostics Integration](../superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)
- [Executable Implementation Plan](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md)
- [Observability Guide](../observability.md)
- [Privacy-Safe Observation Contract](../reference/observation-contract.md)
- [Framework And Runtime Boundaries](framework-runtime-boundaries.md)
- [Fieldwork Local Authority And Evidence](fieldwork-local-authority.md)
