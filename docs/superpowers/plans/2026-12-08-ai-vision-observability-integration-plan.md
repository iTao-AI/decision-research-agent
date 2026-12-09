# Implementation Plan: DRA x Ant AI Vision Observability Integration

**Candidate SDD Plan (Rev 5), 2026-12-09 (synced with `main@ea8b340`).** Paired
with [Spec (Rev 5)](../specs/2026-12-08-ai-vision-observability-integration-design.md)
and [ADR (Rev 5)](../../decisions/ai-vision-observability-boundaries.md).
Do **not** begin implementation until Coco completes final verification on Rev
5 and Tao/Aya approve the design PR.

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
zero impact on default installs, full HTTP-envelope + protobuf zero leakage,
single-budget bounded shutdown, and proven isolation for
`strict_citation_finalization`, Fieldwork, and Public Research.

### File & Module Plan

| Target | Change | Ownership / Boundary |
| --- | --- | --- |
| `requirements-observability.txt` (new) | Pin `langfuse==5.3.0` and its 13 verified transitive pins (including `opentelemetry-sdk==1.46.1`) | Optional install only; `requirements.txt` and `constraints.txt` remain untouched |
| `agent/aivision_tracing.py` (new) | Implement `AIVisionTracingConfig` (startup validation: `privacy`-only on ordinary server, explicit `LANGFUSE_BASE_URL`, mutual exclusion against all 4 `LANGSMITH_`/`LANGCHAIN_` `TRACING`/`TRACING_V2` switches + `LANGSMITH_OTEL_ENABLED`, rejection of conflicting `OTEL_EXPORTER_OTLP_*` env headers/endpoints), `AIVisionTracingRuntime` + process runtime holder (owned by FastAPI `lifespan`, injectable for tests, safe no-op when inactive, SDK `atexit` disabled/gated, single wall-clock shutdown budget), `SanitizingSpanExporter` (value-level `ReadableSpan` projection preserving AI Vision's `observations.py`/`usage.py`/`sdk_metadata.py` core keys + `telemetry.sdk.language=python`, stripping `langfuse.observation.cost_details` + `langfuse.observation.status_message` + IO/exceptions/paths + explicit OTLP HTTP/gzip/batch/timeout delegation + drop counter), `StreamCancellationGuard` (close stream -> child-before-ancestor finalize -> single root always closed -> isolate SDK errors -> propagate original cancellation), and `AIVisionSegmentTracer` (fresh OTel `Context()`, `run_id + segment_id` metadata, opaque session alias) | Lazy-imported only when `DRA_TRACING_BACKEND=aivision`; never calls global `set_tracer_provider`; never binds callbacks onto shared model objects |
| `api/research_execution_service.py` | Accept optional `tracing_runtime` (defaulting to active runtime holder when enabled), wrap active AI Vision runs in `langsmith.tracing_context(enabled=False)`, own `run_id + segment_id` segment lifecycle, and attach per-run `AIVisionSegmentTracer` to `AccumulatorExecutionObserver` when enabled | `ResearchExecutionService` remains sole execution lifecycle owner |
| `agent/deepagents_harness.py` | Invoke optional stream context manager via `getattr(observer, "stream_scope", None)` (no-op fallback) around `graph.astream(..., subgraphs=True)` | `DeepAgentsHarness` stays free of `langfuse` / `opentelemetry` imports, keeps updates mode, and preserves `ExecutionObserver` protocol compatibility |
| `api/server.py` (FastAPI `lifespan`) | Run startup config check when `DRA_TRACING_BACKEND` is set; initialize `AIVisionTracingRuntime` once and bind to holder; on exit follow strict order: (1) stop accepting spans & clear holder, (2) settle application tracked tasks & release SQLite writer lock per existing contract, (3) run bounded `flush()`/`shutdown()` under `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS` (default `2.0s`) inside an isolated fail-open `try/except (Exception, asyncio.TimeoutError)` | Fail fast on bad `aivision` config; telemetry slow-collector timeouts or drain errors drop remaining queued spans and never set `shutdown_exception` or trigger `run_execution_shutdown_unavailable` |
| `agent/research_deployment.py` | Extend `validate_public_research_environment` blocking matrix: switch vars (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) reject non-disabled values; prefix/config vars (`DRA_AIVISION_*`, `LANGFUSE_*`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_*`) reject any non-empty value before provider/tracer init | Invoked at import/startup via `agent/llm.py`; rejects both HTTPS and loopback endpoints |
| `docs/observability.md` & `docs/README.md` | Document `DRA_TRACING_BACKEND=none\|langsmith\|aivision`, `DRA_AIVISION_COLLECTION_MODE=privacy`, `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`, startup diagnostics, and optional install instructions | Preserve existing LangSmith contract & doc tests |

### Phase 1 Verification Matrix (TDD + Wire-Level + Real Readback)

1. **Default-Off & Missing-SDK Regression**:
   - Run existing DRA test suite (`python -m pytest -q`) in the default
     environment **without** `langfuse` installed and `DRA_TRACING_BACKEND` unset.
   - Verify `scripts/check_dependency_compatibility.py` produces no new
     diagnostics when `requirements-observability.txt` is installed in the
     optional venv.
2. **Startup Validation, Alias Mutual Exclusion, & OTel Env Rejection Tests**:
   - Missing `langfuse`, missing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`, omitted or
     invalid `LANGFUSE_BASE_URL`, non-`privacy` collection mode, **any** of
     `LANGSMITH_TRACING` / `LANGSMITH_TRACING_V2` / `LANGCHAIN_TRACING` /
     `LANGCHAIN_TRACING_V2` / `LANGSMITH_OTEL_ENABLED` enabled, or conflicting
     `OTEL_EXPORTER_OTLP_HEADERS` / `OTEL_EXPORTER_OTLP_TRACES_HEADERS` /
     `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`
     returns a fixed startup diagnostic.
   - Unset `DRA_TRACING_BACKEND` preserves existing LangSmith/LangChain switch
     compatibility; active `aivision` suppresses inherited `tracing_context`.
3. **Full HTTP Envelope + Wire-Level Canary & Parser-Key Test**:
   - Inject distinct canary strings into prompt/query, tool arguments, tool
     results, exception messages, host paths, caller `thread_id`, and ambient
     OTel header env vars.
   - Verify **target URL, HTTP headers, and decoded gzip
     `ExportTraceServiceRequest` protobuf** all achieve **0 canary hits**
     across `name`, `attributes`, `status.message`, `events`, `links`,
     `trace_state`, `scope`, `resource`, and zero media requests.
   - Assert AI Vision parser-required keys (`langfuse.observation.type`,
     `langfuse.observation.model.name`, `langfuse.observation.usage_details`,
     `langfuse.observation.level`, `langfuse.observation.completion_start_time`,
     `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.system`,
     `gen_ai.usage.*`), resource `telemetry.sdk.language=python`, and
     single-root structure (`len(roots) == 1`) are intact, while
     `langfuse.observation.cost_details` and
     `langfuse.observation.status_message` are stripped.
4. **Concurrency, Cancellation, Collector Failure, & Single-Budget Lifespan Shutdown Tests**:
   - Parallel runs sharing a `thread_id` produce distinct single-root trace IDs
     with no inherited outer OTel parent span.
   - Mid-stream cancellation marks open child generation `ERROR` +
     `stream_cancelled=true` + `stream_complete=false`, still closes the
     segment root span, propagates original `asyncio.CancelledError`, and never
     raises `StreamClosedEarlyError`.
   - Collector HTTP 503, unreachable socket, and export timeout leave
     `ResearchRun`, `EvidenceLedger`, and terminal failure cause intact.
   - Real `api/server.py` `lifespan` test against (a) a slow/blocking collector
     exceeding `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS` and (b) injected
     `flush()`/`shutdown()` exceptions proves application tracked tasks settle,
     SQLite writer lock releases cleanly, remaining spans drop cleanly within
     the single wall-clock budget (including SDK exit hooks), and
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
2. **Honest `common/tool_success` via Pre-Strip `[tool_error ...]` Classification**:
   - Because `tools/tavily_tools.py` (`L63-L69`) returns
     `"[tool_error code=... error_type=...] ..."` as a normal string without
     raising, `SanitizingSpanExporter` must **never** blindly mark non-exception
     tool spans `StatusCode.OK`.
   - Before stripping raw tool output, inspect DRA's closed `[tool_error `
     prefix: map matches to `StatusCode.ERROR` +
     `langfuse.observation.level="ERROR"` (`status.message="tool_error"`, 0 raw
     text leaked), reserve `StatusCode.OK` for verified non-error tool
     completions, and keep unrecognized return shapes `StatusCode.UNSET`
     (`"unknown"` per `labs_scan.py L21-L65`).
   - Verify with unit tests (including Tavily `[tool_error ...]` fixtures) and
     real AgentLens `common/tool_success` (`tool_success.py L60-L73`) readback.
3. **`privacy` AgentLens Job Profile**:
   - Enable `common/total_latency` and verified `common/tool_success`.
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
