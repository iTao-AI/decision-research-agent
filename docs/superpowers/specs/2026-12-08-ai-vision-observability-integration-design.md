# DRA x Ant AI Vision Observability And Diagnostics Integration

## Status

**Revision 8** (targeted contract refinement over Rev 7, synced with
`main@ea8b340`; incorporates Coco's Rev 7 engineering review on enqueue-vs-export
shutdown draining, unchanged DRA business shutdown semantics, standalone
pre-start config preflight separation from running-server `doctor`, optional
SDK test-collection safety, and shared session authorization boundaries;
pending Coco & Aya targeted review; implementation has **not** started and
awaits explicit authorization from Tao, with Coco leading implementation and
Hajimi performing independent review). This specification defines an
opt-in, self-hosted observability and diagnostics integration with Ant AI
Vision (`v0.6.1`, Apache 2.0). It does **not** claim that AI Vision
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

### Incremental Value & Scoped Diagnostic Ladder

Merely forwarding DRA's already-owned `observation_contract` fields (Option A0)
duplicates flat metadata without subgraph or per-call LLM visibility. At the
same time, enabling an always-on `full-local` IO collection flag on the
ordinary Research server carries real risk: `agent/main_agent.py` compiles
`build_generic_harness(public_only=False)` with MySQL (`database_query`) and
RAGFlow (`knowledge_base`) still wired into the graph, and startup flags cannot
validate per-run input sensitivity, concurrent batch isolation, or retention
lifecycle.

This design therefore adopts a **Scoped Diagnostic Ladder** with **Hard
Isolation**:

1. **Tier 1 — `privacy` Single-Exit Production Mode (Phase 1 Sole Mode & Permanent Server Default)**:
   Single-exit `SanitizingSpanExporter` over a `trust_env=False` HTTP session,
   preserving the exact attributes AI Vision's parser requires for subgraph
   waterfalls, cancellation cut-offs, per-call LLM usage/TTFT/cost, two-run
   timing/usage diffs, `total_latency`, and (in Phase 2 Track 2A) native
   tool-outcome & known status counts via closed `[tool_error ...]` prefix
   extraction—with **0** prompt, tool body, path, or raw exception leakage
   across the entire HTTP envelope (URL, headers, auth, body).
2. **Tier 2 — Per-Run Ephemeral Scoped Local Diagnostic Experiment (Phase 2 Track 2B, No Always-On Server Flag)**:
   Instead of shipping an always-on `full-local` mode in the ordinary server,
   Phase 2 validates IO-dependent diagnostics through an **operator-triggered,
   per-run local diagnostic harness** that reuses
   `build_generic_harness(public_only=True)` (physically removing MySQL and
   RAGFlow from the graph), a fresh workspace, synthetic or operator-confirmed
   public input, an isolated loopback AI Vision project/instance, and explicit
   post-run retention cleanup. IO collection is stepped conservatively:
   - **Step 2B-1 (Targeted Tool IO only)**: retain only selected tool
     arguments/results (e.g. `internet_search`) to benchmark `common/stuck_loop`
     against `privacy` on the same workload and verify concrete triage value.
   - **Step 2B-2 (Per-Rule Candidate/Context IO, Optional)**: evaluate
     `structured_output_contract`, intermediate Markdown preview, and
     `answer_grounding` individually (verifying exact projection targets,
     Judge endpoint disclosure, and human-labeled calibration).
   Any future long-lived server IO mode is deferred to a **separate post-experiment
   ADR** only if Track 2B proves actionable value that Tier 1 + existing DRA
   artifacts cannot already deliver.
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
- Do **not** ship an always-on server-wide `full-local` IO toggle on the
  ordinary Research server in Phase 1 or Phase 2.
- Do **not** replace DRA's deterministic CI release gates
  (`agent-evaluation-v1/v2`, `research-evidence-delivery-v1`,
  `evidence-gated-loop-v1`) with AgentLens Quality Board scores.
- Do **not** include Fieldwork summary spans, MKE `TRACEPARENT` propagation,
  OpenShell sandbox rules, or Codex/Claude Code developer hooks in DRA's
  Phase 1 release gate.

## 2. Technology Selection And Integration Options

| Option | Mechanism | Incremental Value & Reuse | Maintenance & Risk | Decision |
| --- | --- | --- | --- | --- |
| **A1. Single-Exit `SanitizingSpanExporter` (`langfuse==5.3.0` OTLP + `StreamCancellationGuard`)** | `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))` on an isolated `TracerProvider` starting from a fresh OTel `Context()`; delegates sanitized `ReadableSpan` copies to an explicit OTLP HTTP/protobuf exporter using a `requests.Session` with `trust_env=False` | Reuses SDK batching & LangChain `CallbackHandler` while enforcing a **single airtight outbound choke point** (body + HTTP transport/headers/auth); preserves AI Vision parser compatibility, subgraph waterfall, per-call latency/usage/TTFT, and cancellation cut-off | Small, well-scoped exporter projection + cancellation guard; zero parallel A0 glue or hand-rolled OTel LangChain mapper | **Converged Choice for Phase 1** |
| **A1-alt. Side-by-Side `SpanProcessor` Before SDK Processor** | Register a sanitizing `SpanProcessor` alongside Langfuse SDK's built-in processor | Keeps SDK exporter untouched | **Disproven by Coco's loopback test**: SDK's own exporter still ships the un-sanitized span containing raw cancellation canary text | **Rejected** |
| **A0. Manual Observation-API Mirror of Closed Telemetry Only** | Emit manual SDK spans containing only `observation_contract.md` fields | Lowest initial leakage surface | Duplicates existing flat telemetry without subgraph LLM waterfall or per-call usage; creates throwaway glue | **Rejected** |
| **Always-On Server `full-local` Mode in Ordinary Server** | Server env flag unlocking full IO in `api/server.py` | Broad IO capture without separate runner | Ordinary server still wires MySQL/RAGFlow into graph (`public_only=False`); startup flags cannot authorize per-run input sensitivity or retention | **Deferred (Post-2B ADR Only)** |
| **B / C / D. Custom OTel Mapper / NeMo Relay / External Langfuse Bridge** | Hand-rolled LangChain OTel callbacks, NeMo Relay `0.9.3`, or external Langfuse `DataSource` | Alternative pipelines | High maintenance (B), upstream 503/streaming/Windows bugs `NR-001/002/003` (C), or AgentLens incompatible with external Langfuse (D) | **Rejected** |

## 3. Subsystem Responsibility And Authority Matrix

| Subsystem | Current Role | Role After Integration | Hard Boundary |
| --- | --- | --- | --- |
| **Application DB (`ResearchRun`, `EvidenceLedger`, artifacts, review)** | Sole business authority | **Unchanged** | Traces and AgentLens verdicts never alter run status, Evidence validity, or delivery readiness |
| **Closed Observation Contract (`observation_contract.py`, WS, `/api/telemetry`)** | Privacy-safe, provider-free local runtime metadata | **Unchanged** | External tracing is never a fallback for closed telemetry; raw trace inputs never enter WS/telemetry API |
| **Ordinary Research (`ResearchExecutionService`, `ExecutionObserver`, `DeepAgentsHarness`)** | Executes `generic`, `generic-strict-citation` (harness segment), `generic-evidence-report`, and `talent-hiring-signal` via classic `graph.astream(..., subgraphs=True)` (updates mode) | **Opt-in Phase 1 (`privacy` only)**: service owns trace selection & segment lifecycle (consuming `AIVisionTracingRuntime`); observer injects per-run callback + `StreamCancellationGuard`; harness stays SDK-free via `getattr(observer, "stream_scope", None)` | Fail-open at runtime; isolated `TracerProvider` + fresh OTel `Context()`; **exactly 1 root span per trace**; no global auto-instrumentation; no callbacks on shared models; `ExecutionObserver` protocol signature unchanged |
| **Strict Citation Finalizer (`api/strict_citation_finalization.py`)** | Post-graph single-invocation ID placement (`callbacks=[]`) | **Tier 3 (Hard-Isolated)** | Acceptance must verify **0** AI Vision spans on the real finalizer path |
| **Fieldwork Diagnosis (`fieldwork/diagnosis_runtime.py`)** | Local single-operator workbench with explicit model-processing grants | **Tier 3 (Hard-Isolated)** | Preserve `model.callbacks` rejection, fresh `Context()`, `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`, and prove **0** outbound OTLP requests |
| **Dedicated Public Research (`agent/research_deployment.py`)** | Isolated public-method process spawned from Fieldwork (`public_only=True`) | **Tier 3 (Hard-Isolated)** | Reject all AI Vision / Langfuse / OTLP env vars (loopback and HTTPS alike) **before** provider/tracer init (import-time check via `agent/llm.py`); prove **0** outbound OTLP requests |
| **Existing LangSmith (`docs/observability.md`)** | Privacy-first hosted tracing | **Retained with backward compatibility** | Unset `DRA_TRACING_BACKEND` preserves existing `LANGSMITH_*`/`LANGCHAIN_*` tracing switches; explicit `DRA_TRACING_BACKEND=aivision` enforces full alias mutual exclusion + `tracing_context(enabled=False)` |
| **Existing Eval Harness (`benchmarks/`, `scripts/*_gate.py`)** | Deterministic CI release gates & sensitivity controls | **Unchanged primary release authority** | AgentLens complements Eval Harness for live/staging triage, cost analysis, and post-fix regression checks |

## 4. Detailed Architecture And AI Vision Parser Contracts

### 4.1 Single-Exit `SanitizingSpanExporter`, HTTP Transport Closure, & Process-Exit Budget

```text
FastAPI lifespan (api/server.py startup / shutdown)
  ├─ validate DRA_TRACING_BACKEND, explicit LANGFUSE_BASE_URL, LangSmith/LangChain switch mutual exclusion,
  │  and conflicting OTEL_EXPORTER_OTLP_* env rejection (fail fast)
  ├─ build DRA-owned AIVisionTracingRuntime:
  │    - isolated TracerProvider (provider atexit disabled/gated)
  │    - explicit requests.Session() (session.trust_env = False) passed to OTLPSpanExporter(session=...)
  │    - Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(OTLPSpanExporter(...)))
  │    and bind it into agent/aivision_tracing.py's process runtime holder (never global OTel TracerProvider)
  └─ 3-state shutdown order with monotonic process-exit deadline (DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS, default 2.0s):
       1) STOP_ADMISSION: clear runtime holder so new runs cannot attach tracers (in-flight tracers may still close spans)
       2) SETTLE_APP: execute DRA's existing lifespan business settlement strictly unchanged (worker/task settlement,
          conditional SQLite writer release, and exact exception/cancellation propagation; allows in-flight
          StreamCancellationGuard to close child + single root span, preserving len(roots) == 1)
       3) FREEZE_AND_DRAIN (isolated fail-open try/except that never masks Step 2 business exceptions): stop new span
          enqueueing while keeping SanitizingSpanExporter open to transmit already-queued batches within the single
          monotonic deadline via dedicated daemon cleanup (provider atexit disabled/gated); only drop remaining
          queued batches and halt outbound attempts once deadline expires (logging drop counts as partial trace;
          never triggers run_execution_shutdown_unavailable)

ResearchExecutionService (constructed per run_deep_agent call; accepts optional injected tracing_runtime or reads active runtime holder, no-op if inactive)
  └─ langsmith.tracing_context(enabled=False)  [blocks inherited ambient LangSmith context when aivision is active]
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

1. **Startup Validation, HTTP Transport Closure, & LangSmith Mutual Exclusion**:
   - **Unset `DRA_TRACING_BACKEND`**: preserve existing `LANGSMITH_*` /
     `LANGCHAIN_*` tracing behavior; AI Vision stays off.
   - **Explicit `DRA_TRACING_BACKEND=aivision`**: fail fast at startup with a
     structured, Agent-Ready 4-element diagnostic (`code`, `offending_vars`
     names only—**0 secret values**, `why`, and actionable `fix`) if:
     - `langfuse` is absent, credentials are missing, or `LANGFUSE_BASE_URL`
       is omitted/invalid (preventing accidental cloud fallback);
     - **any** of the four active LangSmith/LangChain switches is enabled
       (`LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING`,
       `LANGCHAIN_TRACING_V2`, or `LANGSMITH_OTEL_ENABLED` — verified against
       locked `langsmith==0.8.18`);
     - conflicting OTel HTTP exporter environment variables are set
       (`OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_EXPORTER_OTLP_TRACES_HEADERS`,
       `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`),
       preventing OTel `1.46.1` from silently merging ambient headers;
     - any collection mode other than `privacy` is requested in the ordinary
       server.
   - **Fixed HTTP transport (`trust_env=False`)**: Coco's dual-loopback
     experiment proved that even after rejecting the four OTel env vars, a
     default `requests.Session` still honors `NETRC` (replacing Basic auth) and
     `HTTP_PROXY` (redirecting traffic). Therefore, `OTLPSpanExporter` **must**
     receive an explicit `requests.Session()` configured with
     **`session.trust_env = False`**, locking both destination and credentials
     strictly to the configured `LANGFUSE_BASE_URL` and explicit Basic auth.
   - **Runtime LangSmith isolation**: when `aivision` is active, wrap segment
     execution in `langsmith.tracing_context(enabled=False)` so inherited
     ambient LangSmith contexts (e.g., `tracing_v2_enabled`) emit 0 traces.
   - **Standalone Pre-Start Config Preflight & Correlation DX (Zero Public API Schema Change)**:
     - Provide a standalone **local pre-start config preflight** runnable
       **before `api/server.py` starts** (no running server required),
       inspecting and reporting **only the target deployment environment's**
       configuration, optional SDK availability (`langfuse`), and env conflicts
       (**0 secret values**; exact CLI flag/entrypoint form is left to
       implementation). Existing `tools/decision_research_agent_tool.py doctor`
       and `/health` continue to own **running-service checks** only and must
       **never** misrepresent client-side environment state as running-server
       truth.
     - Emit a fixed, non-sensitive structured server log line when
       `AIVisionSegmentTracer` starts a root span (`run_id`, `segment_id`,
       `trace_id`, `profile_id`, `collection_mode=privacy`) so humans and
       coding agents can jump directly from `run_id` to
       `aiv query trace get <trace_id> --format json` without altering public
       `ResearchRun` API schemas.
2. **Runtime Holder, Fail-Open, & Process-Exit Monotonic Shutdown Budget**:
   - Because `agent/main_agent.py` constructs a fresh `ResearchExecutionService`
     per `run_deep_agent(...)` call, `api/server.py` `lifespan` initializes one
     `AIVisionTracingRuntime` via a shared `aivision_tracing_session()` context
     manager bound to a DRA-owned holder in `agent/aivision_tracing.py` (never
     calling `set_tracer_provider`). **Shared-session authorization boundary**:
     `aivision_tracing_session()` is strictly bounded to `privacy`-only
     ordinary Research (Phase 1) and explicitly operator-authorized
     `public_only=True` local diagnostic runs (Phase 0 / Track 2B)—it must
     never weaken Tier 3 isolation (`fieldwork/diagnosis_runtime.py`,
     `api/strict_citation_finalization.py`, `agent/research_deployment.py`) or
     permit an unguarded `full-local` mode on ordinary server paths.
     `ResearchExecutionService(..., tracing_runtime=...)` accepts an explicit
     runtime for deterministic tests; if `DRA_TRACING_BACKEND=aivision` is set
     outside `lifespan` with no active holder, it safely no-ops and emits a
     one-time structured warning rather than failing silently.
   - To keep pure security/sanitization logic decoupled from SDK/lifespan
     plumbing, Phase 1 splits implementation into two cohesive modules:
     `agent/aivision_sanitizer.py` (stateless `ReadableSpan` projection,
     registry allowlist, bounded-size Track 2A extractor, drop counter) and
     `agent/aivision_tracing.py` (config validation, runtime holder,
     `aivision_tracing_session()`, daemon shutdown, `StreamCancellationGuard`,
     `AIVisionSegmentTracer`).
   - `SanitizingSpanExporter` configures explicit approved endpoint, Basic auth
     headers, gzip, bounded batch/queue sizes, and export timeout. Sanitization
     errors or deadline drops increment a drop counter and emit a structured
     warning with affected `run_id` / count so partial traces stay explainable
     without leaking raw data. Collector unreachable, 401/403, 429, 503, and
     export timeouts degrade cleanly without failing `ResearchRun`.
   - **Process-exit monotonic shutdown budget (3-state sequence)**: Coco's
     subprocess experiment proved that `asyncio.wait_for(asyncio.to_thread(...))`
     only bounds the awaited coroutine while `asyncio.run` still blocks process
     exit waiting on the default executor thread (754 ms vs. 40 ms budget),
     whereas executing public `client.shutdown()` on a **dedicated daemon
     thread** with the isolated provider's `atexit` disabled/gated allowed
     actual subprocess exit in ~67 ms. `lifespan` cleanup must strictly
     separate **new span enqueueing** from **sending already-queued batches**,
     preserve DRA's existing business settlement verbatim
     (`api/server.py L410-L465`), and follow three states without relying on
     the default executor: (1) **`STOP_ADMISSION`** — clear the runtime holder
     so no new runs attach tracers while already in-flight tracers may still
     emit closing spans; (2) **`SETTLE_APP`** — execute DRA's existing
     worker/tracked-task settlement, conditional SQLite writer release
     (`release_writer`), and exact exception/cancellation propagation
     (`shutdown_exception` / `shutdown_cancellation_requests`) strictly
     unchanged; and (3) **`FREEZE_AND_DRAIN`** — inside an isolated fail-open
     `try/except` that never masks Step 2 business exceptions, **stop new span
     enqueueing** while keeping `SanitizingSpanExporter` **open to transmit
     already-queued batches** within the single monotonic deadline
     (`DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`, default `2.0s`) via dedicated
     daemon `client.shutdown()` (isolated provider `atexit` disabled/gated).
     Only once the deadline expires (or drain finishes) drop remaining queued
     batches and halt outbound attempts. Healthy-drain acceptance must prove
     **actual receiver-side readback with `len(roots) == 1`** (never relying
     solely on `force_flush()` returning `True`); any span loss is recorded and
     treated as a **partial trace**, and telemetry cleanup must never trigger
     `run_execution_shutdown_unavailable`.
3. **Single-Root Invariant for AgentLens `FrameworkProjector`**:
   - Verified in
     `agentlens/src/agentlens/service/datasource/projection/projectors/framework/projector.py`
     (`L51-L60`): `FrameworkProjector` requires **`len(roots) == 1`** per trace
     and raises
     `ProjectionInputError(cause="framework_root_missing" | "framework_root_ambiguous")`
     otherwise.
   - Attaching a fresh OTel `Context()` and guaranteeing `StreamCancellationGuard`
     always closes the single segment root span (after child spans) even on
     `CancelledError` / `TimeoutError` is a hard structural requirement.
4. **`StreamCancellationGuard` & `ExecutionObserver` Compatibility**:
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

### 4.2 AI Vision Parser-Aligned Outbound Contract (`privacy` Mode)

Cross-checking AI Vision `v0.6.1` (`faf1080e`) backend and AgentLens source
(`apps/core/trace_query/semantics/observations.py`, `semantics/usage.py`,
`semantics/sdk_metadata.py`, `apps/core/views/labs_scan.py`, and
`agentlens/.../common/tool_success.py`) defines the exact `privacy` outbound
contract enforced by `SanitizingSpanExporter`:

| OTLP / HTTP Surface | `privacy` Mode Closed Projection (Phase 1 Sole Mode & Permanent Server Default) |
| --- | --- |
| **HTTP Transport & Envelope (URL, Auth, Headers)** | Explicit `requests.Session()` with `session.trust_env = False` passed via `OTLPSpanExporter(session=...)`; traffic goes solely to configured `LANGFUSE_BASE_URL` OTLP path with fixed protocol headers (`Content-Type`, `Content-Encoding: gzip`, standard HTTP client headers) + explicit Basic credentials; `NETRC`, `HTTP_PROXY`/`HTTPS_PROXY`, and conflicting `OTEL_EXPORTER_OTLP_*` env vars cannot alter destination, auth, or headers |
| **Span `name`** | Mapped through closed DRA registry (`dra.research_segment`—or closed enum `dra.research_segment.<profile_id>` if Phase 0 UI readback confirms list-view disambiguation is needed—plus `coordinator`, `network_search`, `database_query`, `knowledge_base`, `task`, registered tool names, `chat.<model>`); unknown -> `unknown_span` |
| **Span `attributes` (AI Vision Parser Core)** | Preserve exact parser-required keys with value validation:<br>- Type/Op: `langfuse.observation.type`, `gen_ai.operation.name` (`observations.py L17-L25, L165-L185`)<br>- Provider & Model: **`gen_ai.provider.name`**, `gen_ai.system`, `gen_ai.request.model`, `gen_ai.response.model`, **`langfuse.observation.model.name`** (`observations.py L26-L31, L186-L195`)<br>- Usage & TTFT: `gen_ai.usage.*`, **`langfuse.observation.usage_details`** (validated numeric/null JSON dict only; `usage.py L20-L64, L538-L650`), **`langfuse.observation.completion_start_time`** (`observations.py L225-L246`)<br>- Status/Level: **`langfuse.observation.level`** (`observations.py L214-L216`; `labs_scan.py L28`)<br>- Correlation, Privacy Seal, & Cancellation: `langfuse.trace.metadata.{run_id,segment_id,profile_id,collection_mode}` (with `collection_mode="privacy"` making intentional IO omission unmistakable in UI), `langfuse.observation.metadata.{stream_cancelled,stream_complete}`, opaque `langfuse.session.id` (or omitted)<br>- **Strip**: **`langfuse.observation.cost_details`** (`usage.py L362-L378`, prevents SDK `cost_details.total=0` error placeholder), **`langfuse.observation.status_message`** (`observations.py L256`, prevents raw exception text leak), all `input`, `output`, `prompt`, `completion`, `tool.arguments`, `tool.result`, `exception.message`, `exception.stacktrace`, raw URLs/paths, unknown keys |
| **Span `status` & Pre-Strip Tool Outcome** | `StatusCode.UNSET` / `OK` / `ERROR`; `status.message` restricted to closed stable code or ASCII exception class name (`<= 128` chars).<br>- **Phase 1**: keep non-exception tool spans at `StatusCode.UNSET` (`"unknown"` per `labs_scan.py L21-L65`).<br>- **Phase 2 Track 2A**: scoped strictly to **known DRA tools and known SDK output shapes** (direct string output OR unpacked JSON `ToolMessage.content`, since Agent `ToolCall` wraps Tavily's `"[tool_error ...]"` inside JSON `ToolMessage.content` even when `ToolMessage.status == "success"`). Before stripping output, apply a bounded-size guard on the inspected payload (preventing huge or malformed outputs from stalling export threads) and anchor the closed `"[tool_error "` prefix at the start of the extracted text (never matching body text that quotes the phrase in normal search results) to emit `StatusCode.ERROR` + `langfuse.observation.level="ERROR"` (`status.message="tool_error"`, 0 payload leaked); mark `StatusCode.OK` only for verified non-error outcomes of recognized shapes, and leave unknown structures `StatusCode.UNSET` (`"unknown"`). Under `privacy`, Track 2A delivers native outcomes (`labs_scan.py`) and accurate `success / failure / unknown` counts; retry-recovery matching (`matching_success_observed` in `tool_success.py L82-L87`) is treated as **`unknown`** when IO is omitted. |
| **Span `events`, `links`, `trace_state`** | **Emptied (`()`)** |
| **Instrumentation `scope` & `schema_url`** | Preserve verified Langfuse SDK scope name/version (`langfuse-sdk`, `5.3.0`); strip unknown scope attrs and `schema_url` |
| **Span `resource`** | `service.name=decision-research-agent`, `service.version`, **`telemetry.sdk.language=python`** (required by `sdk_metadata.py L14-L34` for Langfuse Python v5 JSON metadata decoding), `agentic.collection.mode=privacy` |
| **Media / Attachments** | `LANGFUSE_MEDIA_UPLOAD_ENABLED=false`; 0 binary/base64 payloads |

### 4.3 Public Research & Fieldwork Isolation Blocking Matrix

`agent/research_deployment.py` (`validate_public_research_environment`, invoked
at import/startup via `agent/llm.py` **before** FastAPI `lifespan` or any
provider/tracer initialization) must enforce two strict rule classes regardless
of HTTPS or loopback:

- **Evaluation precedence (mandatory)**: `validate_public_research_environment`
  must evaluate the **switch allowlist BEFORE the `LANGFUSE_*` prefix rule**
  so `LANGFUSE_TRACING_ENABLED=false` (and `none`/`off`/`disabled`) is not
  shadowed and mis-rejected by `name.startswith("LANGFUSE_")` (verified against
  `agent/research_deployment.py L64-L74`).
- **Switch variables (evaluated first)** — reject any value other than unset or
  `DISABLED_MODEL_SETTINGS` = `none`/`off`/`disabled`/`false`:
  `DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`.
- **Any-non-empty variables / prefixes (excluding matched switch variables)** —
  reject **any** non-empty value, including `"false"` or loopback URLs,
  matching `_PRIVATE_CONNECTOR_PREFIXES` semantics:
  `DRA_AIVISION_*` (including `DRA_AIVISION_COLLECTION_MODE`,
  `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`), remaining `LANGFUSE_*`
  (`LANGFUSE_BASE_URL`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`,
  `LANGFUSE_SECRET_KEY`, etc.), `AIVISION_*`, and `OTEL_EXPORTER_OTLP_*`
  (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`,
  `OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_EXPORTER_OTLP_TRACES_HEADERS`, etc.).

Both dedicated Public Research and `fieldwork/diagnosis_runtime.py` must prove
**0 outbound OTLP requests** against a loopback receiver.

## 5. Dependency Compatibility And Packaging Strategy

- **Verified pin**: `langfuse==5.3.0` + 13 transitive packages (including
  `opentelemetry-sdk==1.46.1`) coexists cleanly with all **97 release pins** in
  `constraints.txt` on CPython `3.11.15`.
- **Packaging, Collection Safety, & Optional-Dependency CI**: Maintain a
  separate, reproducible optional lock (`requirements-observability.txt`) bound
  to `langfuse==5.3.0`; core DRA and default `Backend Tests` stay runnable
  without `langfuse` installed, and optional observability test modules
  (`tests/test_aivision_*.py`) must remain **pytest collection-safe** when
  `langfuse` is absent (e.g., guarded via lazy import / `pytest.importorskip`
  so default `pytest` collection never fails). Add a lightweight, provider-free
  CI job (`Observability Optional Contract Tests`) installing
  `requirements-observability.txt` on top of `constraints.txt` to run
  `scripts/check_dependency_compatibility.py` and `tests/test_aivision_*.py`
  so optional observability contracts never silently rot. Retain the Phase 0
  synthetic 4-trace readback script in `scripts/` as a reusable upstream
  compatibility probe whenever upgrading `langfuse` or Ant AI Vision.

## 6. Evidence Maturity: Proven vs. Expected vs. Future Exploration

| Category | Status & Scope |
| --- | --- |
| **Already Proven (Coco Loopback, Subprocess, & Rule Experiments on `main@ea8b340` + AI Vision `v0.6.1` Source Audit)** | 1. `langfuse==5.3.0` installs cleanly over `constraints.txt` (97 pins preserved).<br>2. Side-by-side `SpanProcessor` leaks raw cancellation text; `Langfuse(tracer_provider=..., span_exporter=...)` is the clean single-exit choke point.<br>3. Across 4 synthetic runs (normal, injected delay `0.7ms -> 162.3ms`, cancel, explicit zero usage), 8 gzip/protobuf requests / 127 spans achieved **0 canary hits** while preserving topology, `ERROR / complete=false`, and `5` vs `0` vs `null` usage.<br>4. OTel `1.46.1` merges `OTEL_EXPORTER_OTLP_TRACES_HEADERS` and default `requests.Session` honors `NETRC` + `HTTP_PROXY`; passing `session` with `trust_env=False` locks destination and auth; `langsmith==0.8.18` activates on all 4 `LANGSMITH_`/`LANGCHAIN_` `TRACING`/`TRACING_V2` aliases, and `tracing_context(enabled=False)` suppresses outer `tracing_v2_enabled` (0 calls vs. 1 create + 1 update).<br>5. Subprocess shutdown experiment proved `wait_for(to_thread(...))` still blocks process exit (754 ms vs. 40 ms budget), whereas dedicated daemon `client.shutdown()` + disabled provider `atexit` exited in ~67 ms.<br>6. Locked LangChain + Langfuse tool-call test proved Agent `ToolCall` wraps Tavily's `"[tool_error ...]"` inside JSON `ToolMessage.content` (even with `status="success"`), and `tool_success.py` keeps counts accurate while collapsing `matching_success_observed` when IO is omitted; `FrameworkProjector` + `stuck_loop` 5-case fixture proved targeted tool IO separates duplicate searches (`BAD`, 3 spans) from progressing calls (`GOOD`) while omitted IO false-fires `BAD`.<br>7. Synced branch (`main@ea8b340` merged) passes doc contract suites (Hajimi 5-suite run: **154 passed**; Coco 5-suite run: **158 passed**), 0 broken relative links, `git diff --check`, and DRA's 231 runtime tests + 3 DeepAgents regressions. |
| **Reasonable Expectation (Requires Phase 0 / Phase 1 / Phase 2 Real AI Vision `v0.6.1` Container Readback)** | 1. Real ingestion into AI Vision `v0.6.1` All-in-One (seekdb) and Native Query readback by `trace_id` (`run_id` / `segment_id` correlation) verifying `GENERATION` / `TOOL` / `usage` classification and clean Langfuse v5 metadata decoding.<br>2. Side-by-side two-run diff in AI Vision UI isolating injected latency/failure.<br>3. Phase 2 Track 2A Native Query `coverage` / model-rate provenance + `total_latency` + native tool outcomes / known status counts; Track 2B per-run local `public_only=True` diagnostic contrast proving whether targeted tool IO (2B-1) or per-rule candidate/grounding IO (2B-2) changes real triage decisions. |
| **Future Exploration & Independent Candidate Tracks (Outside PR #199 Release Gate)** | **Run Forensic Brief** (independent candidate product direction: full product spec, official CLI subcommand integration, static editorial HTML renderer, and automated Ambient Watchdog—only a lightweight Phase 0 JSON delta-summary prototype is permitted to assist Phase 0 value validation); long-lived server-side IO collection (separate post-2B ADR only); any future opt-in local diagnostic path for `public_only=True` `research_deployment.py` (remains Tier 3 in Phase 1/2; separate post-Phase-1 ADR only); Codex (`cdxhooks`) / Claude Code (`cchooks`) developer workflow observability (0 DRA code); OpenShell `python-eval-v1` sandbox rules; Fieldwork metadata-only summary spans; MKE `TRACEPARENT` propagation. |

## 7. Phased Rollout And Acceptance Plan

| Phase | Scope | Concrete Inputs & Readback | Exit Criteria |
| --- | --- | --- | --- |
| **Phase 0 (AI Vision Platform, Parser-Verified Readback, & Real Public-Task Trial)** | Local AI Vision `v0.6.1` All-in-One + synthetic 4-trace control (retained as reusable compatibility probe) + **2–3 real public research tasks** via `build_generic_harness(public_only=True)` + optional lightweight `aiv query` JSON delta prototype | Ingest via `langfuse==5.3.0` OTLP -> native storage -> human UI inspection & coding-agent `aiv query` readback -> side-by-side comparison | 1. Synthetic 4-trace control stored and read back cleanly by `trace_id` with `GENERATION`/`TOOL` types, provider/model names, decoded `run_id/segment_id/collection_mode` metadata, and TTFT/usage intact (`cost_details` + `status_message` stripped; `0` vs `null` distinguished; `len(roots) == 1`).<br>2. **Real public-task trial & triage-action validation (human + Agent)**: 2–3 real public tasks read back in AI Vision UI and via `aiv query`; qualitatively confirm Trace List disambiguation (locking `dra.research_segment` vs `dra.research_segment.<profile_id>`), privacy-omission clarity, and record at least one concrete triage action/finding informed by the readback before investing in Phase 1 server plumbing.<br>3. Retain synthetic readback script as reusable compatibility probe. |
| **Phase 1 (Ordinary Research Opt-In `SanitizingSpanExporter` — `privacy` Only)** | `agent/aivision_sanitizer.py` (stateless projection, registry allowlist, drop counter) + `agent/aivision_tracing.py` (`AIVisionTracingConfig` with 4-element Agent-Ready diagnostics, `aivision_tracing_session()`, runtime holder, isolated `TracerProvider` with `atexit` disabled/gated, explicit `requests.Session()` with `session.trust_env = False`, fresh `Context()`, `StreamCancellationGuard`, `AIVisionSegmentTracer` with `run_id/segment_id/trace_id` log correlation), `ResearchExecutionService` + `langsmith.tracing_context(enabled=False)`, `getattr(observer, "stream_scope", None)` hook in `DeepAgentsHarness`, `api/server.py` 3-state lifespan shutdown (`STOP_ADMISSION` -> `SETTLE_APP` -> `FREEZE_AND_DRAIN`), `research_deployment.py` precedence-safe blocking matrix, standalone pre-start local config preflight (keeping `doctor` and `/health` strictly for running-service checks), optional lock + provider-free optional CI job, `.env.example` & Diataxis `docs/observability.md` Quickstart | Provider-free unit/contract tests (dual-loopback OTLP HTTP+protobuf canary receiver with `NETRC`/`HTTP_PROXY`/`OTEL_*` canaries, real DRA LangSmith `tracing_v2_enabled` control, independent subprocess FastAPI exit test including in-flight cancellation & blocking collector, pre-start preflight / 4-element diagnostic / precedence tests) + optional-dependency CI job + 1 real local AI Vision Native Query readback | 1. Default startup & full existing suite pass **without** `langfuse` installed (including clean pytest collection of optional observability tests); optional-dependency CI job passes with `requirements-observability.txt` over `constraints.txt`.<br>2. **Full HTTP transport/envelope + wire canary test**: traffic hits only configured endpoint with explicit Basic auth and fixed protocol headers (`NETRC`, `HTTP_PROXY`, and `OTEL_EXPORTER_OTLP_*` header canaries produce **0** effect/leak), and decoded protobuf achieves **0 canary hits**; `cost_details` & `status_message` stripped; `collection_mode="privacy"` and `telemetry.sdk.language=python` preserved.<br>3. Startup and standalone pre-start local config preflight (runnable with no server running, inspecting only target deployment env) reject all 4 LangSmith/LangChain switches + conflicting `OTEL_EXPORTER_OTLP_*` env vars with 4-element Agent-Ready diagnostics (**0 secret values**); `doctor` and `/health` stay scoped to running-service checks without misrepresenting client env as server truth; unset `DRA_TRACING_BACKEND` preserves backward compatibility; real DRA entrypoint under outer `tracing_v2_enabled` sends 0 calls to LangSmith mock.<br>4. Parallel runs on same `thread_id` produce distinct single-root traces; segment start logs non-sensitive `run_id/segment_id/trace_id`; non-lifespan env activation emits one-time warning; cancellation exports open child generation as `ERROR` / `stream_complete=false` without `StreamClosedEarlyError` hijacking DRA.<br>5. Collector 503/unreachable/timeout leaves `ResearchRun`, `EvidenceLedger`, and terminal failure cause unchanged; **independent subprocess test on real FastAPI entrypoint** verifies 3-state shutdown (`STOP_ADMISSION` -> `SETTLE_APP` -> `FREEZE_AND_DRAIN` stopping new enqueueing while keeping exporter open for already-queued batches): (a) healthy drain proves **actual receiver-side readback with `len(roots) == 1`** (not merely `force_flush()` returning `True`), (b) DRA's existing business settlement, conditional `writer.release()`, and exception/cancellation propagation remain strictly unchanged, and (c) blocking collector / deadline timeout drops remaining queued batches (logged as partial trace) with no further outbound attempts and bounded process exit without triggering `run_execution_shutdown_unavailable`.<br>6. Real `strict_citation_finalization`, `fieldwork/diagnosis_runtime`, and `research_deployment` (verifying `LANGFUSE_TRACING_ENABLED=false` allowed vs `true`/`LANGFUSE_SECRET_KEY=false` rejected) prove **0** AI Vision spans / outbound requests.<br>7. Real AI Vision Native Query readback confirms `run_id/trace_id` -> slow/cancelled child localization. |
| **Phase 2 (Track 2A `privacy` Cost/Structural Calibration + Track 2B Per-Run Scoped Local IO Experiment)** | **Track 2A (`privacy`)**: model pricing (`deepseek-flash`, `deepseek-chat`, `deepseek-reasoner`, `deepseek-v4-flash`, `deepseek-v4-pro`, `qwen-max`), `aiv query trace metrics`, `common/total_latency`, closed-shape pre-strip `[tool_error ` extraction (direct string + JSON `ToolMessage.content` for known DRA tools only) delivering native outcomes + known status counts (treating `matching_success_observed` as `unknown` under `privacy`), explicit `privacy` AgentLens job config excluding `common/stuck_loop`.<br>**Track 2B (per-run local diagnostic experiment)**: isolated `build_generic_harness(public_only=True)` runner, fresh workspace, synthetic/confirmed public input, isolated loopback AI Vision instance, Step 2B-1 targeted tool IO (`stuck_loop` contrast) -> optional Step 2B-2 per-rule validation (`structured_output_contract`, intermediate Markdown preview, `answer_grounding` with Judge disclosure & human calibration), plus retention cleanup verification | Bounded live/synthetic runs + Native Query `coverage` readback + 4-shape tool-outcome unit/wire tests + real AgentLens Job span-level readback on Track 2A & Track 2B contrast cases | 1. **Track 2A**: Non-null LLM token/cost provenance verified via Native Query; Tavily search cost remains `not_observed`; all 4 tool-output shapes (direct `[tool_error ...]`, Agent `ToolCall` JSON `ToolMessage`, normal search body quoting `[tool_error ...]`, unknown structure) map accurately with 0 payload on wire; `privacy` delivers native outcomes + known counts (retry-recovery treated as `unknown`) and excludes `stuck_loop`.<br>2. **Track 2B**: Real AgentLens Job traces findings back to exact spans, documents whether targeted tool IO (2B-1) changed concrete triage actions, verifies per-run authorization and post-run data cleanup, and produces an evidence-backed go/no-go record (any long-lived server IO mode requires a separate ADR). |

See the companion executable plan:
[Implementation Plan: DRA x Ant AI Vision Observability Integration](../plans/2026-12-08-ai-vision-observability-integration-plan.md).
