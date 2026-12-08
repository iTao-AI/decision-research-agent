# DRA x Ant AI Vision Observability And Diagnostics Integration

## Status

Candidate design — **Revision 2** (updated after Coco's Round-1 independent
architecture review on PR #199; pending re-review and owner approval). This
specification proposes an opt-in, self-hosted observability and diagnostics
integration with Ant AI Vision (`v0.6.1`, Apache 2.0). It does **not** claim
that AI Vision integration is currently implemented, released, or present in
`v0.2.2`. No runtime code, dependency lock, or hosted release is modified in
this design PR.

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

### Minimal Phase 1 Troubleshooting Scenario (Why Phase 1 Must Deliver Net-New Value)

Merely forwarding DRA's already-owned `observation_contract` fields via manual
SDK observation calls would duplicate existing flat metadata without adding
material diagnostic depth, per-LLM-call token/cost visibility, or AgentLens
rule coverage.

Instead, Phase 1 targets one concrete, high-value troubleshooting scenario for
ordinary Research runs:

> **Scenario**: The same research question runs twice (or one run slows down,
> retries, or is cancelled mid-stream). An operator opens self-hosted AI Vision,
> locates both executions by `run_id` / `segment_id` (grouped under
> `thread_id`), and without exposing raw prompts, tool bodies, or exception
> text in default `privacy` mode, can immediately answer:
> 1. **Where time went inside the DeepAgents graph**: exact parent-child
>    waterfall across coordinator, named researcher subgraphs, LLM generations,
>    and tool calls.
> 2. **Exact cancellation or failure cut-off**: which child generation/tool was
>    in flight when cancelled/timed out, with `ERROR` status and `complete=false`
>    instead of silently disappearing.
> 3. **Per-LLM-call token usage & cost delta**: which model invocation drove
>    token/cost growth across the two runs (using AI Vision's native pricing
>    table and honest `null`-vs-`0` coverage).
> 4. **Structural anomaly detection**: zero-LLM-cost AgentLens rules
>    (`common/tool_success`, `common/stuck_loop`, `common/total_latency`) on
>    persisted self-hosted traces.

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
  Phase 1 release gate (these are tracked separately as optional companion or
  future tracks).

## 2. Technology Selection And Integration Options

| Option | Mechanism | Incremental Value & Reuse | Maintenance & Risk | Decision |
| --- | --- | --- | --- | --- |
| **A1. Sanitized-Callback Structural Tree (`langfuse==5.3.0` OTLP + DRA Outbound Span Sanitizer + `StreamCancellationGuard`)** | Optional `langfuse` `CallbackHandler` on an isolated `TracerProvider` exporting OTLP protobuf/gzip to AI Vision `/api/public/otel/v1/traces`, guarded by a DRA-owned outbound `SpanProcessor` allowlist across all 5 OTLP surfaces | Delivers real net-new value in Phase 1 (subgraph waterfall, per-LLM-call tokens/cost, cancellation cut-off, two-run diff, zero-cost AgentLens rules) while enforcing a wire-verifiable privacy contract | Small, well-scoped adapter + sanitizer; avoids throwaway manual mirroring glue | **Recommended for Phase 1** |
| **A0. Manual Observation-API Mirror of Closed Telemetry Only** | Emit manual SDK spans containing only `observation_contract.md` fields, deferring `CallbackHandler` | Lowest initial leakage surface | **Minimal net-new value over existing DRA telemetry** (no per-LLM-call token/cost, no subgraph LLM waterfall, no AgentLens structural rules); creates throwaway code once callback tree is added | **Rejected as Phase 1 target** |
| **B. Manual OpenTelemetry LangChain Instrumentor** | Hand-rolled OTel `BaseCallbackHandler` mapping LangChain events to `gen_ai.*` / `agentic.*` | Zero Langfuse SDK dependency | High maintenance burden; must track AI Vision semantic conventions manually | **Rejected** |
| **C. NVIDIA NeMo Relay** | Route telemetry through NeMo Relay `0.9.3` | Framework middleware | Documented upstream limits in AI Vision `KNOWN_ISSUES.md` (`NR-001` no 503 retry, `NR-002` streaming/TTFT limits, `NR-003` Windows Py3.12 timestamp inversion) | **Rejected** |
| **D. External Langfuse Server Bridged to AI Vision** | Attach standalone Langfuse as external `DataSource` | Reuses Langfuse UI | AI Vision `architecture-overview.md` confirms **AgentLens diagnostics cannot run on external Langfuse sources** | **Rejected** |

## 3. Subsystem Responsibility And Authority Matrix

| Subsystem | Current Role | Role After Integration | Hard Boundary |
| --- | --- | --- | --- |
| **Application DB (`ResearchRun`, `EvidenceLedger`, artifacts, review)** | Sole business authority | **Unchanged** | Traces and AgentLens verdicts never alter run status, Evidence validity, or delivery readiness |
| **Closed Observation Contract (`observation_contract.py`, WS, `/api/telemetry`)** | Privacy-safe, provider-free local runtime metadata | **Unchanged** | External tracing is never a fallback for closed telemetry; raw trace inputs never enter WS/telemetry API |
| **Ordinary Research (`ResearchExecutionService`, `ExecutionObserver`, `DeepAgentsHarness`)** | Executes `generic`, `generic-evidence-report`, `talent-hiring-signal` via classic `graph.astream(..., subgraphs=True)` (default updates mode) | **Opt-in Phase 1**: service owns trace selection & segment lifecycle; observer injects per-run sanitized callback + cancellation guard; harness stays SDK-free | Fail-open at runtime (collector outage/503/timeout never fails a run); isolated `TracerProvider`; no process-wide auto-instrumentation; no callbacks bound on shared models |
| **Strict Citation Finalizer (`api/strict_citation_finalization.py`)** | Post-graph single-invocation ID placement (`callbacks=[]`) | **Explicitly outside harness trace scope** | Acceptance must verify zero AI Vision spans on the real finalizer path (not relying solely on `callbacks=[]`) |
| **Fieldwork Diagnosis (`fieldwork/diagnosis_runtime.py`)** | Local single-operator workbench with explicit model-processing grants | **Completely untouched in Phase 1** | Preserve `model.callbacks` rejection, fresh `Context()`, `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`, and prove zero outbound OTLP requests |
| **Dedicated Public Research (`agent/research_deployment.py`)** | Isolated public-method process spawned from Fieldwork | **Explicit fail-closed blocking matrix** | Reject all AI Vision / Langfuse / OTLP env vars (loopback and HTTPS alike) **before** provider/tracer init; prove zero outbound OTLP requests |
| **Existing LangSmith (`docs/observability.md`)** | Privacy-first hosted tracing | **Retained with backward compatibility** | Unset `DRA_TRACING_BACKEND` preserves existing `LANGSMITH_TRACING` behavior; explicit `DRA_TRACING_BACKEND=aivision` enforces clean mutual exclusion |
| **Existing Eval Harness (`benchmarks/`, `scripts/*_gate.py`)** | Deterministic CI release gates & sensitivity controls | **Unchanged primary release authority** | AgentLens complements Eval Harness for live/staging triage, cost analysis, and post-fix regression checks |

## 4. Detailed Architecture And Contracts

### 4.1 Lifecycle, Injection, And Isolated `TracerProvider`

```text
FastAPI lifespan (startup / shutdown)
  ├─ validate DRA_TRACING_BACKEND & explicit AI Vision config (fail fast on bad config)
  ├─ build isolated TracerProvider + PrivacySanitizingSpanProcessor + bounded BatchSpanProcessor
  └─ bounded flush() + shutdown() on graceful exit only (independent drain)

ResearchExecutionService (owns trace selection & run/segment lifecycle)
  └─ AccumulatorExecutionObserver
       ├─ TokenTrackingCallbackHandler (existing, unchanged)
       └─ [opt-in] AIVisionSegmentTracer (lazy-imported, per-run instance)
            ├─ isolated TracerProvider client (no global OTel override, no model-bound callbacks)
            ├─ segment root span: name="dra.research_segment", metadata={run_id, segment_id, profile_id}
            ├─ session grouping: session_id=thread_id (parallel runs on same thread_id get distinct traces)
            └─ DeepAgentsHarness.execute()  [keeps updates + subgraphs=True contract]
                 └─ StreamCancellationGuard(graph.astream(...), callback)
                      └─ OTLP protobuf/gzip -> Antcollector -> seekdb/OceanBase -> AI Vision
```

Key runtime contracts:

1. **Startup Validation vs. Runtime Fail-Open**:
   - **Unset `DRA_TRACING_BACKEND`**: preserve current behavior (existing
     `LANGSMITH_TRACING` env toggle works unchanged; AI Vision stays off).
   - **Explicit `DRA_TRACING_BACKEND=none`**: disable AI Vision and reject
     conflicting active tracing configuration clearly (or explicitly turn off
     tracing per documented precedence).
   - **Explicit `DRA_TRACING_BACKEND=aivision`**: perform **fail-fast startup
     validation** returning a fixed diagnostic if:
     - optional `langfuse` package is not installed,
     - required credentials (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`) are
       missing,
     - `LANGFUSE_BASE_URL` is omitted or invalid (**mandatory explicit
       endpoint** because the Langfuse SDK defaults to cloud if omitted), or
     - conflicting `LANGSMITH_TRACING=true` is simultaneously enabled.
   - **After startup validation passes**, runtime telemetry is strictly
     **fail-open**: collector unreachable, 401/403, 429, 503, and export
     timeouts degrade cleanly with bounded queue limits and bounded shutdown
     drain timeout. No collector health check is placed on startup or request
     hot paths.
2. **Stream Mode & Cancellation Guard**:
   - Preserve DRA's classic `graph.astream(..., subgraphs=True)` updates
     contract; mark token/TTFT streaming metrics as observed according to
     actual provider/model streaming capability (non-streaming models emit 0
     token events, which is valid).
   - Reuse the "close stream first, then finalize open child spans before
     ancestors" pattern from AI Vision's `streaming_lifecycle.py`, implemented as
     a DRA-owned `StreamCancellationGuard` that:
     - **isolates all SDK/telemetry exceptions** so cleanup errors never
       replace or hijack DRA's execution outcome,
     - **never raises `StreamClosedEarlyError`** into DRA business control flow
       (logs a bounded telemetry warning and closes remaining spans instead),
     - propagates the original `asyncio.CancelledError` / `TimeoutError`
       untouched to DRA's fenced finalization, and
     - writes **only** the fixed exception class name (never raw exception
       message text) into span status.

### 4.2 Verifiable 5-Surface Outbound Privacy Contract (Default `privacy` Mode)

Empirical testing on PR #199 showed that Langfuse `mask` alone leaves raw
exception text in span attributes, and `mask_otel_spans` attribute filtering
still leaves raw exception strings in `span.status.message` (and OTel
`record_exception` populates `span.events`).

Therefore, in default `DRA_AIVISION_COLLECTION_MODE=privacy`, DRA enforces a
**closed outbound OTLP contract** via a DRA-owned `PrivacySanitizingSpanProcessor`
wrapping the isolated `TracerProvider`'s exporter before protobuf serialization,
covering **all five OTLP surfaces**:

| OTLP Surface | Allowed in `privacy` Mode | Explicitly Stripped / Forbidden |
| --- | --- | --- |
| **Span `attributes`** | Closed allowlist: `gen_ai.system`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.*`, `langfuse.observation.type`, `langfuse.session.id`, `langfuse.trace.metadata.{run_id,segment_id,profile_id}`, registered tool/node/subgraph names, bounded duration/status metadata | All `input`, `output`, `prompt`, `completion`, `tool.arguments`, `tool.result`, `exception.message`, `exception.stacktrace`, raw URLs/queries/paths, unknown arbitrary attributes |
| **Span `status`** | `StatusCode.UNSET` / `OK` / `ERROR` with `status.message` restricted to closed stable code or ASCII exception class name (`<= 128` chars, e.g. `CancelledError`, `TimeoutError`) | Raw exception text, formatted `f"{type}: {exc}"` strings, stack traces |
| **Span `events`** | Dropped by default (or if exception event is retained, rewritten strictly to `{exception.type: class_name}` only) | `exception.message`, `exception.stacktrace`, arbitrary payload events |
| **Span `resource`** | Closed allowlist: `service.name=decision-research-agent`, `service.version`, `agentic.collection.mode=privacy` | Host filesystem paths, OS usernames, environment variables, credentials |
| **Media / Attachments** | `LANGFUSE_MEDIA_UPLOAD_ENABLED=false` enforced; zero binary/base64 payloads | Inline images, PDFs, or external media uploads |

**Explicit `full` Mode Boundary**: `DRA_AIVISION_COLLECTION_MODE=full` is
strictly opt-in for **synthetic or explicitly non-sensitive local workloads**
in an isolated local AI Vision space (still with `LANGFUSE_MEDIA_UPLOAD_ENABLED=false`).
Any future use of payload-bearing AgentLens LLM diagnosers (such as
`answer_grounding`) must declare its destination model endpoint and operator
authorization separately.

### 4.3 Public Research & Fieldwork Isolation Blocking Matrix

Current `agent/research_deployment.py` (`_UNSUPPORTED_SETTINGS`) blocks only
listed active LangChain/LangSmith tracing switches (`LANGCHAIN_TRACING`,
`LANGCHAIN_TRACING_V2`, `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`,
`LANGSMITH_OTEL_ENABLED`)—it does **not** currently block standalone
`LANGSMITH_API_KEY` or any AI Vision / Langfuse / OTLP variables.

In Phase 1, `validate_public_research_environment` must extend its fail-closed
check (executed **before** any provider or tracer initialization) to reject any
non-empty, non-disabled setting in this explicit blocking matrix—regardless of
whether the endpoint is HTTPS or loopback (`127.0.0.1` / `[::1]`):

- Selector & mode: `DRA_TRACING_BACKEND` (anything other than unset/`none`),
  `DRA_AIVISION_COLLECTION_MODE`
- Langfuse / AI Vision SDK variables & aliases: `LANGFUSE_BASE_URL`,
  `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`,
  `LANGFUSE_TRACING_ENABLED`, `AIVISION_*`
- Direct OTel exporter overrides: `OTEL_EXPORTER_OTLP_ENDPOINT`,
  `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`

Both dedicated Public Research and `fieldwork/diagnosis_runtime.py` must be
verified by automated tests counting outbound requests to a loopback OTLP
receiver and asserting **0 requests exported**.

## 5. Dependency Compatibility And Packaging Strategy

Verified locally by Coco in CPython `3.11.15` using DRA's formal
`pip install --no-deps -r constraints.txt` plus `langfuse==5.3.0`:

- All **97 release pins** in `constraints.txt` remained intact; `langfuse==5.3.0`
  added 13 transitive packages (including `opentelemetry-sdk==1.46.1`).
- `scripts/check_dependency_compatibility.py` produced the exact same
  pre-approved `ragflow-sdk 0.13.0 / pytest 9.0.3` diagnostic before and after.
- Core DRA remains runnable **without** `langfuse` installed.

Packaging rules:
1. Maintain a separate, reproducible optional lock (e.g.
   `requirements-observability.txt` / pinned lock bound to verified
   `langfuse==5.3.0` and its 13 transitive pins) rather than claiming unbounded
   `5.x` compatibility without per-version verification.
2. Add an SDK compatibility smoke test covering `build_generic_harness`
   updates+subgraphs execution, cancellation cleanup, and outbound OTLP
   sanitization whenever the optional lock is upgraded.

## 6. Usage, Cost Accounting, And AgentLens Diagnostics

- **Honest `null`-vs-`0` Usage & Cost Contract**:
  - Empirical testing showed Langfuse SDK writes `cost_details.total=0` on
    cancelled error generations even when usage is absent.
  - Therefore, Phase 2 cost/usage acceptance MUST query **AI Vision's native
    Query API** (`NATIVE_QUERY.md`), verifying `usage.total = null` on missing
    or cancelled calls, `coverage.knownTokens`, `coverage.knownUsageCalls` vs.
    `coverage.billableCalls`, and provenance-backed model rates—explicitly
    distinguishing verified zero from error-callback placeholders.
  - Retroactive model pricing re-estimation covers only generations with
    recorded usage; **search costs (e.g. Tavily) remain `not_observed`** until
    independent unit, rate, and reconcilable call evidence exists.
  - Provider caveat (`KNOWN_ISSUES.md` `PV-001`): when using SiliconFlow
    streaming models under LangChain, verify raw SSE usage before treating
    accumulated totals as billing truth.
- **AgentLens Diagnostics Scope**:
  - Start with built-in deterministic rules that work directly on `privacy`-mode
    structural traces (`common/tool_success`, `common/stuck_loop`,
    `common/total_latency`) plus side-by-side two-run trace comparison.
  - Payload-bearing specialist/LLM diagnosers (`structured_output_contract`,
    `answer_grounding`) are restricted to explicit `full` mode on synthetic or
    separately authorized local workloads.
  - AgentLens never replaces DRA's deterministic CI Eval Harness.

## 7. Phased Rollout And Acceptance Plan

| Phase | Scope | Concrete Inputs & Readback | Exit Criteria |
| --- | --- | --- | --- |
| **Phase 0 (Platform & Synthetic Baseline)** | Local AI Vision `v0.6.1` All-in-One + synthetic two-run control (1 baseline, 1 with injected latency or tool error) | Ingest via `langfuse==5.3.0` OTLP -> native storage -> read back by `trace_id` via native Query / `aiv query` -> side-by-side UI comparison | 1. Trace stored and read back cleanly by `trace_id`.<br>2. Side-by-side diff isolates the injected latency/error step.<br>3. Native Query distinguishes `null` usage from `0`. |
| **Phase 1 (Ordinary Research Opt-In Sanitized Callback Tree)** | `agent/aivision_tracing.py` (isolated `TracerProvider`, `PrivacySanitizingSpanProcessor`, `StreamCancellationGuard`), observer injection in `ResearchExecutionService`, lifespan startup check & bounded drain, `research_deployment.py` blocking matrix, optional lock, `docs/observability.md` update | Provider-free unit/contract tests using loopback OTLP protobuf receiver + synthetic canary strings + 1 bounded live trace check against local AI Vision | 1. Default startup & full existing suite pass **without** `langfuse` installed.<br>2. **5-surface wire-level canary test**: zero canary leakage across serialized OTLP `attributes`, `status.message`, `events`, `resource`, and `name` in `privacy` mode.<br>3. Parallel runs on same `thread_id` produce distinct traces; cancellation exports open child generation as `ERROR` / `complete=false` without `StreamClosedEarlyError` hijacking DRA.<br>4. Collector 503/unreachable/timeout leaves `ResearchRun`, `EvidenceLedger`, and terminal failure cause unchanged; shutdown drains within bounded timeout.<br>5. Real `strict_citation_finalization`, `fieldwork/diagnosis_runtime`, and `research_deployment` prove **0** AI Vision spans / outbound requests. |
| **Phase 2 (Cost Calibration & Deterministic AgentLens Rules)** | Model pricing config in AI Vision, `aiv query trace metrics` workflow, `privacy`-compatible AgentLens rules (`tool_success`, `stuck_loop`, `total_latency`), optional synthetic `full`-mode evaluation | Bounded live run + native Query readback (`coverage`, pricing provenance) | Non-null LLM token/cost provenance verified via native Query; search cost explicitly remains `not_observed`; two-run regression diff documented. |

### Out-Of-Scope / Companion Tracks (Decoupled From DRA Release Gate)

- **Developer Coding Agent Observability**: Connecting local Codex (`cdxhooks`)
  and Claude Code (`cchooks`) via `aiv connect <agent> --collection-mode privacy`
  and running `coding/test_execution`, `coding/rewrite_overlap`, and
  `report_fidelity` is a zero-code developer workflow improvement evaluated
  independently of DRA's runtime release gate.
- **Future Backlog (Requires Separate Mini-Spec & ADR)**: Fieldwork post-run
  metadata-only summary spans, MKE CLI `TRACEPARENT` propagation, and optional
  OpenShell `python-eval-v1` sandbox rules.
