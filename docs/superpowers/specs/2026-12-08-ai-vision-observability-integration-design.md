# DRA x Ant AI Vision Observability And Diagnostics Integration

## Status

Candidate design — **Revision 3 (Converged)** (updated after Coco's Round-2
empirical review and loopback OTLP verification on PR #199; paired with an
executable SDD implementation plan, pending final owner approval from Tao and
Aya). This specification proposes an opt-in, self-hosted observability and
diagnostics integration with Ant AI Vision (`v0.6.1`, Apache 2.0). It does
**not** claim that AI Vision integration is currently implemented, released, or
present in `v0.2.2`. No runtime code, dependency lock, or hosted release is
modified in this design PR.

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
   default because traces leave the host to a SaaS endpoint.

### Minimal Phase 1 Troubleshooting Scenario

Merely forwarding DRA's already-owned `observation_contract` fields via manual
SDK observation calls would duplicate existing flat metadata without adding
subgraph attribution, per-LLM-call latency, or honest per-call usage visibility.

Instead, Phase 1 targets one concrete, high-value troubleshooting scenario for
ordinary Research runs:

> **Scenario**: The same research question runs twice (or one run slows down,
> retries, or is cancelled mid-stream). An operator opens self-hosted AI Vision,
> locates both executions by `run_id` / `segment_id` (read back via Native
> Query by `trace_id`), and without exposing raw prompts, tool bodies, paths,
> or exception text in default `privacy` mode, can immediately answer:
> 1. **Where time went inside the DeepAgents graph**: exact parent-child
>    waterfall across coordinator, named researcher subgraphs (`network_search`,
>    `task`), LLM generations, and tool calls.
> 2. **Exact cancellation or failure cut-off**: which child generation/tool was
>    in flight when cancelled/timed out, with `ERROR` status and `complete=false`
>    instead of silently disappearing.
> 3. **Per-LLM-call observed usage**: distinguishing reported token usage,
>    explicitly reported `0`, and missing/cancelled `null` usage on each LLM
>    invocation.
> 4. **Side-by-side run comparison**: comparing two runs of the same task in
>    AI Vision to pinpoint the exact child span whose duration or outcome
>    changed.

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
| **A1. Single-Exit `SanitizingSpanExporter` (`langfuse==5.3.0` OTLP + `StreamCancellationGuard`)** | `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))` on an isolated `TracerProvider` starting from a fresh OTel `Context()`; delegates sanitized `ReadableSpan` copies to an explicit OTLP HTTP/protobuf exporter | Reuses SDK batching & LangChain `CallbackHandler` while enforcing a **single airtight outbound choke point**; preserves subgraph waterfall, per-call latency, cancellation cut-off, and per-call usage | Small, well-scoped exporter projection + cancellation guard; zero parallel A0 glue or hand-rolled OTel LangChain mapper | **Converged Choice for Phase 1** |
| **A1-alt. Side-by-Side `SpanProcessor` Before SDK Processor** | Register a sanitizing `SpanProcessor` alongside Langfuse SDK's built-in processor | Keeps SDK exporter untouched | **Disproven by Coco's loopback test**: SDK's own processor/exporter still ships the un-sanitized original span containing raw cancellation canary text | **Rejected** |
| **A0. Manual Observation-API Mirror of Closed Telemetry Only** | Emit manual SDK spans containing only `observation_contract.md` fields | Lowest initial leakage surface | Duplicates existing flat telemetry without subgraph LLM waterfall or per-call usage; creates throwaway glue | **Rejected** |
| **B / C / D. Custom OTel Mapper / NeMo Relay / External Langfuse Bridge** | Hand-rolled LangChain OTel callbacks, NeMo Relay `0.9.3`, or external Langfuse `DataSource` | Alternative pipelines | High maintenance (B), upstream 503/streaming/Windows bugs `NR-001/002/003` (C), or AgentLens incompatible with external Langfuse (D) | **Rejected** |

## 3. Subsystem Responsibility And Authority Matrix

| Subsystem | Current Role | Role After Integration | Hard Boundary |
| --- | --- | --- | --- |
| **Application DB (`ResearchRun`, `EvidenceLedger`, artifacts, review)** | Sole business authority | **Unchanged** | Traces and AgentLens verdicts never alter run status, Evidence validity, or delivery readiness |
| **Closed Observation Contract (`observation_contract.py`, WS, `/api/telemetry`)** | Privacy-safe, provider-free local runtime metadata | **Unchanged** | External tracing is never a fallback for closed telemetry; raw trace inputs never enter WS/telemetry API |
| **Ordinary Research (`ResearchExecutionService`, `ExecutionObserver`, `DeepAgentsHarness`)** | Executes `generic`, `generic-evidence-report`, `talent-hiring-signal` via classic `graph.astream(..., subgraphs=True)` (updates mode) | **Opt-in Phase 1**: service owns trace selection & segment lifecycle; observer injects per-run callback + `StreamCancellationGuard`; harness stays SDK-free | Fail-open at runtime (exporter/collector outage/503/timeout never fails a run); isolated `TracerProvider` + fresh OTel `Context()`; no process-wide auto-instrumentation; no callbacks bound on shared models |
| **Strict Citation Finalizer (`api/strict_citation_finalization.py`)** | Post-graph single-invocation ID placement (`callbacks=[]`) | **Explicitly outside harness trace scope** | Acceptance must verify zero AI Vision spans on the real finalizer path (not relying solely on `callbacks=[]`) |
| **Fieldwork Diagnosis (`fieldwork/diagnosis_runtime.py`)** | Local single-operator workbench with explicit model-processing grants | **Completely untouched in Phase 1/2** | Preserve `model.callbacks` rejection, fresh `Context()`, `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`, and prove zero outbound OTLP requests |
| **Dedicated Public Research (`agent/research_deployment.py`)** | Isolated public-method process spawned from Fieldwork | **Explicit fail-closed blocking matrix** | Reject all AI Vision / Langfuse / OTLP env vars (loopback and HTTPS alike) **before** provider/tracer init; prove zero outbound OTLP requests |
| **Existing LangSmith (`docs/observability.md`)** | Privacy-first hosted tracing | **Retained with backward compatibility** | Unset `DRA_TRACING_BACKEND` preserves existing `LANGSMITH_TRACING` behavior; explicit `DRA_TRACING_BACKEND=aivision` enforces clean mutual exclusion |
| **Existing Eval Harness (`benchmarks/`, `scripts/*_gate.py`)** | Deterministic CI release gates & sensitivity controls | **Unchanged primary release authority** | AgentLens complements Eval Harness for live/staging triage, cost analysis, and post-fix regression checks |

## 4. Detailed Architecture And Contracts

### 4.1 Single-Exit `SanitizingSpanExporter` & Fresh Context Lifecycle

```text
FastAPI lifespan (startup / shutdown)
  ├─ validate DRA_TRACING_BACKEND & explicit AI Vision config (fail fast on bad config)
  ├─ construct isolated TracerProvider + Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(OTLPSpanExporter(...)))
  └─ bounded flush() + shutdown() on graceful exit only (independent drain)

ResearchExecutionService (owns trace selection & run/segment lifecycle)
  └─ AccumulatorExecutionObserver
       ├─ TokenTrackingCallbackHandler (existing, unchanged)
       └─ [opt-in] AIVisionSegmentTracer (lazy-imported, per-run instance)
            ├─ attach fresh OTel Context() (never inherit ambient outer trace/span ID)
            ├─ segment root span: name="dra.research_segment", metadata={run_id, segment_id, profile_id}
            ├─ opaque session grouping (optional opaque alias or omitted if caller-supplied thread_id)
            └─ DeepAgentsHarness.execute()  [keeps updates + subgraphs=True contract]
                 └─ StreamCancellationGuard(graph.astream(...), callback)
                      └─ SDK BatchSpanProcessor -> SanitizingSpanExporter (sole exit) -> OTLP protobuf/gzip -> AI Vision
```

Key runtime contracts:

1. **Startup Validation vs. Runtime Fail-Open**:
   - **Unset `DRA_TRACING_BACKEND`**: preserve current behavior (existing
     `LANGSMITH_TRACING` env toggle works unchanged; AI Vision stays off).
   - **Explicit `DRA_TRACING_BACKEND=none`**: keep AI Vision disabled and fail
     clearly if conflicting active tracing switches are enabled.
   - **Explicit `DRA_TRACING_BACKEND=aivision`**: perform **fail-fast startup
     validation** returning a fixed diagnostic if:
     - optional `langfuse` package is not installed,
     - required credentials (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`) are
       missing,
     - `LANGFUSE_BASE_URL` is omitted or invalid (**mandatory explicit
       endpoint** because the Langfuse SDK defaults to cloud if omitted), or
     - conflicting `LANGSMITH_TRACING=true` is simultaneously enabled.
   - **After startup validation passes**, runtime telemetry is strictly
     **fail-open**: `SanitizingSpanExporter` configures explicit approved
     endpoint, auth headers, gzip compression, bounded batch/queue sizes, and
     export timeout. If sanitization raises on any span, drop that payload,
     increment a bounded drop counter, and never emit un-sanitized data.
     Collector unreachable, 401/403, 429, 503, and export timeouts degrade
     cleanly without failing `ResearchRun`.
2. **Stream Mode & `StreamCancellationGuard`**:
   - Preserve DRA's classic `graph.astream(..., subgraphs=True)` updates
     contract; mark token/TTFT streaming metrics as observed according to
     actual provider/model streaming capability (non-streaming models emit 0
     token events).
   - Reuse the "close stream first, then finalize open child spans before
     ancestors" pattern from AI Vision's `streaming_lifecycle.py` inside a
     DRA-owned `StreamCancellationGuard` that:
     - **isolates all SDK/telemetry exceptions** so cleanup errors never
       replace or hijack DRA's execution outcome,
     - **never raises `StreamClosedEarlyError`** into DRA business control flow,
     - propagates the original `asyncio.CancelledError` / `TimeoutError`
       untouched to DRA's fenced finalization, and
     - records cancellation as a structured field (`stream.cancelled=true`,
       `stream.complete=false`) plus fixed status code/class name only.

### 4.2 Closed Value-Level Outbound Privacy Contract (`privacy` Mode)

In default `DRA_AIVISION_COLLECTION_MODE=privacy`, `SanitizingSpanExporter`
constructs a brand-new `ReadableSpan` copy for every exported span before
delegating to the OTLP HTTP exporter, enforcing closure at the **field-value
level** across all OTLP surfaces:

| OTLP Surface | Closed Projection in `privacy` Mode | Explicitly Stripped / Forbidden |
| --- | --- | --- |
| **Span `name`** | Mapped through a closed DRA registry (`dra.research_segment`, `coordinator`, `network_search`, `task`, registered tool names, `chat.<model>`); unknown names collapse to a fixed sentinel (`unknown_span`) | Unregistered caller strings, dynamic queries, file paths |
| **Span `attributes`** | Closed allowlist with value validation: `gen_ai.system`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.*`, `langfuse.observation.type`, `langfuse.trace.metadata.{run_id,segment_id,profile_id}`, opaque `langfuse.session.id` (or omitted), registered tool/node names, `stream.cancelled`, `stream.complete` | All `input`, `output`, `prompt`, `completion`, `tool.arguments`, `tool.result`, `exception.message`, `exception.stacktrace`, raw URLs/queries/paths, unknown keys |
| **Span `status`** | `StatusCode.UNSET` / `OK` / `ERROR`; `status.message` restricted to closed stable code or ASCII exception class name (`<= 128` chars, e.g. `CancelledError`, `TimeoutError`) | Raw exception text, `f"{type}: {exc}"` strings, stack traces |
| **Span `events` & `links` & `trace_state`** | **Emptied (`()`)** in `privacy` mode (including dropping OTel `record_exception` events and `trace_state`) | `exception.message`, `exception.stacktrace`, arbitrary event/link attributes |
| **Instrumentation `scope` & `schema_url`** | Preserve the verified Langfuse SDK scope name/version required for AI Vision platform recognition; strip unknown scope attributes and `schema_url` | Arbitrary scope metadata or unexpected schema URLs |
| **Span `resource`** | Closed allowlist: `service.name=decision-research-agent`, `service.version`, `agentic.collection.mode=privacy` | Host paths, OS usernames, env vars, credentials |
| **Media / Attachments** | `LANGFUSE_MEDIA_UPLOAD_ENABLED=false` enforced; zero binary/base64 payloads | Inline images, PDFs, or external media uploads |

**Explicit `full` Mode Boundary**: `DRA_AIVISION_COLLECTION_MODE=full` is
strictly opt-in for **synthetic or explicitly non-sensitive local workloads**
in an isolated local AI Vision space (`LANGFUSE_MEDIA_UPLOAD_ENABLED=false`).

### 4.3 Public Research & Fieldwork Isolation Blocking Matrix

`agent/research_deployment.py` (`validate_public_research_environment`) must
extend its fail-closed check (executed **before** any provider or tracer
initialization) to reject any non-empty, non-disabled setting in this explicit
blocking matrix—regardless of whether the endpoint is HTTPS or loopback
(`127.0.0.1` / `[::1]`):

- Selector & mode: `DRA_TRACING_BACKEND` (anything other than unset/`none`),
  `DRA_AIVISION_COLLECTION_MODE`
- Langfuse / AI Vision SDK variables & aliases: `LANGFUSE_BASE_URL`,
  `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`,
  `LANGFUSE_TRACING_ENABLED`, `AIVISION_*`
- Direct OTel exporter overrides: `OTEL_EXPORTER_OTLP_ENDPOINT`,
  `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`

Both dedicated Public Research and `fieldwork/diagnosis_runtime.py` must prove
**0 outbound OTLP requests** against a loopback receiver.

## 5. Dependency Compatibility And Packaging Strategy

- **Verified pin**: `langfuse==5.3.0` + 13 transitive packages (including
  `opentelemetry-sdk==1.46.1`) coexists cleanly with all **97 release pins** in
  `constraints.txt` on CPython `3.11.15`.
- **Packaging**: Maintain a separate, reproducible optional lock
  (`requirements-observability.txt`) bound to `langfuse==5.3.0` rather than
  modifying core `requirements.txt` or claiming unbounded `5.x` compatibility.
  Core DRA remains runnable without `langfuse` installed.

## 6. Evidence Maturity: Proven vs. Expected vs. Future Exploration

| Category | Status & Scope |
| --- | --- |
| **Already Proven (Loopback Wire Experiments by Coco on `main@ea8b340`)** | 1. `langfuse==5.3.0` installs cleanly over `constraints.txt` (97 pins preserved).<br>2. Side-by-side `SpanProcessor` leaks raw cancellation text; `Langfuse(tracer_provider=..., span_exporter=...)` is the clean single-exit choke point.<br>3. Across 4 synthetic runs (normal, injected delay `0.7ms -> 162.3ms`, cancel, explicit zero usage), 8 gzip/protobuf requests / 127 spans achieved **0 canary hits** across all OTLP surfaces while preserving subgraph/task/generation topology, `ERROR / complete=false` on cancel, and `5` vs `0` vs `null` usage.<br>4. Existing DRA suite (231 tests) + 5 doc suites (158 tests) pass. |
| **Reasonable Expectation (Requires Phase 0/1 Real AI Vision Container Readback)** | 1. Real ingestion into AI Vision `v0.6.1` All-in-One (seekdb) and Native Query readback by `trace_id` (`run_id` / `segment_id` correlation).<br>2. Side-by-side two-run diff in AI Vision UI isolating injected latency/failure.<br>3. Phase 2 Native Query `coverage` / model-rate provenance and structural AgentLens rules (`common/tool_success` requiring normalized explicit exit/status, `common/total_latency`). |
| **Corrected Boundary & Future Exploration (Outside DRA Phase 1/2 Gate)** | 1. **`common/stuck_loop` is NOT reliable in `privacy` mode**: verified in `agentlens/.../common/stuck_loop.py` (`L58-L86`), which checks `"[REDACTED]" in action.input_text` (`privacy_redacted` exemption) and compares `execution_identity` / `_progress_text(output_text)`; stripped tool inputs/outputs cannot support loop claims.<br>2. Payload-bearing `full`-mode specialist/LLM diagnosers (`answer_grounding`, `structured_output_contract`) remain isolated synthetic experiments.<br>3. Codex (`cdxhooks`) / Claude Code (`cchooks`) workflow observability, OpenShell `python-eval-v1` sandbox rules, Fieldwork summary spans, and MKE `TRACEPARENT` propagation remain separate companion/backlog tracks. |

## 7. Phased Rollout And Acceptance Plan

| Phase | Scope | Concrete Inputs & Readback | Exit Criteria |
| --- | --- | --- | --- |
| **Phase 0 (AI Vision Platform & Sanitized Readback Baseline)** | Local AI Vision `v0.6.1` All-in-One + synthetic two-run control (baseline vs. injected latency/tool error) exported via the `SanitizingSpanExporter` pattern | Ingest via `langfuse==5.3.0` OTLP -> native storage -> read back by `trace_id` via Native Query / `aiv query` -> side-by-side UI comparison | 1. Trace stored and read back cleanly by `trace_id`.<br>2. Side-by-side diff isolates the injected latency/error child span.<br>3. Native Query distinguishes `null` usage from `0`. |
| **Phase 1 (Ordinary Research Opt-In `SanitizingSpanExporter`)** | `agent/aivision_tracing.py` (isolated `TracerProvider`, fresh `Context()`, `SanitizingSpanExporter`, `StreamCancellationGuard`), observer injection in `ResearchExecutionService`, lifespan startup check & bounded drain, `research_deployment.py` blocking matrix, optional lock, `docs/observability.md` update | Provider-free unit/contract tests (loopback OTLP protobuf canary receiver) + 1 real local AI Vision Native Query readback (`trace_id` -> `run_id/segment_id` -> slow/cancelled child span) | 1. Default startup & full existing suite pass **without** `langfuse` installed.<br>2. **Wire-level canary test**: 0 canary leakage across `name`, `attributes`, `status.message`, `events`, `links`, `trace_state`, `scope`, `resource`, and `media`.<br>3. Parallel runs on same `thread_id` produce distinct traces; cancellation exports open child generation as `ERROR` / `complete=false` without `StreamClosedEarlyError` hijacking DRA.<br>4. Exporter/collector 503/unreachable/timeout leaves `ResearchRun`, `EvidenceLedger`, and terminal failure cause unchanged; shutdown drains within bounded timeout.<br>5. Real `strict_citation_finalization`, `fieldwork/diagnosis_runtime`, and `research_deployment` prove **0** AI Vision spans / outbound requests.<br>6. Real AI Vision Native Query readback confirms `trace_id` -> slow/cancelled child localization. |
| **Phase 2 (Cost Calibration & Applicable Structural Rules)** | Model pricing config in AI Vision, `aiv query trace metrics` workflow, Native Query `coverage` + rate provenance check, and `tool_success` / `total_latency` evaluation (excluding `stuck_loop` in `privacy` mode) | Bounded live run + Native Query readback | Non-null LLM token/cost provenance verified via Native Query (distinct from SDK `cost_details.total=0` on cancelled calls); search cost remains `not_observed`. |

See the companion executable plan:
[Implementation Plan: DRA x Ant AI Vision Observability Integration](../plans/2026-12-08-ai-vision-observability-integration-plan.md).
