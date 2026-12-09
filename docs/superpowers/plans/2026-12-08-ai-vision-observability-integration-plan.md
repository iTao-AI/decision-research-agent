# Implementation Plan: DRA x Ant AI Vision Observability Integration

**Approved SDD Plan (Rev 6), 2026-12-09 (synced with `main@ea8b340`).** Paired
with [Spec (Rev 6)](../specs/2026-12-08-ai-vision-observability-integration-design.md)
and [ADR (Rev 6)](../../decisions/ai-vision-observability-boundaries.md).
Reviewed by Coco and formally approved by Tao and Aya on 2026-12-09.
Implementation has **not** started and awaits explicit authorization from Tao
(Coco leads engineering implementation; Hajimi performs independent review;
Phase 0 real AI Vision readback must pass before Phase 1).

## Phase 0: AI Vision v0.6.1 Platform & Parser-Verified Readback Baseline

**Goal**: Prove real end-to-end ingestion, `GENERATION`/`TOOL` classification,
Langfuse v5 metadata decoding, single-root `FrameworkProjector` compatibility,
Native Query readback by `trace_id`, and side-by-side run comparison on a real
self-hosted AI Vision `v0.6.1` instance before writing DRA runtime code.

1. **Deploy AI Vision `v0.6.1` All-in-One** on a Linux x86-64 or ARM64 host
   (Docker + embedded seekdb), create a Personal Space, SpaceKey (`sk-aiv-...`),
   and an Agent project (`decision-research-agent-dev`), and configure `aiv` CLI
   credentials.
2. **Run a 4-trace synthetic baseline** using `langfuse==5.3.0` +
   `SanitizingSpanExporter` prototype (preserving `langfuse.observation.type`,
   `langfuse.observation.model.name`, `langfuse.observation.usage_details`,
   `langfuse.observation.level`, `langfuse.observation.completion_start_time`,
   `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.system`,
   `gen_ai.request/response.model`, `gen_ai.usage.*`, and resource
   `telemetry.sdk.language=python`, while stripping
   `langfuse.observation.cost_details` and
   `langfuse.observation.status_message`) + `build_generic_harness`
   (`astream(..., subgraphs=True)`):
   - Trace 1: normal completion with reported token usage.
   - Trace 2: same prompt with an artificially delayed child model/tool call.
   - Trace 3: mid-stream `asyncio.CancelledError` leaving an open child
     generation (`ERROR` / `stream_complete=false`, missing usage) while still
     closing the single segment root span.
   - Trace 4: explicit zero-usage response.
3. **Readback & Exit Gate**:
   - Query each `trace_id` via AI Vision Native Query / `aiv query trace get <id> --format json`.
   - Confirm `GENERATION`/`TOOL` observation types, provider/model names, TTFT,
     decoded `run_id/segment_id` trace metadata, and single-root structure
     (`len(roots) == 1`) survive `SanitizingSpanExporter` projection, and no
     SDK `cost_details.total=0` placeholder or raw `status_message` is stored
     on Trace 3.
   - Confirm side-by-side trace diff in AI Vision UI isolates the delayed child
     span in Trace 2 and the cancelled generation in Trace 3.
   - Confirm Native Query distinguishes `0` (Trace 4) from `null` (Trace 3).

## Phase 1: Ordinary Research Opt-In `SanitizingSpanExporter` (`privacy` Only)

**Goal**: Deliver production-safe, opt-in self-hosted observability for ordinary
Research (`generic`, `generic-strict-citation` harness segment only,
`generic-evidence-report`, `talent-hiring-signal`) in `privacy`-only mode with
zero impact on default installs, full HTTP-transport/envelope + protobuf zero
leakage (`trust_env=False`), monotonic process-exit shutdown budget, and proven
isolation for `strict_citation_finalization`, Fieldwork, and Public Research.

### File & Module Plan

| Target | Change | Ownership / Boundary |
| --- | --- | --- |
| `requirements-observability.txt` (new) | Pin `langfuse==5.3.0` and its 13 verified transitive pins (including `opentelemetry-sdk==1.46.1`) | Optional install only; `requirements.txt` and `constraints.txt` remain untouched |
| `agent/aivision_tracing.py` (new) | Implement `AIVisionTracingConfig` (startup validation: `privacy`-only on ordinary server, explicit `LANGFUSE_BASE_URL`, mutual exclusion against all 4 `LANGSMITH_`/`LANGCHAIN_` `TRACING`/`TRACING_V2` switches + `LANGSMITH_OTEL_ENABLED`, rejection of conflicting `OTEL_EXPORTER_OTLP_*` env headers/endpoints), `AIVisionTracingRuntime` + process runtime holder (owned by FastAPI `lifespan`, injectable for tests, safe no-op when inactive, isolated provider `atexit` disabled/gated, monotonic process-exit shutdown via dedicated daemon cleanup—never relying on `asyncio`'s default executor), `SanitizingSpanExporter` (value-level `ReadableSpan` projection preserving AI Vision's `observations.py`/`usage.py`/`sdk_metadata.py` core keys + `telemetry.sdk.language=python`, stripping `langfuse.observation.cost_details` + `langfuse.observation.status_message` + IO/exceptions/paths + explicit `OTLPSpanExporter(session=...)` with `session.trust_env = False` delegation + drop counter), `StreamCancellationGuard` (close stream -> child-before-ancestor finalize -> single root always closed -> isolate SDK errors -> propagate original cancellation), and `AIVisionSegmentTracer` (fresh OTel `Context()`, `run_id + segment_id` metadata, opaque session alias) | Lazy-imported only when `DRA_TRACING_BACKEND=aivision`; never calls global `set_tracer_provider`; never binds callbacks onto shared model objects |
| `api/research_execution_service.py` | Accept optional `tracing_runtime` (defaulting to active runtime holder when enabled), wrap active AI Vision runs in `langsmith.tracing_context(enabled=False)`, own `run_id + segment_id` segment lifecycle, and attach per-run `AIVisionSegmentTracer` to `AccumulatorExecutionObserver` when enabled | `ResearchExecutionService` remains sole execution lifecycle owner |
| `agent/deepagents_harness.py` | Invoke optional stream context manager via `getattr(observer, "stream_scope", None)` (no-op fallback) around `graph.astream(..., subgraphs=True)` | `DeepAgentsHarness` stays free of `langfuse` / `opentelemetry` imports, keeps updates mode, and preserves `ExecutionObserver` protocol compatibility |
| `api/server.py` (FastAPI `lifespan`) | Run startup config check when `DRA_TRACING_BACKEND` is set; initialize `AIVisionTracingRuntime` once and bind to holder; on exit follow strict order: (1) stop accepting spans & clear holder, (2) settle application tracked tasks & release SQLite writer lock per existing contract, (3) run remaining batch drain + public `client.shutdown()` under a single monotonic deadline (`DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`, default `2.0s`) via isolated daemon cleanup (provider `atexit` disabled/gated) inside fail-open `try/except` | Fail fast on bad `aivision` config; telemetry slow-collector timeouts or drain errors drop remaining queued batches with no new outbound attempts, never block process exit, and never set `shutdown_exception` or trigger `run_execution_shutdown_unavailable` |
| `agent/research_deployment.py` | Extend `validate_public_research_environment` blocking matrix: switch vars (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) reject non-disabled values; prefix/config vars (`DRA_AIVISION_*`, `LANGFUSE_*`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_*`) reject any non-empty value before provider/tracer init | Invoked at import/startup via `agent/llm.py`; rejects both HTTPS and loopback endpoints |
| `docs/observability.md` & `docs/README.md` | Document `DRA_TRACING_BACKEND=none\|langsmith\|aivision`, `DRA_AIVISION_COLLECTION_MODE=privacy`, `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`, startup diagnostics, and optional install instructions | Preserve existing LangSmith contract & doc tests |

### Phase 1 Verification Matrix (TDD + Wire-Level + Subprocess + Real Readback)

1. **Default-Off & Missing-SDK Regression**:
   - Run existing DRA test suite (`python -m pytest -q`) in the default
     environment **without** `langfuse` installed and `DRA_TRACING_BACKEND` unset.
   - Verify `scripts/check_dependency_compatibility.py` produces no new
     diagnostics when `requirements-observability.txt` is installed in the
     optional venv.
2. **Startup Validation, Alias Mutual Exclusion, & LangSmith Control Tests**:
   - Missing `langfuse`, missing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`, omitted or
     invalid `LANGFUSE_BASE_URL`, non-`privacy` collection mode, **any** of
     `LANGSMITH_TRACING` / `LANGSMITH_TRACING_V2` / `LANGCHAIN_TRACING` /
     `LANGCHAIN_TRACING_V2` / `LANGSMITH_OTEL_ENABLED` enabled, or conflicting
     `OTEL_EXPORTER_OTLP_HEADERS` / `OTEL_EXPORTER_OTLP_TRACES_HEADERS` /
     `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`
     returns a fixed startup diagnostic.
   - Unset `DRA_TRACING_BACKEND` preserves existing LangSmith/LangChain switch
     compatibility; real DRA entrypoint wrapped in outer `tracing_v2_enabled`
     sends **0** create/update calls to a mock LangSmith client when `aivision`
     is active.
3. **Full HTTP Transport/Envelope + Wire-Level Canary & Parser-Key Test**:
   - Inject distinct canary strings into prompt/query, tool arguments, tool
     results, exception messages, host paths, caller `thread_id`, synthetic
     `NETRC`, synthetic `HTTP_PROXY` (dual-loopback proxy trap), and ambient
     OTel header env vars.
   - Verify traffic reaches **only** the configured receiver (0 hits on proxy),
     with explicit Basic auth untouched by `NETRC`, fixed protocol headers only
     (0 leaked `OTEL_EXPORTER_OTLP_*` headers), and decoded gzip
     `ExportTraceServiceRequest` protobuf achieving **0 canary hits** across
     `name`, `attributes`, `status.message`, `events`, `links`, `trace_state`,
     `scope`, `resource`, and zero media requests.
   - Assert AI Vision parser-required keys (`langfuse.observation.type`,
     `langfuse.observation.model.name`, `langfuse.observation.usage_details`,
     `langfuse.observation.level`, `langfuse.observation.completion_start_time`,
     `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.system`,
     `gen_ai.usage.*`), resource `telemetry.sdk.language=python`, and
     single-root structure (`len(roots) == 1`) are intact, while
     `langfuse.observation.cost_details` and
     `langfuse.observation.status_message` are stripped.
4. **Concurrency, Cancellation, Collector Failure, & Subprocess Process-Exit Tests**:
   - Parallel runs sharing a `thread_id` produce distinct single-root trace IDs
     with no inherited outer OTel parent span.
   - Mid-stream cancellation marks open child generation `ERROR` +
     `stream_cancelled=true` + `stream_complete=false`, still closes the
     segment root span, propagates original `asyncio.CancelledError`, and never
     raises `StreamClosedEarlyError`.
   - Collector HTTP 503, unreachable socket, and export timeout leave
     `ResearchRun`, `EvidenceLedger`, and terminal failure cause intact.
   - **Independent subprocess test on the real FastAPI entrypoint** against (a)
     a blocking/slow collector exceeding `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`
     (with SDK exit hooks exercised) and (b) injected `flush()`/`shutdown()`
     exceptions proves: SQLite writer lock is cleanly re-acquirable, queued
     batches drop on monotonic deadline with no further outbound attempts,
     actual **process exit** completes within budget, and
     `run_execution_shutdown_unavailable` is never raised.
   - Existing `ExecutionObserver` test doubles without `stream_scope` continue
     to pass unchanged.
5. **Zero-Export Isolation Proofs**:
   - `api/strict_citation_finalization.py` real path produces **0** AI Vision
     spans.
   - `fieldwork/diagnosis_runtime.py` and `agent/research_deployment.py`
     (including loopback `127.0.0.1` AI Vision env vars, `DRA_AIVISION_*`,
     `OTEL_EXPORTER_OTLP_*`, and `"false"` values on key/URL vars) produce
     **0** outbound OTLP requests and pass all existing isolation tests.
6. **Real AI Vision Readback Exit Gate**:
   - Execute 1 bounded live/synthetic run against local AI Vision `v0.6.1`,
     read back by `trace_id` via Native Query, and verify `GENERATION`/`TOOL`
     classification, decoded `run_id/segment_id` correlation, and
     slow/cancelled child span localization.

## Phase 2: Two-Track Calibration & Scoped Local Diagnostic Experiment

**Goal**: Maximize diagnostic and cost value on `privacy` mode first (Track
2A), then evaluate IO-dependent AgentLens rules through an isolated, per-run
local diagnostic experiment (Track 2B) before deciding whether any long-lived
server IO mode is warranted.

### Track 2A: Zero-Leak Production Upgrades on `privacy` Mode

1. **Cost Calibration**: Configure DRA model rates (`deepseek-flash`—which
   `agent/model_routing.py` maps official `api.deepseek.com` calls to—plus
   `deepseek-chat`, `deepseek-reasoner`, `deepseek-v4-flash`,
   `deepseek-v4-pro`, and `qwen-max`) in AI Vision with effective timestamps;
   verify `coverage.knownTokens`, `knownUsageCalls` vs. `billableCalls`, `null`
   on cancelled calls (with SDK `cost_details.total=0` stripped), and
   `not_observed` for Tavily search costs via Native Query /
   `aiv query trace metrics`.
2. **Closed-Shape Tool Outcomes under `privacy` (Native Outcomes + Known Counts)**:
   - Because `tools/tavily_tools.py` (`L63-L69`) returns
     `"[tool_error code=... error_type=...] ..."` as a string and Agent
     `ToolCall` wraps it inside JSON `ToolMessage.content` (even when
     `ToolMessage.status == "success"`), `SanitizingSpanExporter` must
     **never** blindly mark non-exception tool spans `StatusCode.OK`.
   - Restrict pre-strip extraction strictly to **known DRA tools and known SDK
     shapes**: extract top-level string output OR unpack recognized JSON
     `ToolMessage.content`, anchor the closed `"[tool_error "` prefix at the
     start (never matching body text that quotes the phrase in normal search
     results), map matches to `StatusCode.ERROR` +
     `langfuse.observation.level="ERROR"` (`status.message="tool_error"`, 0
     payload on wire), mark `StatusCode.OK` only for verified non-error
     outcomes of recognized shapes, and leave unknown structures
     `StatusCode.UNSET` (`"unknown"` per `labs_scan.py L21-L65`).
   - Add unit + wire tests covering all four shapes: (a) direct tool call
     returning `[tool_error ...]`, (b) Agent `ToolCall` JSON `ToolMessage` with
     `status="success"` and `content` starting with `[tool_error ...]`, (c)
     normal search result quoting `[tool_error ...]` in body text (must not
     become `ERROR`), and (d) unknown output structure (`UNSET`).
   - Deliver **native outcomes (`labs_scan.py`) and accurate
     `success / failure / unknown` counts** under `privacy`; treat AgentLens
     `matching_success_observed` retry-recovery verdicts
     (`tool_success.py L82-L87`) as **`unknown`** when IO is omitted, enabling
     recovery-judgment diagnostics only where argument-aware semantics are
     guaranteed.
3. **`privacy` AgentLens Job Profile**:
   - Enable `common/total_latency` and verified native outcome / count metrics.
   - Explicitly **exclude `common/stuck_loop`** from `privacy`-mode AgentLens
     job configs so omitted IO never triggers false `BAD` alerts.

### Track 2B: Per-Run Ephemeral Scoped Local Diagnostic Experiment (No Always-On Server Flag)

1. **Isolated Local Diagnostic Harness**:
   - Build an operator-triggered local diagnostic script/runner (outside the
     ordinary server's persistent env flags) that constructs
     `build_generic_harness(public_only=True)` (physically removing MySQL
     `database_query` and RAGFlow `knowledge_base` from the graph, while
     dedicated `agent/research_deployment.py` stays at 0 export), uses a fresh
     workspace and synthetic or operator-confirmed public input, targets an
     isolated loopback AI Vision instance/project, and enforces explicit
     post-run data/diagnosis cleanup.
2. **Step 2B-1 — Targeted Tool IO Contrast (`common/stuck_loop`)**:
   - Run the same controlled test cases (duplicate search loop vs. varied-arg
     or progressing searches) in `privacy` mode vs. targeted-tool-IO mode
     (retaining only selected `internet_search` arguments and bounded result
     summaries—no full prompts or final prose).
   - Verify real AgentLens Job execution traces findings back to exact spans
     and record whether the extra signal changes concrete triage actions. If
     Step 2B-1 is sufficient, stop at targeted tool IO.
3. **Step 2B-2 — Per-Rule Candidate/Context IO Validation (Optional Follow-On)**:
   - Evaluate each remaining rule independently before expanding collection:
     - `structured_output_contract`: verify whether
       `attributes.aivision.request.output` + `.encoding="json"`
       (`specialist_materials.py L241-L278`) maps cleanly to
       `/workspace/research-findings.json` rather than final prose.
     - Markdown preview: assess only for intermediate-artifact debugging
       (delivered reports are already inspectable via DRA artifacts).
     - `answer_grounding`: evaluate last as a standalone check with explicit
       Judge endpoint disclosure, secondary-processing boundary, and
       human-labeled calibration.
4. **Promotion Gate**:
   - Document per-run authorization, concurrent batch isolation, storage
     capacity, and retention cleanup findings. Any future long-lived server IO
     mode requires a **separate ADR** approved by Tao and Aya.

## Decoupled Companion & Backlog Tracks

- **Companion Developer Workflow (0 DRA Code)**: Connect local Codex
  (`cdxhooks`) and Claude Code (`cchooks`) via
  `aiv connect <agent> --collection-mode privacy` to audit coding sessions with
  `coding/test_execution`, `coding/rewrite_overlap`, and `report_fidelity`.
- **Future Backlog (Separate Mini-Spec & ADR Required)**: Fieldwork post-run
  metadata-only summary spans, `fieldwork/mke.py` `TRACEPARENT` propagation,
  and optional OpenShell `python-eval-v1` sandbox rules.
