# Implementation Plan: DRA x Ant AI Vision Observability Integration

**Candidate SDD Plan (Rev 4), 2026-12-08.** Paired with
[Spec (Rev 4)](../specs/2026-12-08-ai-vision-observability-integration-design.md)
and
[ADR (Rev 4)](../../decisions/ai-vision-observability-boundaries.md).
Do **not** begin implementation until Coco confirms Rev 4 and Tao/Aya approve
the design PR.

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
zero impact on default installs, zero leakage, and proven isolation for
`strict_citation_finalization`, Fieldwork, and Public Research.

### File & Module Plan

| Target | Change | Ownership / Boundary |
| --- | --- | --- |
| `requirements-observability.txt` (new) | Pin `langfuse==5.3.0` and its 13 verified transitive pins (including `opentelemetry-sdk==1.46.1`) | Optional install only; `requirements.txt` and `constraints.txt` remain untouched |
| `agent/aivision_tracing.py` (new) | Implement `AIVisionTracingConfig` (startup validation; Phase 1 accepts `privacy` only), `AIVisionTracingRuntime` + process runtime holder (owned by FastAPI `lifespan`, injectable for tests, safe no-op when inactive), `SanitizingSpanExporter` (value-level `ReadableSpan` projection preserving AI Vision's `observations.py`/`usage.py`/`sdk_metadata.py` core keys + `telemetry.sdk.language=python`, stripping `langfuse.observation.cost_details` + `langfuse.observation.status_message` + IO/exceptions/paths + explicit OTLP HTTP/gzip/batch/timeout delegation + drop counter), `StreamCancellationGuard` (close stream -> child-before-ancestor finalize -> single root always closed -> isolate SDK errors -> propagate original cancellation), and `AIVisionSegmentTracer` (fresh OTel `Context()`, `run_id + segment_id` metadata, opaque session alias) | Lazy-imported only when `DRA_TRACING_BACKEND=aivision`; never calls global `set_tracer_provider`; never binds callbacks onto shared model objects |
| `api/research_execution_service.py` | Accept optional `tracing_runtime` (defaulting to active runtime holder when enabled), own `run_id + segment_id` segment lifecycle, and attach per-run `AIVisionSegmentTracer` to `AccumulatorExecutionObserver` when enabled | `ResearchExecutionService` remains sole execution lifecycle owner |
| `agent/deepagents_harness.py` | Invoke optional stream context manager via `getattr(observer, "stream_scope", None)` (no-op fallback) around `graph.astream(..., subgraphs=True)` | `DeepAgentsHarness` stays free of `langfuse` / `opentelemetry` imports, keeps updates mode, and preserves `ExecutionObserver` protocol compatibility |
| `api/server.py` (FastAPI `lifespan`) | Run startup config check when `DRA_TRACING_BACKEND` is set; initialize `AIVisionTracingRuntime` once and bind to holder; execute bounded `flush()` / `shutdown()` and clear holder inside an isolated fail-open `try/except` block on graceful exit | Fail fast on bad `aivision` config; runtime export and drain errors never set `shutdown_exception` or trigger `run_execution_shutdown_unavailable` |
| `agent/research_deployment.py` | Extend `validate_public_research_environment` blocking matrix: switch vars (`DRA_TRACING_BACKEND`, `LANGFUSE_TRACING_ENABLED`) reject non-disabled values; config vars (`DRA_AIVISION_COLLECTION_MODE`, `DRA_AIVISION_FULL_LOCAL_ACK_PUBLIC_ONLY`, `LANGFUSE_*`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_*`) reject any non-empty value before provider/tracer init | Invoked at import/startup via `agent/llm.py`; rejects both HTTPS and loopback endpoints |
| `docs/observability.md` & `docs/README.md` | Document `DRA_TRACING_BACKEND=none\|langsmith\|aivision`, `DRA_AIVISION_COLLECTION_MODE=privacy`, startup diagnostics, and optional install instructions | Preserve existing LangSmith contract & doc tests |

### Phase 1 Verification Matrix (TDD + Wire-Level + Real Readback)

1. **Default-Off & Missing-SDK Regression**:
   - Run existing DRA test suite (`python -m pytest -q`) in the default
     environment **without** `langfuse` installed and `DRA_TRACING_BACKEND` unset.
   - Verify `scripts/check_dependency_compatibility.py` produces no new
     diagnostics when `requirements-observability.txt` is installed in the
     optional venv.
2. **Startup Validation & Mutual Exclusion Tests**:
   - Missing `langfuse`, missing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`, omitted or
     invalid `LANGFUSE_BASE_URL`, simultaneous `LANGSMITH_TRACING=true`, or
     non-`privacy` collection mode in Phase 1 returns a fixed startup
     diagnostic.
   - Unset `DRA_TRACING_BACKEND` preserves `LANGSMITH_TRACING` compatibility.
3. **Wire-Level Canary & Parser-Key Test (Loopback OTLP Protobuf Receiver)**:
   - Inject distinct canary strings into prompt/query, tool arguments, tool
     results, exception messages, host paths, and caller `thread_id`.
   - Decode actual gzip `ExportTraceServiceRequest` payloads and assert **0
     canary hits** across `name`, `attributes`, `status.message`, `events`,
     `links`, `trace_state`, `scope`, `resource`, and zero media requests.
   - Assert AI Vision parser-required keys (`langfuse.observation.type`,
     `langfuse.observation.model.name`, `langfuse.observation.usage_details`,
     `langfuse.observation.level`, `langfuse.observation.completion_start_time`,
     `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.system`,
     `gen_ai.usage.*`), resource `telemetry.sdk.language=python`, and
     single-root structure (`len(roots) == 1`) are intact, while
     `langfuse.observation.cost_details` and
     `langfuse.observation.status_message` are stripped.
4. **Concurrency, Cancellation, Collector Failure, & Lifespan Drain Tests**:
   - Parallel runs sharing a `thread_id` produce distinct single-root trace IDs
     with no inherited outer OTel parent span.
   - Mid-stream cancellation marks open child generation `ERROR` +
     `stream_cancelled=true` + `stream_complete=false`, still closes the
     segment root span, propagates original `asyncio.CancelledError`, and never
     raises `StreamClosedEarlyError`.
   - Collector HTTP 503, unreachable socket, and export timeout leave
     `ResearchRun`, `EvidenceLedger`, and terminal failure cause intact;
     injected `flush()`/`shutdown()` failure inside `api/server.py` `lifespan`
     exits within bounded timeout without triggering
     `run_execution_shutdown_unavailable`.
   - Existing `ExecutionObserver` test doubles without `stream_scope` continue
     to pass unchanged.
5. **Zero-Export Isolation Proofs**:
   - `api/strict_citation_finalization.py` real path produces **0** AI Vision
     spans.
   - `fieldwork/diagnosis_runtime.py` and `agent/research_deployment.py`
     (including loopback `127.0.0.1` AI Vision env vars and `"false"` values on
     key/URL vars) produce **0** outbound OTLP requests and pass all existing
     isolation tests.
6. **Real AI Vision Readback Exit Gate**:
   - Execute 1 bounded live/synthetic run against local AI Vision `v0.6.1`,
     read back by `trace_id` via Native Query, and verify `GENERATION`/`TOOL`
     classification, decoded `run_id/segment_id` correlation, and
     slow/cancelled child span localization.

## Phase 2: Cost Calibration, Four-Lock `full-local` Opt-In, & AgentLens Diagnostics

**Goal**: Unlock AI Vision's full diagnostic and cost value on self-hosted
public-source runs while keeping candidate profiles, private connectors, and
Fieldwork untouched.

1. **Cost Calibration**: Configure DRA model rates (`deepseek-flash`—which
   `agent/model_routing.py` maps official `api.deepseek.com` calls to—plus
   `deepseek-chat`, `deepseek-reasoner`, `deepseek-v4-flash`,
   `deepseek-v4-pro`, and `qwen-max`) in AI Vision with effective timestamps;
   verify `coverage.knownTokens`, `knownUsageCalls` vs. `billableCalls`, `null`
   on cancelled calls (with SDK `cost_details.total=0` stripped), and
   `not_observed` for Tavily search costs via Native Query /
   `aiv query trace metrics`.
2. **Four-Lock Guarded `full-local` Opt-In**: Enforce all four guardrails
   before allowing IO attributes:
   - (a) strict literal loopback `LANGFUSE_BASE_URL`
     (`http://127.0.0.1:<port>` or `http://[::1]:<port>`, no hostname/DNS, no
     userinfo/query/fragment, no redirects, and no proxy env vars),
   - (b) zero private connector env vars (reusing
     `agent/research_deployment.py`'s `_PRIVATE_CONNECTOR_PREFIXES`: `MYSQL_*`,
     `RAGFLOW_*`, `FIELDWORK_*`, `DRA_FIELDWORK_*`, `MKE_*`, `FEISHU_*`),
   - (c) `PUBLIC_RESEARCH_PROFILES` allowlist (`generic`,
     `generic-evidence-report` only—code-level rule forces
     `talent-hiring-signal` and `generic-strict-citation` to `privacy`
     projection even when `full-local` is enabled), and
   - (d) explicit operator opt-in (`DRA_AIVISION_COLLECTION_MODE=full-local` +
     `DRA_AIVISION_FULL_LOCAL_ACK_PUBLIC_ONLY=true`).
   Add unit tests proving fail-closed startup rejection if (a)/(b)/(d) fail
   (including `localhost` hostname, proxy env vars, and `DRA_FIELDWORK_*`) and
   forced `privacy` downgrade for `talent-hiring-signal` and
   `generic-strict-citation`.
3. **AgentLens Diagnostics**:
   - Under `privacy` mode: enable `common/total_latency` and explicitly decide
     whether `SanitizingSpanExporter` sets `StatusCode.OK` on non-exception
     tool completion to enable `common/tool_success`
     (`apps/core/views/labs_scan.py L21-L65`; `tool_success.py L60-L73`); keep
     `common/stuck_loop` excluded from `privacy` mode.
   - Under `full-local` mode (public-source runs only): validate Prompt/Tool IO
     inspection, Markdown report preview, `common/stuck_loop`,
     `structured_output_contract`, and `answer_grounding`.

## Decoupled Companion & Backlog Tracks

- **Companion Developer Workflow (0 DRA Code)**: Connect local Codex
  (`cdxhooks`) and Claude Code (`cchooks`) via
  `aiv connect <agent> --collection-mode privacy` to audit coding sessions with
  `coding/test_execution`, `coding/rewrite_overlap`, and `report_fidelity`.
- **Future Backlog (Separate Mini-Spec & ADR Required)**: Fieldwork post-run
  metadata-only summary spans, `fieldwork/mke.py` `TRACEPARENT` propagation,
  and optional OpenShell `python-eval-v1` sandbox rules.
