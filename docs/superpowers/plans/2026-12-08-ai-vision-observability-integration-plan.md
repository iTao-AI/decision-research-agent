# Implementation Plan: DRA x Ant AI Vision Observability Integration

**SDD Plan (Rev 8 — Targeted Contract Refinement over Rev 7), 2026-12-09
(synced with `main@ea8b340`).** Paired with
[Spec (Rev 8)](../specs/2026-12-08-ai-vision-observability-integration-design.md)
and [ADR (Rev 8)](../../decisions/ai-vision-observability-boundaries.md).
Rev 6 was formally approved by Tao and Aya on 2026-12-09; Rev 8 incorporates
Coco's Rev 7 engineering review (enqueue-vs-export draining, unchanged business
shutdown semantics, standalone pre-start config preflight, collection-safe
optional tests, shared session authorization boundary, and Phase 0 triage
action validation) pending Coco & Aya targeted review. Implementation
has **not** started and awaits explicit authorization from Tao (Coco leads
engineering implementation; Hajimi performs independent review; Phase 0 real
AI Vision readback & public-task trial must pass before Phase 1).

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
   - Retain the synthetic 4-trace readback script in `scripts/` as a reusable
     upstream compatibility probe for future `langfuse` / AI Vision upgrades.
4. **Real Public-Task Trial & Human/Agent Diagnostic Validation (Before Phase 1)**:
   - Execute **2–3 real public research tasks** via
     `build_generic_harness(public_only=True)` into local AI Vision `v0.6.1`.
   - Validate real diagnostic workflows from both perspectives: human operator
     in AI Vision UI (qualitatively confirming Trace List disambiguation—locking
     whether root span stays `dra.research_segment` or uses closed enum
     `dra.research_segment.<profile_id>`—and `collection_mode="privacy"`
     clarity) and coding agent via `aiv query` CLI (optionally aided by a
     lightweight read-only JSON delta-summary prototype; full Run Forensic
     Brief remains an independent candidate track outside PR #199), documenting
     at least one concrete triage action or root-cause finding informed by the
     real readback before proceeding to Phase 1.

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
| `agent/aivision_sanitizer.py` (new) | Pure stateless projection layer: `SanitizingSpanExporter` (value-level `ReadableSpan` projection preserving AI Vision's `observations.py`/`usage.py`/`sdk_metadata.py` core keys + `collection_mode="privacy"` + resource `telemetry.sdk.language=python`, stripping `langfuse.observation.cost_details` + `langfuse.observation.status_message` + IO/exceptions/paths, bounded-size Track 2A extractor guard, drop counter with affected `run_id`/count logging, explicit `OTLPSpanExporter(session=...)` with `session.trust_env = False`) | Zero FastAPI / global-state coupling; trivially unit-tested in isolation |
| `agent/aivision_tracing.py` (new) | Runtime & lifecycle layer: `AIVisionTracingConfig` (startup validation + standalone pre-start local config preflight runnable before `api/server.py` starts, emitting 4-element Agent-Ready diagnostics: `code`, `offending_vars` names only / 0 secret values, `why`, `fix`; `privacy`-only on ordinary server, explicit `LANGFUSE_BASE_URL`, mutual exclusion against all 4 `LANGSMITH_`/`LANGCHAIN_` switches + `LANGSMITH_OTEL_ENABLED`, rejection of conflicting `OTEL_EXPORTER_OTLP_*` env vars), shared `aivision_tracing_session()` context manager + `AIVisionTracingRuntime` holder (strictly bounded to `privacy`-only ordinary Research and explicitly operator-authorized `public_only=True` Phase 0 / Track 2B runs—never weakening Tier 3 isolation; injectable for tests; safe no-op + one-time warning if env enabled outside `lifespan`; isolated provider `atexit` disabled/gated; 3-state monotonic process-exit shutdown separating new enqueue stop from queued-batch transmit via dedicated daemon cleanup), `StreamCancellationGuard`, and `AIVisionSegmentTracer` (fresh OTel `Context()`, `run_id + segment_id` metadata, non-sensitive root-start log line with `run_id/segment_id/trace_id/profile_id`, opaque session alias) | Lazy-imported only when `DRA_TRACING_BACKEND=aivision`; never calls global `set_tracer_provider`; never binds callbacks onto shared model objects |
| `api/research_execution_service.py` | Accept optional `tracing_runtime` (defaulting to active runtime holder when enabled), wrap active AI Vision runs in `langsmith.tracing_context(enabled=False)`, own `run_id + segment_id` segment lifecycle, and attach per-run `AIVisionSegmentTracer` to `AccumulatorExecutionObserver` when enabled | `ResearchExecutionService` remains sole execution lifecycle owner |
| `agent/deepagents_harness.py` | Invoke optional stream context manager via `getattr(observer, "stream_scope", None)` (no-op fallback) around `graph.astream(..., subgraphs=True)` | `DeepAgentsHarness` stays free of `langfuse` / `opentelemetry` imports, keeps updates mode, and preserves `ExecutionObserver` protocol compatibility |
| `api/server.py` (FastAPI `lifespan`) | Run startup config check when `DRA_TRACING_BACKEND` is set; initialize `AIVisionTracingRuntime` once via `aivision_tracing_session()` and bind to holder; on exit follow strict 3-state order: (1) `STOP_ADMISSION` (clear holder so new runs cannot attach tracers while in-flight tracers may still close spans), (2) `SETTLE_APP` (execute existing worker/task settlement, conditional SQLite `writer.release()`, and exact exception/cancellation propagation at `L410-L465` strictly unchanged), (3) `FREEZE_AND_DRAIN` (inside isolated fail-open `try/except` that never masks Step 2 business exceptions, stop new span enqueueing while keeping `SanitizingSpanExporter` open to transmit already-queued batches under single monotonic deadline `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`, default `2.0s`, via dedicated daemon cleanup with provider `atexit` disabled/gated; drop remaining batches and halt outbound only on deadline expiry) | Fail fast on bad `aivision` config; business settlement/writer-release/exception semantics stay strictly unchanged; healthy drain verified by receiver-side readback (`len(roots) == 1`); timeout/error drops treated as partial traces and never trigger `run_execution_shutdown_unavailable` |
| `agent/research_deployment.py` | Extend `validate_public_research_environment` blocking matrix with explicit precedence: evaluate switch allowlist (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) **before** `LANGFUSE_*` prefix so `LANGFUSE_TRACING_ENABLED=false` is allowed while `true` and all other non-empty `DRA_AIVISION_*`, `LANGFUSE_*`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_*` values (including `"false"` and loopback URLs) are rejected before provider/tracer init | Invoked at import/startup via `agent/llm.py`; prevents prefix shadowing of `LANGFUSE_TRACING_ENABLED=false` |
| Pre-start local config preflight & `.env.example` | Expose a standalone pre-start local config preflight runnable **before `api/server.py` starts**, inspecting only the target deployment env's config, optional SDK availability, and env conflicts (**0 secret values**; exact CLI flag/entrypoint form left to implementation); add grouped AI Vision section to `.env.example` documenting `DRA_TRACING_BACKEND` alongside protocol `LANGFUSE_*` vars | Existing `tools/decision_research_agent_tool.py doctor` and `/health` remain strictly for running-service checks (never misrepresenting client env as server truth); zero public `ResearchRun` API schema changes |
| `.github/workflows/ci.yml` | Add lightweight provider-free `Observability Optional Contract Tests` job installing `requirements-observability.txt` over `constraints.txt` to run `scripts/check_dependency_compatibility.py` and `tests/test_aivision_*.py` | Keeps default `Backend Tests` `langfuse`-free while preventing silent drift on optional observability contracts |
| `docs/observability.md` & `docs/README.md` | Organize `docs/observability.md` with concise copy-paste Quickstart, env-var Reference (`DRA_TRACING_BACKEND=none\|langsmith\|aivision`, `DRA_AIVISION_COLLECTION_MODE=privacy`, `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS`), 4-element startup diagnostics, and privacy-boundary Explanation | Preserve existing LangSmith contract & doc tests |

### Phase 1 Verification Matrix (TDD + Wire-Level + Subprocess + Real Readback)

1. **Default-Off & Missing-SDK Regression**:
   - Run existing DRA test suite (`python -m pytest -q`) in the default
     environment **without** `langfuse` installed and `DRA_TRACING_BACKEND` unset,
     confirming optional observability test files (`tests/test_aivision_*.py`)
     are **pytest collection-safe** when `langfuse` is absent.
   - Verify `scripts/check_dependency_compatibility.py` and
     `tests/test_aivision_*.py` pass in the provider-free
     `Observability Optional Contract Tests` CI job (`requirements-observability.txt`
     installed over `constraints.txt`).
2. **Startup Validation, Alias Mutual Exclusion, & LangSmith Control Tests**:
   - Missing `langfuse`, missing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`, omitted or
     invalid `LANGFUSE_BASE_URL`, non-`privacy` collection mode, **any** of
     `LANGSMITH_TRACING` / `LANGSMITH_TRACING_V2` / `LANGCHAIN_TRACING` /
     `LANGCHAIN_TRACING_V2` / `LANGSMITH_OTEL_ENABLED` enabled, or conflicting
     `OTEL_EXPORTER_OTLP_HEADERS` / `OTEL_EXPORTER_OTLP_TRACES_HEADERS` /
     `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`
     returns a 4-element Agent-Ready startup diagnostic (`code`,
     `offending_vars` names only—**0 secret values**, `why`, `fix`); verify the
     standalone pre-start local config preflight runs **with no server running**
     and reports only target deployment env config/SDK/conflicts with **0 secret
     values** (while `doctor` and `/health` stay scoped to running-service
     checks); verify non-lifespan `run_deep_agent` with
     `DRA_TRACING_BACKEND=aivision` emits a one-time structured warning rather
     than silently no-oping.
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
     a healthy drain with an in-flight streaming run cancelled during graceful
     `lifespan` exit (proving 3-state `STOP_ADMISSION` -> `SETTLE_APP` ->
     `FREEZE_AND_DRAIN` stops new enqueueing while keeping the exporter open
     for already-queued batches, verified by **actual receiver-side readback
     with `len(roots) == 1`** rather than `force_flush()` return value alone),
     (b) a blocking/slow collector exceeding
     `DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS` (with SDK exit hooks exercised),
     (c) injected `flush()`/`shutdown()` exceptions, and (d) business-path
     `shutdown_exception` / `release_writer` controls proves: DRA's existing
     business settlement, conditional `writer.release()`, and exception
     propagation stay strictly unchanged; queued batches drop on monotonic
     deadline (logged as partial trace) with no further outbound attempts;
     actual **process exit** completes within budget; and telemetry cleanup
     never triggers `run_execution_shutdown_unavailable`.
   - Existing `ExecutionObserver` test doubles without `stream_scope` continue
     to pass unchanged.
5. **Zero-Export Isolation Proofs**:
   - `api/strict_citation_finalization.py` real path produces **0** AI Vision
     spans.
   - `fieldwork/diagnosis_runtime.py` and `agent/research_deployment.py`
     (verifying switch-before-prefix precedence: `LANGFUSE_TRACING_ENABLED=false`
     allowed vs. `LANGFUSE_TRACING_ENABLED=true`, `LANGFUSE_SECRET_KEY=false`,
     loopback `127.0.0.1` AI Vision env vars, `DRA_AIVISION_*`, and
     `OTEL_EXPORTER_OTLP_*` all rejected) produce **0** outbound OTLP requests
     and pass all existing isolation tests.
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
   - Add unit + wire tests covering all four shapes plus malformed/oversized
     payloads: (a) direct tool call returning `[tool_error ...]`, (b) Agent
     `ToolCall` JSON `ToolMessage` with `status="success"` and `content`
     starting with `[tool_error ...]`, (c) normal search result quoting
     `[tool_error ...]` in body text (must not become `ERROR`), and (d) unknown,
     malformed JSON, content-block list, or oversized output structures (bounded
     inspection guard -> `UNSET`, no thread stall).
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
- **Independent Candidate Product Track (Outside PR #199 Scope)**: **Run
  Forensic Brief** (full product spec, official CLI subcommand integration,
  static editorial HTML renderer, and automated Ambient Watchdog)—kept
  explicitly independent from PR #199 so Phase 1 stays tightly scoped (only an
  optional lightweight Phase 0 JSON delta-summary prototype is permitted to
  assist Phase 0 value validation).
- **Future Backlog (Separate Mini-Spec & ADR Required)**: Any future opt-in
  local diagnostic path for `public_only=True` `research_deployment.py`,
  Fieldwork post-run metadata-only summary spans, `fieldwork/mke.py`
  `TRACEPARENT` propagation, and optional OpenShell `python-eval-v1` sandbox
  rules.
