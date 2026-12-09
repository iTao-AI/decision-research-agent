# DRA x Ant AI Vision Observability And Diagnostics Integration

## Status

Candidate design — **Revision 4** (audited and hardened against AI Vision
`v0.6.1` (`faf1080e`) backend/AgentLens source code and DRA runtime/isolation
modules; pending Coco re-review and Tao/Aya approval). This specification
proposes an opt-in, self-hosted observability and diagnostics integration with
Ant AI Vision (`v0.6.1`, Apache 2.0). It does **not** claim that AI Vision
integration is currently implemented, released, or present in `v0.2.2`. No
runtime code, dependency lock, or hosted release is modified in this design PR.

## 1. Goal, Incremental Value, And Non-Goals

DRA already owns three bounded observability mechanisms:

1. **Closed local observation contract** (`docs/reference/observation-contract.md`):
   process-local `dra.monitor-event.v1` and `dra.telemetry-record.v1` (FIFO 500
   records per execution, lost on restart, intentionally flat and stripped of
   raw arguments, results, prompts, and exceptions).
2. **In-process token collector** (`agent/token_tracking.py`):
   coarse thread-level totals in memory; historical live observations
   (`docs/evidence/bounded-live-producer-v1.md`) still record
   `cost and search cost remain not_observed`.
3. **Privacy-first hosted LangSmith tracing** (`docs/observability.md`):
   requires `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` by
   default because traces leave the host to a third-party SaaS endpoint.

### Why Self-Hosted AI Vision Must Deliver Beyond a Timing Waterfall

Merely forwarding DRA's already-owned `observation_contract` fields (Option A0)
duplicates flat metadata without subgraph or per-call LLM visibility. Conversely,
permanently restricting AI Vision to stripped `privacy` mode while exiling
`full` mode to synthetic fixtures alone would discard most of AI Vision's
differentiating value (Prompt/Tool IO debugging, Markdown report preview,
`stuck_loop`, `structured_output_contract`, and `answer_grounding`) even when
AI Vision is self-hosted on the operator's own loopback machine alongside DRA's
local SQLite database.

This design therefore adopts a **Three-Tier Trust Model** for ordinary Research:

1. **Tier 1 — `privacy` (Phase 1 Sole Mode & Permanent Default, Safe Anywhere)**:
   Single-exit `SanitizingSpanExporter` preserving the exact attributes AI
   Vision's parser requires for subgraph waterfalls, cancellation cut-offs,
   per-call LLM usage/TTFT/cost, and two-run timing/usage diffs—with **0**
   prompt, tool body, path, or raw exception leakage. Safe even for shared
   team AI Vision or runs connected to internal MySQL/RAGFlow.
2. **Tier 2 — `full-local` (Phase 2 Explicit Opt-In, Four-Lock Guardrail)**:
   Phase 1 ships strictly `privacy`-only. Phase 2 unlocks `full-local` **only**
   when **all four guardrails** pass:
   - (a) `LANGFUSE_BASE_URL` is a **strict literal loopback URL**
     (`http://127.0.0.1:<port>` or `http://[::1]:<port>`—no hostname/DNS
     resolution such as `localhost`, no userinfo/query/fragment, no HTTP
     redirects, and no `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` proxy overrides,
     matching `agent/research_deployment.py`'s `_explicit_model_endpoint` and
     `_PROXY_SETTINGS` discipline),
   - (b) zero private connectors are configured in the process, reusing DRA's
     shared `_PRIVATE_CONNECTOR_PREFIXES` (`MYSQL_*`, `RAGFLOW_*`,
     `FIELDWORK_*`, `DRA_FIELDWORK_*`, `MKE_*`, `FEISHU_*`),
   - (c) the execution profile is in `PUBLIC_RESEARCH_PROFILES` (`generic` or
     `generic-evidence-report` only—`talent-hiring-signal` carries candidate
     data and `generic-strict-citation` carries strict-citation finalization,
     so both are excluded in code and forced to `privacy` projection even when
     `full-local` is enabled), and
   - (d) the operator explicitly sets both
     `DRA_AIVISION_COLLECTION_MODE=full-local` and
     `DRA_AIVISION_FULL_LOCAL_ACK_PUBLIC_ONLY=true` acknowledging that
     user-typed queries contain non-sensitive public topics only.
   Unlocks real Prompt/Tool IO inspection, Markdown report preview,
   `stuck_loop`, `structured_output_contract`, and `answer_grounding` on real
   public-source runs without weakening candidate or private-data isolation.
3. **Tier 3 — Hard-Isolated (0 Export Always)**:
   `fieldwork/diagnosis_runtime.py`, `api/strict_citation_finalization.py`, and
   dedicated `agent/research_deployment.py` always emit **0** spans / **0**
   outbound OTLP requests.

### Non-Goals

- Do **not** move `ResearchRun`, `EvidenceLedger`, canonical artifacts, review
  decisions, verification state, or failure-cause authority into AI Vision or
  Langfuse traces.
- Do **not** weaken `docs/reference/observation-contract.md` or
  `fieldwork/diagnosis_runtime.py`'s strict callback/trace isolation.
- Do **not** replace DRA's deterministic CI release gates
  (`agent-evaluation-v1/v2`, `research-evidence-delivery-v1`,
  `evidence-gated-loop-v1`) with AgentLens Quality Board scores.
- Do **not** include Fieldwork summary spans, MKE `TRACEPARENT` propagation,
  OpenShell sandbox rules, or Codex/Claude Code developer hooks in DRA's
  Phase 1 release gate.

## 2. Technology Selection And Integration Options

| Option | Mechanism | Incremental Value & Reuse | Maintenance & Risk | Decision |
| --- | --- | --- | --- | --- |
| **A1. Single-Exit `SanitizingSpanExporter` (`langfuse==5.3.0` OTLP + `StreamCancellationGuard`)** | `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))` on an isolated `TracerProvider` starting from a fresh OTel `Context()`; delegates sanitized `ReadableSpan` copies to an explicit OTLP HTTP/protobuf exporter | Reuses SDK batching & LangChain `CallbackHandler` while enforcing a **single airtight outbound choke point**; preserves AI Vision parser compatibility, subgraph waterfall, per-call latency/usage/TTFT, and cancellation cut-off | Small, well-scoped exporter projection + cancellation guard; zero parallel A0 glue or hand-rolled OTel LangChain mapper | **Converged Choice for Phase 1** |
| **A1-alt. Side-by-Side `SpanProcessor` Before SDK Processor** | Register a sanitizing `SpanProcessor` alongside Langfuse SDK's built-in processor | Keeps SDK exporter untouched | **Disproven by Coco's loopback test**: SDK's own exporter still ships the un-sanitized span containing raw cancellation canary text | **Rejected** |
| **A0. Manual Observation-API Mirror of Closed Telemetry Only** | Emit manual SDK spans containing only `observation_contract.md` fields | Lowest initial leakage surface | Duplicates existing flat telemetry without subgraph LLM waterfall or per-call usage; creates throwaway glue | **Rejected** |
| **B / C / D. Custom OTel Mapper / NeMo Relay / External Langfuse Bridge** | Hand-rolled LangChain OTel callbacks, NeMo Relay `0.9.3`, or external Langfuse `DataSource` | Alternative pipelines | High maintenance (B), upstream 503/streaming/Windows bugs `NR-001/002/003` (C), or AgentLens incompatible with external Langfuse (D) | **Rejected** |

## 3. Subsystem Responsibility And Authority Matrix

| Subsystem | Current Role | Role After Integration | Hard Boundary |
| --- | --- | --- | --- |
| **Application DB (`ResearchRun`, `EvidenceLedger`, artifacts, review)** | Sole business authority | **Unchanged** | Traces and AgentLens verdicts never alter run status, Evidence validity, or delivery readiness |
| **Closed Observation Contract (`observation_contract.py`, WS, `/api/telemetry`)** | Privacy-safe, provider-free local runtime metadata | **Unchanged** | External tracing is never a fallback for closed telemetry; raw trace inputs never enter WS/telemetry API |
| **Ordinary Research (`ResearchExecutionService`, `ExecutionObserver`, `DeepAgentsHarness`)** | Executes `generic`, `generic-strict-citation` (harness segment), `generic-evidence-report`, and `talent-hiring-signal` via classic `graph.astream(..., subgraphs=True)` (updates mode) | **Opt-in Phase 1**: service owns trace selection & segment lifecycle (consuming `AIVisionTracingRuntime`); observer injects per-run callback + `StreamCancellationGuard`; harness stays SDK-free via `getattr(observer, "stream_scope", None)` | Fail-open at runtime; isolated `TracerProvider` + fresh OTel `Context()`; **exactly 1 root span per trace**; no global auto-instrumentation; no callbacks on shared models; `ExecutionObserver` protocol signature unchanged |
| **Strict Citation Finalizer (`api/strict_citation_finalization.py`)** | Post-graph single-invocation ID placement (`callbacks=[]`) | **Tier 3 (Hard-Isolated)** | Acceptance must verify **0** AI Vision spans on the real finalizer path |
| **Fieldwork Diagnosis (`fieldwork/diagnosis_runtime.py`)** | Local single-operator workbench with explicit model-processing grants | **Tier 3 (Hard-Isolated)** | Preserve `model.callbacks` rejection, fresh `Context()`, `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`, and prove **0** outbound OTLP requests |
| **Dedicated Public Research (`agent/research_deployment.py`)** | Isolated public-method process spawned from Fieldwork | **Tier 3 (Hard-Isolated)** | Reject all AI Vision / Langfuse / OTLP env vars (loopback and HTTPS alike) **before** provider/tracer init (import-time check via `agent/llm.py`); prove **0** outbound OTLP requests |
| **Existing LangSmith (`docs/observability.md`)** | Privacy-first hosted tracing | **Retained with backward compatibility** | Unset `DRA_TRACING_BACKEND` preserves existing `LANGSMITH_TRACING` behavior; explicit `DRA_TRACING_BACKEND=aivision` enforces mutual exclusion |
| **Existing Eval Harness (`benchmarks/`, `scripts/*_gate.py`)** | Deterministic CI release gates & sensitivity controls | **Unchanged primary release authority** | AgentLens complements Eval Harness for live/staging triage, cost analysis, and post-fix regression checks |

## 4. Detailed Architecture And AI Vision Parser Contracts

### 4.1 Single-Exit `SanitizingSpanExporter` & Fresh Context Lifecycle

```text
FastAPI lifespan (api/server.py startup / shutdown)
  ├─ validate DRA_TRACING_BACKEND, explicit LANGFUSE_BASE_URL, and tier guardrails (fail fast)
  ├─ build DRA-owned AIVisionTracingRuntime (isolated TracerProvider + Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(OTLPSpanExporter(...))))
  │  and bind it into agent/aivision_tracing.py's process runtime holder (never global OTel TracerProvider)
  └─ bounded flush() + shutdown() in isolated fail-open try/except (never triggers run_execution_shutdown_unavailable)

ResearchExecutionService (constructed per run_deep_agent call; accepts optional injected tracing_runtime or reads active runtime holder, no-op if inactive)
  └─ AccumulatorExecutionObserver
       ├─ TokenTrackingCallbackHandler (existing, unchanged)
       └─ [opt-in] AIVisionSegmentTracer (lazy-imported, per-run instance)
            ├─ attach fresh OTel Context() (never inherit ambient outer trace/span ID)
            ├─ single root span: name="dra.research_segment", metadata={run_id, segment_id, profile_id}
            ├─ opaque session grouping (optional opaque alias or omitted if caller-supplied thread_id)
            └─ DeepAgentsHarness.execute()  [keeps updates + subgraphs=True; uses getattr(observer, "stream_scope", None)]
                 └─ StreamCancellationGuard(graph.astream(...), callback)
                      └─ SDK BatchSpanProcessor -> SanitizingSpanExporter (sole exit) -> OTLP protobuf/gzip -> AI Vision
```

Key runtime contracts:

1. **Startup Validation vs. Runtime Fail-Open**:
   - **Unset `DRA_TRACING_BACKEND`**: preserve existing `LANGSMITH_TRACING`
     behavior; AI Vision stays off.
   - **Explicit `DRA_TRACING_BACKEND=aivision`**: fail fast at startup with a
     fixed diagnostic if `langfuse` is absent, credentials are missing,
     `LANGFUSE_BASE_URL` is omitted/invalid (preventing accidental cloud
     fallback), `LANGSMITH_TRACING=true` conflicts, or an unsupported
     collection mode is requested (Phase 1 accepts `privacy` only; Phase 2
     `full-local` requires all four guardrails).
   - **Runtime holder & testability**: Because `agent/main_agent.py` constructs
     a fresh `ResearchExecutionService` per `run_deep_agent(...)` invocation,
     `api/server.py` `lifespan` creates one `AIVisionTracingRuntime` and
     registers it in a DRA-owned holder in `agent/aivision_tracing.py` (never
     calling `opentelemetry.trace.set_tracer_provider(...)`).
     `ResearchExecutionService(..., tracing_runtime=...)` also accepts an
     explicit runtime for deterministic unit tests and cleanly no-ops when
     invoked outside FastAPI `lifespan` without an active runtime.
   - **Runtime fail-open & lifespan drain isolation**: `SanitizingSpanExporter`
     configures explicit approved endpoint, Basic auth headers, gzip, bounded
     batch/queue sizes, and export timeout. Sanitization errors drop the
     affected payload and increment a drop counter without leaking raw data.
     Collector unreachable, 401/403, 429, 503, and export timeouts degrade
     cleanly without failing `ResearchRun`. In `api/server.py` `lifespan`
     cleanup, bounded `flush()`/`shutdown()` runs inside an isolated fail-open
     `try/except` block so telemetry drain errors never set
     `shutdown_exception` or trigger `run_execution_shutdown_unavailable`.
2. **Single-Root Invariant for AgentLens `FrameworkProjector`**:
   - Verified in
     `agentlens/src/agentlens/service/datasource/projection/projectors/framework/projector.py`
     (`L51-L60`): `FrameworkProjector` requires **`len(roots) == 1`** per trace
     and raises
     `ProjectionInputError(cause="framework_root_missing" | "framework_root_ambiguous")`
     otherwise.
   - Therefore, attaching a fresh OTel `Context()` and guaranteeing that
     `StreamCancellationGuard` always closes the single segment root span
     (after child spans) even on `CancelledError` / `TimeoutError` is a hard
     structural requirement for AI Vision compatibility.
3. **`StreamCancellationGuard` & `ExecutionObserver` Compatibility**:
   - Preserve DRA's classic `graph.astream(..., subgraphs=True)` updates
     contract; mark token/TTFT streaming metrics as observed per provider
     capability.
   - `DeepAgentsHarness.execute()` retrieves `stream_scope` via
     `getattr(observer, "stream_scope", None)` (no-op fallback), leaving
     `agent/harness_contracts.py` (`ExecutionObserver`) and existing test
     doubles fully compatible.
   - Isolate all SDK/telemetry exceptions, **never raise
     `StreamClosedEarlyError`** into DRA business control flow, propagate the
     original `asyncio.CancelledError` / `TimeoutError` untouched, and record
     cancellation as structured fields
     (`langfuse.observation.metadata.stream_cancelled=true`,
     `langfuse.observation.metadata.stream_complete=false`) plus fixed status
     code/class name only.

### 4.2 AI Vision Parser-Aligned Outbound Contract (`privacy` vs. `full-local`)

Cross-checking AI Vision `v0.6.1` (`faf1080e`) backend and AgentLens source
(`apps/core/trace_query/semantics/observations.py`, `semantics/usage.py`,
`semantics/sdk_metadata.py`, `apps/core/views/labs_scan.py`, and
`agentlens/.../common/tool_success.py`) revealed exact fields that
`SanitizingSpanExporter` **must** preserve so sanitized Langfuse OTLP spans are
correctly classified as `GENERATION` / `TOOL` / `AGENT` with usable provider,
model, TTFT, metadata decoding, and token accounting—and fields
(`langfuse.observation.cost_details`, `langfuse.observation.status_message`) it
**must strip** to prevent SDK error-callback `cost_details.total=0` pollution
and raw exception text leaks:

| OTLP Surface | `privacy` Mode (Phase 1 Sole Mode & Default Closed Projection) | `full-local` Mode (Phase 2 Four-Lock Public-Source Opt-In) |
| --- | --- | --- |
| **Span `name`** | Mapped through closed DRA registry (`dra.research_segment`, `coordinator`, `network_search`, `database_query`, `knowledge_base`, `task`, registered tool names, `chat.<model>`); unknown -> `unknown_span` | Registry-mapped + original LangGraph node/model names |
| **Span `attributes` (AI Vision Parser Core)** | Preserve exact parser-required keys with value validation:<br>- Type/Op: `langfuse.observation.type`, `gen_ai.operation.name` (`observations.py L17-L25, L165-L185`)<br>- Provider & Model: **`gen_ai.provider.name`**, `gen_ai.system`, `gen_ai.request.model`, `gen_ai.response.model`, **`langfuse.observation.model.name`** (`observations.py L26-L31, L186-L195`)<br>- Usage & TTFT: `gen_ai.usage.*`, **`langfuse.observation.usage_details`** (validated numeric/null JSON dict only; `usage.py L20-L64, L538-L650`), **`langfuse.observation.completion_start_time`** (`observations.py L225-L246`)<br>- Status/Level: **`langfuse.observation.level`** (`observations.py L214-L216`; `labs_scan.py L28`)<br>- Correlation & Cancellation: `langfuse.trace.metadata.{run_id,segment_id,profile_id}`, `langfuse.observation.metadata.{stream_cancelled,stream_complete}`, opaque `langfuse.session.id` (or omitted)<br>- **Strip**: **`langfuse.observation.cost_details`** (`usage.py L362-L378`, prevents SDK `cost_details.total=0` error placeholder; AI Vision computes cost from pricing table + `usage_details`), **`langfuse.observation.status_message`** (`observations.py L256`, prevents raw exception text leak), all `input`, `output`, `prompt`, `completion`, `tool.arguments`, `tool.result`, `exception.message`, `exception.stacktrace`, raw URLs/paths, unknown keys | Same parser core + Langfuse `input` / `output` / `tool.arguments` / `tool.result` for Prompt/Tool IO debugging, Markdown preview, and AgentLens diagnosers (for `generic` / `generic-evidence-report` only); still strips `langfuse.observation.cost_details`, `langfuse.observation.status_message`, credentials, `API_SECRET`, and host paths |
| **Span `status`** | `StatusCode.UNSET` / `OK` / `ERROR`; `status.message` restricted to closed stable code or ASCII exception class name (`<= 128` chars). *Note*: `labs_scan.py` `tool_span_outcome` (`L21-L65`) returns `"unknown"` when outputs are stripped and `status.code == UNSET`, and AgentLens `tool_success.py` (`L60-L73`) requires explicit `succeeded is True/False`; Phase 1 keeps `UNSET` honest (`unknown`) unless Phase 2 explicitly adopts `StatusCode.OK` for non-exception tool completion. | Same closed `status.message` (no raw stack traces) |
| **Span `events`, `links`, `trace_state`** | **Emptied (`()`)** | Emptied (`()`) |
| **Instrumentation `scope` & `schema_url`** | Preserve verified Langfuse SDK scope name/version (`langfuse-sdk`, `5.3.0`); strip unknown scope attrs and `schema_url` | Same |
| **Span `resource`** | `service.name=decision-research-agent`, `service.version`, **`telemetry.sdk.language=python`** (required by `sdk_metadata.py L14-L34` so AI Vision decodes Langfuse Python v5 JSON-encoded metadata cleanly), `agentic.collection.mode=privacy` | `service.name=decision-research-agent`, `service.version`, `telemetry.sdk.language=python`, `agentic.collection.mode=full-local` |
| **Media / Attachments** | `LANGFUSE_MEDIA_UPLOAD_ENABLED=false`; 0 binary/base64 payloads | `LANGFUSE_MEDIA_UPLOAD_ENABLED=false`; 0 binary/base64 payloads |

### 4.3 Public Research & Fieldwork Isolation Blocking Matrix

`agent/research_deployment.py` (`validate_public_research_environment`, invoked
at import/startup via `agent/llm.py` **before** FastAPI `lifespan` or any
provider/tracer initialization) must enforce two strict rule classes regardless
of HTTPS or loopback:

- **Switch variables** (reject any value other than unset or
  `DISABLED_MODEL_SETTINGS` = `none`/`off`/`disabled`/`false`):
  `DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`.
- **Any-non-empty variables** (reject **any** non-empty value, including
  `"false"` or loopback URLs, matching `_PRIVATE_CONNECTOR_PREFIXES` semantics):
  `DRA_AIVISION_COLLECTION_MODE`, `DRA_AIVISION_FULL_LOCAL_ACK_PUBLIC_ONLY`,
  `LANGFUSE_BASE_URL`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`,
  `LANGFUSE_SECRET_KEY`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_ENDPOINT`,
  `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`.

Both dedicated Public Research and `fieldwork/diagnosis_runtime.py` must prove
**0 outbound OTLP requests** against a loopback receiver.

## 5. Dependency Compatibility And Packaging Strategy

- **Verified pin**: `langfuse==5.3.0` + 13 transitive packages (including
  `opentelemetry-sdk==1.46.1`) coexists cleanly with all **97 release pins** in
  `constraints.txt` on CPython `3.11.15`.
- **Packaging**: Maintain a separate, reproducible optional lock
  (`requirements-observability.txt`) bound to `langfuse==5.3.0`; core DRA stays
  runnable without `langfuse` installed.

## 6. Evidence Maturity: Proven vs. Expected vs. Future Exploration

| Category | Status & Scope |
| --- | --- |
| **Already Proven (Coco Loopback Wire Tests on `main@ea8b340` + AI Vision `v0.6.1` Source Audit)** | 1. `langfuse==5.3.0` installs cleanly over `constraints.txt` (97 pins preserved).<br>2. Side-by-side `SpanProcessor` leaks raw cancellation text; `Langfuse(tracer_provider=..., span_exporter=...)` is the clean single-exit choke point.<br>3. Across 4 synthetic runs (normal, injected delay `0.7ms -> 162.3ms`, cancel, explicit zero usage), 8 gzip/protobuf requests / 127 spans achieved **0 canary hits** while preserving topology, `ERROR / complete=false`, and `5` vs `0` vs `null` usage.<br>4. AI Vision `v0.6.1` (`faf1080e`) source audit verified exact parser attributes (`observations.py L17-L31, L165-L257`; `usage.py L20-L64, L362-L378, L538-L650`), `telemetry.sdk.language=python` metadata provenance (`sdk_metadata.py L14-L34`), stripping `langfuse.observation.cost_details` and `langfuse.observation.status_message`, `FrameworkProjector` single-root requirement (`framework/projector.py L51-L60`), `stuck_loop` `privacy_redacted` exemption (`stuck_loop.py L58-L86`), and tool-outcome rules (`labs_scan.py L21-L65`; `tool_success.py L60-L73`).<br>5. DRA suite (231 tests on `main@ea8b340`) + 5 doc suites (154 tests on PR branch / 158 tests on merged `main@ea8b340`) pass. |
| **Reasonable Expectation (Requires Phase 0/1 Real AI Vision `v0.6.1` Container Readback)** | 1. Real ingestion into AI Vision `v0.6.1` All-in-One (seekdb) and Native Query readback by `trace_id` (`run_id` / `segment_id` correlation) verifying `GENERATION` / `TOOL` / `usage` classification and clean Langfuse v5 metadata decoding after `SanitizingSpanExporter` projection.<br>2. Side-by-side two-run diff in AI Vision UI isolating injected latency/failure.<br>3. Phase 2 Native Query `coverage` / model-rate provenance, four-lock `full-local` public-source IO debugging + `stuck_loop` / `structured_output_contract` / `answer_grounding` evaluation. |
| **Future Exploration (Outside DRA Phase 1/2 Release Gate)** | Codex (`cdxhooks`) / Claude Code (`cchooks`) developer workflow observability (0 DRA code), OpenShell `python-eval-v1` sandbox rules, Fieldwork metadata-only summary spans, and MKE `TRACEPARENT` propagation. |

## 7. Phased Rollout And Acceptance Plan

| Phase | Scope | Concrete Inputs & Readback | Exit Criteria |
| --- | --- | --- | --- |
| **Phase 0 (AI Vision Platform & Parser-Verified Readback Baseline)** | Local AI Vision `v0.6.1` All-in-One + synthetic 4-trace control exported via `SanitizingSpanExporter` | Ingest via `langfuse==5.3.0` OTLP -> native storage -> read back by `trace_id` via Native Query / `aiv query` -> side-by-side UI comparison | 1. Trace stored and read back cleanly by `trace_id` with `GENERATION`/`TOOL` types, provider/model names, decoded `run_id/segment_id` metadata, and TTFT/usage intact (and `cost_details` + `status_message` stripped).<br>2. Side-by-side diff isolates the injected latency/error child span.<br>3. Native Query distinguishes `null` usage from `0` and `FrameworkProjector` accepts the single-root trace. |
| **Phase 1 (Ordinary Research Opt-In `SanitizingSpanExporter` — `privacy` Only)** | `agent/aivision_tracing.py` (`AIVisionTracingConfig`, `AIVisionTracingRuntime` holder, isolated `TracerProvider`, fresh `Context()`, `SanitizingSpanExporter`, `StreamCancellationGuard`), observer injection in `ResearchExecutionService`, `getattr(observer, "stream_scope", None)` hook in `DeepAgentsHarness`, `api/server.py` lifespan startup check & isolated fail-open drain, `research_deployment.py` blocking matrix, optional lock, `docs/observability.md` update | Provider-free unit/contract tests (loopback OTLP protobuf canary receiver) + 1 real local AI Vision Native Query readback | 1. Default startup & full existing suite pass **without** `langfuse` installed.<br>2. **Wire-level canary test**: 0 canary leakage across `name`, `attributes`, `status.message`, `events`, `links`, `trace_state`, `scope`, `resource`, and zero media requests; `langfuse.observation.cost_details` and `langfuse.observation.status_message` stripped; `telemetry.sdk.language=python` preserved.<br>3. Parallel runs on same `thread_id` produce distinct single-root traces; cancellation exports open child generation as `ERROR` / `stream_complete=false` without `StreamClosedEarlyError` hijacking DRA.<br>4. Exporter/collector 503/unreachable/timeout leaves `ResearchRun`, `EvidenceLedger`, and terminal failure cause unchanged; `lifespan` drain failure never triggers `run_execution_shutdown_unavailable`.<br>5. Real `strict_citation_finalization`, `fieldwork/diagnosis_runtime`, and `research_deployment` prove **0** AI Vision spans / outbound requests.<br>6. Real AI Vision Native Query readback confirms `trace_id` -> slow/cancelled child localization. |
| **Phase 2 (Cost Calibration, Four-Lock `full-local` Public-Source Opt-In, & AgentLens Diagnostics)** | Model pricing config in AI Vision (`deepseek-flash`, `deepseek-chat`, `deepseek-reasoner`, `deepseek-v4-flash`, `deepseek-v4-pro`, `qwen-max`), `aiv query trace metrics`, Native Query `coverage` + rate provenance check, four-lock guarded `full-local` mode (strict literal loopback + no proxy + shared `_PRIVATE_CONNECTOR_PREFIXES` + `PUBLIC_RESEARCH_PROFILES` allowlist forcing `talent-hiring-signal` and `generic-strict-citation` to `privacy` + explicit public-only operator ack), and AgentLens diagnostics (`total_latency`, `tool_success`, plus `full-local` `stuck_loop` / `structured_output_contract` / `answer_grounding`) | Bounded live public-source run + Native Query readback + four-lock guardrail rejection/downgrade tests for `full-local` | Non-null LLM token/cost provenance verified via Native Query (with SDK `cost_details.total=0` stripped); search cost remains `not_observed`; `full-local` fails closed if URL is non-literal/non-loopback, proxy or any private connector env is set, or public-only ack is missing, and forces `talent-hiring-signal` and `generic-strict-citation` to `privacy` projection. |

See the companion executable plan:
[Implementation Plan: DRA x Ant AI Vision Observability Integration](../plans/2026-12-08-ai-vision-observability-integration-plan.md).
