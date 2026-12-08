# DRA x Ant AI Vision Observability And Diagnostics Integration

## Status

Candidate design (pending independent Codex design review and owner approval).
This specification proposes an opt-in, self-hosted observability and diagnostics
integration with Ant AI Vision (`v0.6.1`, Apache 2.0). It does **not** claim
that AI Vision integration is currently implemented, released, or present in
`v0.2.2`. No runtime code, dependency lock, or hosted release is modified in
this design PR.

## 1. Goal And Problem Statement

DRA currently has three complementary observability mechanisms, each with a
deliberate boundary:

1. **Application-owned closed observation contract** (`docs/reference/observation-contract.md`):
   process-local `dra.monitor-event.v1` and `dra.telemetry-record.v1` (FIFO 500
   records per execution, lost on restart, intentionally strips raw arguments,
   results, prompts, and exceptions).
2. **In-process token collector** (`agent/token_tracking.py`):
   `TokenTrackingCallbackHandler` records coarse prompt/completion totals using
   static `DEFAULT_PRICING` / `TOKEN_PRICING_JSON` in memory; historical live
   observations (such as `docs/evidence/bounded-live-producer-v1.md`) still
   record `cost and search cost remain not_observed`.
3. **Privacy-first hosted LangSmith tracing** (`docs/observability.md`):
   requires `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` by
   default because traces leave the operator host to a hosted SaaS endpoint.
   Operators therefore cannot inspect prompt/tool payloads, compare two runs
   side by side, run deterministic or LLM-backed post-hoc diagnostics, or
   capture cancelled streaming generations reliably on a self-hosted stack.

This design evaluates integrating **Ant AI Vision** (`antgroup/ai-vision`,
self-hosted All-in-One or Docker/K8s + OceanBase/seekdb) to close four concrete
gaps while strictly preserving DRA's existing authority, privacy, and test
boundaries:

- **Self-hosted runtime tracing with optional full payload inspection** on
  operator-controlled infrastructure (no mandatory cloud egress).
- **Honest token usage and retroactive cost analysis** using AI Vision's model
  pricing tables and explicit `null`-vs-`0` usage coverage semantics.
- **Reliable cancellation telemetry for async DeepAgents streams** by reusing
  AI Vision's request-owned `streaming_lifecycle` pattern
  (`CancellationCallbackHandler` + `managed_stream`).
- **Continuous post-hoc diagnostics & regression comparison** (side-by-side
  trace comparison, built-in/specialist AgentLens diagnosers, and optional
  OpenShell `pytest` sandbox rules), alongside **Coding Agent observability**
  (Codex `cdxhooks` and Claude Code `cchooks`) for DRA's governed engineering
  workflow.

### Non-Goals

- Do **not** move `ResearchRun`, `EvidenceLedger`, canonical artifacts, review
  decisions, verification state, or failure-cause authority into AI Vision or
  Langfuse traces.
- Do **not** weaken or bypass `docs/reference/observation-contract.md` or
  `fieldwork/diagnosis_runtime.py`'s strict callback/trace isolation.
- Do **not** replace DRA's deterministic CI release gates
  (`agent-evaluation-v1/v2`, `research-evidence-delivery-v1`,
  `evidence-gated-loop-v1`) with AgentLens Quality Board scores.
- Do **not** introduce mandatory runtime dependencies, hosted SaaS lock-in, or
  prompt/dataset management workflows (where Langfuse remains stronger).

## 2. Technology Selection And Integration Options

Four candidate integration paths were evaluated against DRA's current runtime
(`deepagents==0.6.11`, `langchain==1.3.10`, `langchain-core==1.4.8`,
`langgraph==1.2.6`, Python 3.11) and AI Vision `v0.6.1` source:

| Option | Mechanism | Reuse & Fidelity | Maintenance & Risk | Decision |
| --- | --- | --- | --- | --- |
| **A. Langfuse Python SDK OTLP -> Self-Hosted AI Vision + `streaming_lifecycle`** | Optional `langfuse>=5.0.2,<6` (`CallbackHandler`) exporting gzip OTLP protobuf to AI Vision `/api/public/otel/v1/traces`; request-scoped `CancellationCallbackHandler` + `managed_stream` | Reuses AI Vision's officially verified DeepAgents/LangGraph path; lands directly in AI Vision's SigNoz/OB store so **AgentLens diagnostics work** | Low integration code; requires local venv check against `langchain-core==1.4.8` / `deepagents==0.6.11` (AI Vision validated `1.6.6` / `0.7.21`) | **Recommended for Main Research (Phase 1)** |
| **B. Manual OpenTelemetry OTLP Exporter** | Hand-rolled OTel `TracerProvider` + custom `BaseCallbackHandler` mapping LangChain events to `gen_ai.*` / `agentic.*` attributes | Zero Langfuse SDK dependency | High maintenance; must manually track AI Vision's evolving `agentic.*` / `gen_ai.*` conventions and streaming-cancel edge cases | **Rejected for Main Research**; kept as minimal fallback pattern only for Phase 3 Fieldwork privacy-only summary spans |
| **C. NVIDIA NeMo Relay** | Route LLM/framework telemetry through NeMo Relay `0.9.3` OTLP/HTTP | Supports framework middleware | AI Vision `KNOWN_ISSUES.md` documents missing HTTP 503 retry (`NR-001`), managed streaming/TTFT limits (`NR-002`), and Windows Py3.12 timestamp inversion (`NR-003`) | **Rejected** |
| **D. External Langfuse Server as AI Vision Data Source** | Deploy standalone Langfuse and attach it as an external `DataSource(source_system="langfuse")` in AI Vision | Reuses Langfuse UI + prompt management | AI Vision `architecture-overview.md` and `README.zh-CN.md` explicitly state **AgentLens diagnostics cannot run on external Langfuse sources** | **Rejected** |

### Why Option A Wins

1. **Zero duplicate instrumentation**: `langfuse.langchain.CallbackHandler`
   automatically captures DeepAgents coordinator, named researcher subgraphs,
   tool spans, and LLM generations without invasive changes to
   `agent/main_agent.py` or `agent/research_agents.py`.
2. **Direct AgentLens compatibility**: Traces ingested via AI Vision's Langfuse
   OTLP endpoint (`/api/public/otel/v1/traces`) are stored natively in
   SigNoz/OceanBase (`seekdb` in All-in-One), unlocking Trace comparison,
   model pricing re-estimation, and AgentLens diagnosers immediately.
3. **Solves real async streaming cancellation drops**: AI Vision's
   `agent-plugins/langfuse/streaming_lifecycle.py` specifically addresses the
   `langchain-core` `BaseChatModel.agenerate()` cancellation bug where
   cancelling an outer task skips `on_llm_error` and silently drops open
   generations.

## 3. Subsystem Responsibility And Authority Matrix

| Subsystem | Current Role | Role After Integration | Hard Boundary |
| --- | --- | --- | --- |
| **Application DB (`ResearchRun`, `EvidenceLedger`, artifacts, review)** | Sole business authority | **Unchanged** | Traces and AgentLens verdicts never alter run status, Evidence validity, or delivery readiness |
| **Closed Observation Contract (`observation_contract.py`, WS, `/api/telemetry`)** | Privacy-safe, provider-free local runtime metadata | **Unchanged** | External tracing is never a fallback for closed telemetry; raw trace inputs never enter WS/telemetry API |
| **Main Research Pipeline (`DeepAgentsHarness`, `ResearchExecutionService`)** | Executes `generic`, `generic-evidence-report`, `talent-hiring-signal` via `graph.astream(..., config={"callbacks": ...})` | **Opt-in Plane 1**: attaches request-scoped AI Vision/Langfuse callback + `managed_stream` when enabled | Fail-open telemetry: collector outage, timeout, or 503 must never fail a `ResearchRun` or lose frozen Evidence |
| **Fieldwork Diagnosis (`fieldwork/diagnosis_runtime.py`, `fieldwork/mke.py`)** | Local single-operator workbench with explicit model-processing grants | **Isolated (Phase 1 untouched)**; optional Phase 3 post-run privacy-only structural span + `TRACEPARENT` to `mke` CLI | Preserve `model.callbacks` rejection, fresh `Context()`, `tracing_context(enabled=False, parent=False)`, and `config={"callbacks": []}` unconditionally |
| **Dedicated Public Research (`agent/research_deployment.py`)** | Isolated public-method process spawned from Fieldwork | **Fail-closed by default**: reject `LANGFUSE_*` / `AIVISION_*` alongside `LANGSMITH_*` | No unapproved external telemetry egress from isolated public-research deployments |
| **Existing LangSmith (`docs/observability.md`)** | Privacy-first hosted tracing | **Retained as alternative sink** | Mutually exclusive default (`DRA_TRACING_BACKEND=none|langsmith|aivision`) to prevent duplicate spans and ambiguous credentials |
| **Existing Eval Harness (`benchmarks/`, `scripts/*_gate.py`)** | Deterministic CI release gates & sensitivity controls | **Unchanged primary release authority** | AgentLens complements Eval Harness for live/staging trace triage, cost analysis, and post-fix regression checks |

## 4. Detailed Architecture And Integration Touchpoints

### 4.1 Plane 1: Main Research Opt-In Adapter (Phase 1)

```text
FastAPI lifespan (startup / shutdown)
  └─ init shared Langfuse client once (if DRA_TRACING_BACKEND=aivision)
  └─ flush() + shutdown() on graceful shutdown only

ResearchExecutionService
  └─ AccumulatorExecutionObserver
       ├─ TokenTrackingCallbackHandler (existing, unchanged)
       └─ [opt-in] AIVisionRequestTracer (lazy-imported)
            ├─ per-request CancellationCallbackHandler (run_inline=True)
            ├─ propagate_attributes(session_id=thread_id, tags=[profile_id, ...])
            └─ root observation(name="dra.research_run", metadata={run_id, segment_id, profile_id})
                 └─ DeepAgentsHarness.execute()
                      └─ managed_stream(graph.astream(...), callback)
                           └─ OTLP protobuf/gzip -> Antcollector -> seekdb/OceanBase -> AI Vision UI & AgentLens
```

Key design rules for Plane 1:

1. **Configuration & Mutual Exclusion**:
   - Introduce an explicit opt-in selector `DRA_TRACING_BACKEND` (`none` default,
     `langsmith`, or `aivision`), plus standard AI Vision Langfuse variables
     (`LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` = Agent UUID,
     `LANGFUSE_SECRET_KEY` = SpaceKey) and a privacy switch
     `DRA_AIVISION_COLLECTION_MODE=privacy|full` (default `privacy` when
     uncertain, `full` explicitly opt-in for local/self-hosted debugging).
   - Never silently activate both LangSmith and AI Vision on the same run
     unless an explicit override is added later; AI Vision's own Langfuse
     guidance warns against duplicate tracing integrations per destination.
2. **Lifecycle & Concurrency Safety**:
   - Initialize the shared Langfuse client **once** at service startup (FastAPI
     lifespan), never per request, and call `flush()` / `shutdown()` only at
     service shutdown after active run tasks finish.
   - Instantiate a **fresh `CancellationCallbackHandler` per run** (never shared
     across concurrent runs), matching DRA's run-scoped isolation invariant in
     `AGENTS.md`.
   - Wrap `graph.astream(...)` in `DeepAgentsHarness.execute()` with a thin
     context-manager hook supplied by the observer (no-op when tracing is
     disabled) so `DeepAgentsHarness` stays decoupled from `langfuse` imports.
3. **Privacy & Data Minimization**:
   - In `privacy` mode, mask `input`/`output` on the root observation and
     callback before OTLP export (preserving run/segment/profile metadata,
     span hierarchy, timings, tool names, error types, and token usage).
   - Never attach `API_SECRET`, `TAVILY_API_KEY`, DB credentials, or host
     filesystem paths to span attributes.
   - Set `LANGFUSE_MEDIA_UPLOAD_ENABLED=false` if multimedia payloads are ever
     enabled, since AI Vision's Langfuse-compatible endpoint ingests OTLP
     traces directly and does not host a Langfuse media upload service.
4. **Fail-Open Guarantee**:
   - Any SDK initialization error, OTLP export timeout, or collector 503 is
     logged as a bounded non-fatal warning and **never** propagates into
     `HarnessExecutionError` or `ResearchRun` terminal failure causes.

### 4.2 Plane 2: Fieldwork And Public Research Isolation Boundary

- **`fieldwork/diagnosis_runtime.py` stays strictly isolated in Phase 1**:
  - Retain `if not isinstance(model, BaseChatModel) or model.callbacks or model.verbose: raise DiagnosisFailure("diagnosis_configuration_invalid")`.
  - Retain `asyncio.create_task(..., context=Context())`,
    `with tracing_context(enabled=False, parent=False):`, and
    `config={"callbacks": []}`.
- **Optional Phase 3 Privacy-Only Structural Telemetry for Fieldwork**:
  - After `diagnosis_runtime.py` returns its existing `runtime: context.counters()`
    summary, an opt-in emitter may record a single **metadata-only** OTLP span
    containing only: opaque project/grant digest, `active_set_fingerprint`,
    model/tool call counts, duration, and terminal status/error code—zero
    document text, zero prompt content, zero file paths.
  - When `fieldwork/mke.py` invokes `mke` CLI via `subprocess.Popen`, optional
    W3C `TRACEPARENT` propagation (aligned with AI Vision capability `E2`) can
    correlate MKE subprocess timings without exposing document content.
- **`agent/research_deployment.py` (`validate_public_research_environment`)**:
  - Extend `_UNSUPPORTED_SETTINGS` to reject non-disabled `LANGFUSE_BASE_URL`,
    `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and
    `DRA_TRACING_BACKEND=aivision` by default so isolated public-research
    deployments cannot accidentally emit traces to an unapproved host.

## 5. Dependency Compatibility And Packaging Analysis

Verified directly against PyPI (`langfuse` 5.3.0, latest in `>=5.0.2,<6`) and
DRA's Python 3.11 release lock (`constraints.txt`):

| Dependency | `langfuse>=5.0.2,<6` Requirement | DRA `constraints.txt` Current Pin | Compatibility Status |
| --- | --- | --- | --- |
| Python | `>=3.11,<4.0` | Python 3.11 release lock | Compatible |
| `httpx` | `>=0.15.4,<1.0` | `httpx==0.28.1` | Compatible |
| `pydantic` | `>=2,<3` | `pydantic==2.13.4` | Compatible |
| `packaging` | `>=23.2,<27.0` | `packaging==26.2` | Compatible |
| `opentelemetry-*` | `api/sdk/exporter-otlp-proto-http >=1.45.0,<2` | None currently pinned | No direct conflict; adds OTel transitive set |
| `langchain-core` / `langgraph` / `deepagents` | AI Vision validated on `1.6.6` / `1.2.12` / `0.7.21` | `1.4.8` / `1.2.6` / `0.6.11` | **Requires local venv verification by Codex** (especially `CallbackHandler` + `CancellationCallbackHandler` with `subgraphs=True` and `stream_mode` defaults) |

### Packaging Decision

- Keep `langfuse` **strictly optional** (for example in a dedicated
  `requirements-observability.txt` or optional extra), **not** in core
  `requirements.txt` during Phase 1 rollout, with lazy imports guarded behind
  `DRA_TRACING_BACKEND=aivision`.
- If `DRA_TRACING_BACKEND=aivision` is set when `langfuse` is not installed,
  fail clearly at startup configuration check (or fail-open with explicit
  startup diagnostic—to be confirmed with Codex during review).

## 6. Diagnostics, Cost Analysis, And AI Native Development Reuse

### 6.1 Cost Analysis & Honest Accounting

- Configure AI Vision's model pricing table for DRA's active models
  (`deepseek-chat`, `deepseek-v4-flash`, `deepseek-v4-pro`, `qwen-max`, etc.)
  so historical traces can be retroactively costed without re-running models.
- Preserve AI Vision's **honest `null`-vs-`0` contract**: if a provider omits
  usage or a stream is cancelled mid-flight, usage remains `null` (`Unknown`),
  never fabricated as `0`.
- **Provider caveat (`KNOWN_ISSUES.md` `PV-001`)**: if running DeepSeek or
  Qwen via SiliconFlow under LangChain streaming, verify provider raw SSE usage
  against framework-accumulated chunks before citing trace totals as billing
  truth.

### 6.2 Reusing AgentLens Diagnosers On DRA Traces

| DRA Quality Risk | Reused AI Vision / AgentLens Capability | Execution Mode | Notes |
| --- | --- | --- | --- |
| Uncited or unsupported report claims | Core `answer_grounding` (`provided_context`) | LLM (30/3 request budget) | Requires `full` collection mode on self-hosted instance; verifies claims against actually provided context with verbatim citations |
| Malformed `generic-evidence-report` JSON | Specialist `structured_output_contract` (`json_object_fields`) | Deterministic Rule (0 LLM cost) | Checks required top-level fields and types |
| Researcher skipped required search / MKE tool | Specialist `required_tool_execution` (`observed_tool_completion`) | Deterministic Rule (0 LLM cost) | Verifies observed tool completion (e.g., `internet_search`, `mcp__mke__*`) without conflating tool call with business truth |
| Infinite tool retry / latency spikes | Built-in `common/stuck_loop`, `common/tool_success`, `common/total_latency` | Deterministic Rule (0 LLM cost) | Zero-cost continuous patrol in Team/Personal Space |
| Regression after prompt or harness change | **Side-by-Side Trace Comparison** + `aiv query trace metrics` | Platform UI / CLI | Compare two runs of the same benchmark question across latency, retries, tokens, and tool calls |
| Deterministic Python contract verification | Optional OpenShell Sandbox (`python-eval-v1`, `run_python_tests`) | Isolated container (`pytest`) | Deferred to Phase 2/3 after core tracing stabilizes |

### 6.3 AI Native Development Workflow (Coding Agent Observability)

Independent of DRA's runtime code, operators developing DRA with **Codex** and
**Claude Code** can immediately connect both agents to the same local AI Vision
All-in-One instance:

- **Setup**: `aiv connect codex --collection-mode privacy` (and trust hooks in
  Codex `/hooks`) and `aiv connect claudecode --collection-mode privacy` (or
  `full` on isolated local repos).
- **Capabilities gained**: Rust-compiled `cdxhooks` / `cchooks` capture sibling
  turn topology (`A1`), MCP calls including local MKE MCP (`B5`), Skill loading
  (`B6`), context compaction (`D1`), sync subagents (`D2`), and W3C
  `TRACEPARENT` chaining (`E2`) without blocking interactive coding.
- **Automated session audit**: Run AgentLens `coding/test_execution` (detects
  code edits without verification runs), `coding/rewrite_overlap` (detects
  thrashing on the same file), and `report_fidelity` (`observed_fact_comparison`,
  catches claiming tests passed after an observed non-zero exit).
- **Known plugin limits to respect**: Codex currently attaches token usage only
  to the final assistant span (`C7` limitation) and lacks thinking blocks
  (`C6`); Claude Code lacks system prompt capture (`C4`); both lack external
  meta-trigger attribution (`E3`).

## 7. Phased Implementation And Acceptance Plan

| Phase | Scope | Key Deliverables | Acceptance Criteria |
| --- | --- | --- | --- |
| **Phase 0 (Zero-Code Local Validation)** | Self-hosted AI Vision `v0.6.1` All-in-One + Coding Agent plugins | Local container running; Codex & Claude Code connected (`privacy` verified); `aiv query` baseline | Built-in walkthrough trace comparison works; `aiv query trace get` confirms zero prompt/code leakage in `privacy` mode; `coding/test_execution` flags an unverified edit |
| **Phase 1 (Main Research Opt-In Adapter)** | `agent/aivision_tracing.py`, observer hook in `DeepAgentsHarness.execute()`, FastAPI lifespan flush/shutdown, `research_deployment.py` fail-closed guard, `docs/observability.md` update | Provider-free unit/contract tests + 1 bounded live trace run against local AI Vision | 1. All existing DRA tests pass with `DRA_TRACING_BACKEND=none` and without `langfuse` installed.<br>2. Collector outage/503 never fails a `ResearchRun`.<br>3. Cancelled async stream closes open generations with `ERROR` and `complete=false` without fabricating usage.<br>4. `test_fieldwork_diagnosis_runtime.py` and `test_fieldwork_research_isolation.py` pass unchanged. |
| **Phase 2 (AgentLens Diagnostics & Cost Calibration)** | Model pricing config, saved AgentLens diagnoser pack for DRA (`stuck_loop`, `tool_success`, `structured_output_contract`, `required_tool_execution`, `answer_grounding`), `aiv query trace metrics` workflow | Repeatable diagnostic checklist & side-by-side trace diff recipe | Live bounded run records non-null token/cost provenance in AI Vision; side-by-side comparison isolates a deliberate tool timeout/retry delta |
| **Phase 3 (Optional Fieldwork Structural Telemetry & MKE Correlation)** | Privacy-only post-run summary span from `diagnosis_runtime.py` counters + optional `TRACEPARENT` propagation to `fieldwork/mke.py` | Separate mini-spec & privacy leakage tests | Zero document/prompt/path strings in exported OTLP payload; `diagnosis_runtime.py` callback/trace isolation invariant remains 100% intact |

## 8. Open Questions For Local Codex Review

Before approving this candidate design for Phase 1 implementation, local Codex
should independently review and verify:

1. **Dependency compatibility in the real Python 3.11 venv**: Does installing
   `langfuse>=5.0.2,<6` alongside DRA's pinned `langchain-core==1.4.8`,
   `langgraph==1.2.6`, and `deepagents==0.6.11` work cleanly with
   `graph.astream(..., subgraphs=True)` and `CancellationCallbackHandler`?
   (AI Vision validated `langchain-core==1.6.6` and `deepagents==0.7.21`.)
2. **Stream mode compatibility**: AI Vision's `streaming_lifecycle.py` example
   uses `stream_mode="messages", version="v1"`, whereas DRA's
   `DeepAgentsHarness.execute()` uses classic `graph.astream(..., subgraphs=True)`
   (default updates mode). Verify whether `CancellationCallbackHandler` hooks
   (`on_chat_model_start`, `on_llm_new_token`, `on_llm_end`, `on_llm_error`)
   receive all expected callbacks under DRA's exact `astream` invocation.
3. **Configuration UX**: Should `DRA_TRACING_BACKEND=aivision` fail fast at
   startup if `langfuse` is missing or credentials are incomplete, or degrade
   fail-open with a startup warning?
4. **Public Research isolation policy**: Confirm whether `agent/research_deployment.py`
   should unconditionally block `LANGFUSE_*` / `DRA_TRACING_BACKEND=aivision`
   (matching `LANGSMITH_*`), or allow an explicit loopback-only (`127.0.0.1`)
   exception in a later phase.
5. **Minimal adapter placement**: Confirm whether `agent/aivision_tracing.py`
   should be injected through `ExecutionObserver` (keeping `DeepAgentsHarness`
   free of SDK imports) and whether `strict_citation_finalization.py` (which
   currently passes `callbacks=[]`) should remain outside tracing in Phase 1.
