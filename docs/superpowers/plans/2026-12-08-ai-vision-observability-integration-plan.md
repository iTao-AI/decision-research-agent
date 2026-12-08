# Implementation Plan: DRA x Ant AI Vision Observability Integration

**Candidate SDD Plan, 2026-12-08.** Paired with
[Spec (Rev 3)](../specs/2026-12-08-ai-vision-observability-integration-design.md)
and
[ADR (Rev 3)](../../decisions/ai-vision-observability-boundaries.md).
Do **not** begin implementation until Tao and Aya approve the design PR.

## Phase 0: AI Vision v0.6.1 Platform & Synthetic Readback Baseline

**Goal**: Prove real end-to-end ingestion, Native Query readback by `trace_id`,
and side-by-side run comparison on a real self-hosted AI Vision `v0.6.1`
instance before writing DRA runtime code.

1. **Deploy AI Vision `v0.6.1` All-in-One** on a Linux x86-64 or ARM64 host
   (Docker + embedded seekdb), create a Personal Space, SpaceKey (`sk-aiv-...`),
   and an Agent project (`decision-research-agent-dev`), and configure `aiv` CLI
   credentials.
2. **Run a 4-trace synthetic baseline** using `langfuse==5.3.0` +
   `SanitizingSpanExporter` prototype + `build_generic_harness` (`astream(..., subgraphs=True)`):
   - Trace 1: normal completion with reported token usage.
   - Trace 2: same prompt with an artificially delayed child model/tool call.
   - Trace 3: mid-stream `asyncio.CancelledError` leaving an open child
     generation (`ERROR` / `stream.complete=false`, missing usage).
   - Trace 4: explicit zero-usage response.
3. **Readback & Exit Gate**:
   - Query each `trace_id` via AI Vision Native Query / `aiv query trace get <id> --format json`.
   - Confirm side-by-side trace diff in AI Vision UI isolates the delayed child
     span in Trace 2 and the cancelled generation in Trace 3.
   - Confirm Native Query distinguishes `0` (Trace 4) from `null` (Trace 3).

## Phase 1: Ordinary Research Opt-In `SanitizingSpanExporter`

**Goal**: Deliver production-safe, opt-in self-hosted observability for ordinary
Research (`generic`, `generic-evidence-report`, `talent-hiring-signal`) with
zero impact on default installs, zero leakage in `privacy` mode, and proven
isolation for `strict_citation_finalization`, Fieldwork, and Public Research.

### File & Module Plan

| Target | Change | Ownership / Boundary |
| --- | --- | --- |
| `requirements-observability.txt` (new) | Pin `langfuse==5.3.0` and its 13 verified transitive pins (including `opentelemetry-sdk==1.46.1`) | Optional install only; `requirements.txt` and `constraints.txt` remain untouched |
| `agent/aivision_tracing.py` (new) | Implement `AIVisionTracingConfig` (startup validation), `SanitizingSpanExporter` (value-level 5-surface `ReadableSpan` projection + explicit OTLP HTTP/gzip/batch/timeout delegation + drop counter), `StreamCancellationGuard` (close stream -> child-before-ancestor finalize -> isolate SDK errors -> propagate original cancellation), and `AIVisionSegmentTracer` (fresh OTel `Context()`, `run_id + segment_id` metadata, opaque session alias) | Lazy-imported only when `DRA_TRACING_BACKEND=aivision`; never sets global OTel `TracerProvider`; never binds callbacks onto shared model objects |
| `api/research_execution_service.py` | Own trace backend selection and `run_id + segment_id` lifecycle; attach per-run `AIVisionSegmentTracer` to `AccumulatorExecutionObserver` when enabled | `ResearchExecutionService` remains sole lifecycle owner |
| `agent/deepagents_harness.py` | Accept optional `observer.stream_scope(...)` context manager around `graph.astream(..., subgraphs=True)` (no-op by default) | `DeepAgentsHarness` stays free of `langfuse` / `opentelemetry` imports and keeps updates mode |
| `api/server.py` (FastAPI lifespan) | Run startup config check when `DRA_TRACING_BACKEND` is set; build isolated `TracerProvider` once; execute bounded `flush()` / `shutdown()` on graceful exit | Fail fast on bad `aivision` config; runtime export errors stay fail-open |
| `agent/research_deployment.py` | Extend `validate_public_research_environment` blocking matrix (`DRA_TRACING_BACKEND`, `DRA_AIVISION_COLLECTION_MODE`, `LANGFUSE_*`, `AIVISION_*`, `OTEL_EXPORTER_OTLP_*`) before any provider/tracer init | Rejects both HTTPS and loopback endpoints |
| `docs/observability.md` & `docs/README.md` | Document `DRA_TRACING_BACKEND=none\|langsmith\|aivision`, `DRA_AIVISION_COLLECTION_MODE=privacy\|full`, startup diagnostics, and optional install instructions | Preserve existing LangSmith contract & doc tests |

### Phase 1 Verification Matrix (TDD + Wire-Level + Real Readback)

1. **Default-Off & Missing-SDK Regression**:
   - Run existing DRA test suite (`python -m pytest -q`) in the default
     environment **without** `langfuse` installed and `DRA_TRACING_BACKEND` unset.
   - Verify `scripts/check_dependency_compatibility.py` produces no new
     diagnostics when `requirements-observability.txt` is installed in the
     optional venv.
2. **Startup Validation & Mutual Exclusion Tests**:
   - Missing `langfuse`, missing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`, omitted or
     invalid `LANGFUSE_BASE_URL`, or simultaneous `LANGSMITH_TRACING=true`
     returns a fixed startup diagnostic.
   - Unset `DRA_TRACING_BACKEND` preserves `LANGSMITH_TRACING` compatibility.
3. **Wire-Level 5-Surface Canary Test (Loopback OTLP Protobuf Receiver)**:
   - Inject distinct canary strings into prompt/query, tool arguments, tool
     results, exception messages, host paths, and caller `thread_id`.
   - Decode actual gzip `ExportTraceServiceRequest` payloads and assert **0
     canary hits** across `name`, `attributes`, `status.message`, `events`,
     `links`, `trace_state`, `scope`, `resource`, and zero media requests.
   - Verify registry-mapped span names, `run_id + segment_id`, and preserved SDK
     scope name/version.
4. **Concurrency, Cancellation, & Collector Failure Tests**:
   - Parallel runs sharing a `thread_id` produce distinct trace IDs with no
     inherited outer OTel parent span.
   - Mid-stream cancellation marks open child generation `ERROR` +
     `stream.cancelled=true` + `stream.complete=false`, propagates original
     `asyncio.CancelledError`, and never raises `StreamClosedEarlyError`.
   - Collector HTTP 503, unreachable socket, and export timeout leave
     `ResearchRun`, `EvidenceLedger`, and terminal failure cause intact;
     shutdown drain exits within bounded timeout.
5. **Zero-Export Isolation Proofs**:
   - `api/strict_citation_finalization.py` real path produces **0** AI Vision
     spans.
   - `fieldwork/diagnosis_runtime.py` and `agent/research_deployment.py`
     (including loopback `127.0.0.1` AI Vision env vars) produce **0**
     outbound OTLP requests and pass all existing isolation tests.
6. **Real AI Vision Readback Exit Gate**:
   - Execute 1 bounded live/synthetic run against local AI Vision `v0.6.1`,
     read back by `trace_id` via Native Query, and verify `run_id/segment_id`
     correlation and slow/cancelled child span localization.

## Phase 2: Cost Calibration & Applicable Structural Rules

**Goal**: Enable honest LLM cost accounting and zero-LLM-cost structural
diagnostics on persisted AI Vision traces.

1. Configure DRA model rates (`deepseek-chat`, `deepseek-v4-flash`,
   `deepseek-v4-pro`, `qwen-max`) in AI Vision with effective timestamps.
2. Run `aiv query trace metrics` and Native Query readback on a bounded run;
   verify `coverage.knownTokens`, `coverage.knownUsageCalls` vs.
   `billableCalls`, `null` on cancelled calls (ignoring SDK
   `cost_details.total=0` placeholders), and `not_observed` for Tavily search
   costs.
3. Enable only structural AgentLens rules compatible with `privacy`-mode spans
   (`common/tool_success` with normalized explicit status, `common/total_latency`);
   keep `common/stuck_loop` and payload-bearing LLM diagnosers
   (`answer_grounding`) excluded from `privacy`-mode claims.

## Decoupled Companion & Backlog Tracks

- **Companion Developer Workflow (0 DRA Code)**: Connect local Codex
  (`cdxhooks`) and Claude Code (`cchooks`) via
  `aiv connect <agent> --collection-mode privacy` to audit coding sessions with
  `coding/test_execution`, `coding/rewrite_overlap`, and `report_fidelity`.
- **Future Backlog (Separate Mini-Spec & ADR Required)**: Fieldwork post-run
  metadata-only summary spans, `fieldwork/mke.py` `TRACEPARENT` propagation,
  and optional OpenShell `python-eval-v1` sandbox rules.
