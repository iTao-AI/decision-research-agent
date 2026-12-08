# AI Vision Observability And Diagnostics Boundaries

## Status

Proposed — **Revision 3 (Converged)** (updated after Round-2 empirical
architecture review; paired with executable SDD plan, pending owner approval
from Tao and Aya). Current runtime behavior remains governed by
[Framework And Runtime Boundaries](framework-runtime-boundaries.md),
[Fieldwork local authority and evidence](fieldwork-local-authority.md), and
[Privacy-Safe Observation Contract](../reference/observation-contract.md).

## Decision

Decision Research Agent may integrate **Ant AI Vision** as an optional,
self-hosted runtime observability and post-hoc diagnostics backend for
ordinary Research runs, while keeping all business authority, closed local
telemetry, Fieldwork privacy isolation, dedicated Public Research isolation,
and deterministic release gates strictly unchanged.

### 1. Authority Non-Transfer

- AI Vision traces, spans, model-pricing estimates, and AgentLens
  `DiagnosisRecord` / Quality Board verdicts are **diagnostic signals only**.
- `ResearchRun`, `EvidenceLedger`, canonical artifacts, review decisions,
  verification records, failure-cause codes, and delivery readiness remain
  exclusively application-owned in the DRA database.

### 2. Startup Validation vs. Runtime Fail-Open

- Leaving `DRA_TRACING_BACKEND` unset preserves existing `LANGSMITH_TRACING`
  behavior and keeps AI Vision disabled.
- Explicitly selecting `DRA_TRACING_BACKEND=aivision` must **fail fast at
  startup** with a fixed diagnostic if the optional `langfuse` package is
  absent, required credentials are missing, `LANGFUSE_BASE_URL` is omitted or
  invalid (preventing accidental cloud fallback), or a conflicting active
  LangSmith switch is enabled.
- Once startup configuration passes, runtime telemetry is strictly
  **fail-open**: sanitization failures drop the affected payload and increment a
  bounded counter without leaking raw data; collector unavailability, 401/403,
  429, 503, export timeouts, or SDK cleanup errors must never fail a
  `ResearchRun`, alter its terminal failure cause, hijack control flow (e.g. via
  `StreamClosedEarlyError`), or drop frozen Evidence. Export queues and
  shutdown drains must be bounded.

### 3. Single-Exit `SanitizingSpanExporter` And Closed Value-Level Privacy

- Ordinary Research integration reuses the optional, pinned Langfuse Python
  SDK (`langfuse==5.3.0` in a separate reproducible optional lock) wired via
  its public `Langfuse(tracer_provider=..., span_exporter=SanitizingSpanExporter(...))`
  constructor parameter on an isolated `TracerProvider` (no process-wide
  auto-instrumentation, no callbacks bound onto shared model instances).
  Side-by-side `SpanProcessor` hooks are explicitly **rejected** as an
  isolation mechanism because empirical testing proved the SDK's built-in
  exporter still emits un-sanitized spans.
- `ResearchExecutionService` owns trace selection and run/segment lifecycle.
  Each segment root span attaches an explicit **fresh OTel `Context()`** so
  outer trace IDs or parent spans are never inherited, and correlates via
  DRA-owned `run_id + segment_id` (using an opaque session alias or omitting
  caller-supplied `thread_id` labels).
- Default `DRA_AIVISION_COLLECTION_MODE=privacy` enforces **value-level
  closure** in `SanitizingSpanExporter` before delegating a fresh `ReadableSpan`
  copy to the explicitly configured OTLP HTTP/protobuf exporter:
  - registry-mapped span/tool/node `name` (unknown -> fixed sentinel),
  - closed `attributes` allowlist (no inputs, outputs, args, results, paths, or
    raw exception text),
  - closed `status.message` (stable code or ASCII exception class name only),
  - emptied `events`, `links`, and `trace_state`,
  - preserved verified SDK `instrumentation_scope` name/version with unknown
    scope/resource fields and `schema_url` stripped,
  - `LANGFUSE_MEDIA_UPLOAD_ENABLED=false`.
- `DRA_AIVISION_COLLECTION_MODE=full` is strictly opt-in for synthetic or
  explicitly non-sensitive local workloads in an isolated local AI Vision
  space.

### 4. Strict Isolation Of Finalizer, Fieldwork, And Dedicated Public Research

- `api/strict_citation_finalization.py` remains outside the harness trace
  scope; acceptance must verify **zero** AI Vision spans on the real finalizer
  path rather than relying solely on `callbacks=[]`.
- `fieldwork/diagnosis_runtime.py` keeps its existing strict isolation
  (`model.callbacks` rejection, fresh `Context()`,
  `tracing_context(enabled=False, parent=False)`, `config={"callbacks": []}`)
  and is excluded from Phase 1/2 rollout.
- `agent/research_deployment.py` (`validate_public_research_environment`) must
  reject all AI Vision, Langfuse, and OTLP environment variables (both HTTPS
  and loopback) **before** provider or tracer initialization. Both Fieldwork
  and Public Research must prove zero outbound OTLP requests.

### 5. Honest Usage Accounting And Diagnostic Scope Separation

- Missing provider usage or cancelled-stream usage remains `null` /
  `not_observed` in AI Vision's Native Query contract; raw SDK error-callback
  `cost_details.total=0` placeholders must never be treated as verified zero
  cost.
- Retroactive model pricing covers recorded LLM usage only; external search
  costs (e.g. Tavily) remain `not_observed` until independent unit, rate, and
  reconcilable call evidence exists.
- Structural rules that depend on unredacted tool arguments or result progress
  (specifically `common/stuck_loop`, which exempts `privacy_redacted` inputs)
  are **excluded** from `privacy`-mode claims. Phase 1 focuses on Native Query
  readback (`trace_id` -> `run_id/segment_id` -> slow/cancelled child span);
  Phase 2 evaluates cost provenance and applicable structural rules
  (`tool_success`, `total_latency`).
- AgentLens never replaces DRA's deterministic CI release gates. Coding Agent
  hooks, OpenShell sandbox rules, Fieldwork summary spans, and MKE
  `TRACEPARENT` propagation remain decoupled from DRA's shipping gate.

## Trade-offs

- **Single-Exit `SanitizingSpanExporter` vs. Parallel `SpanProcessor`**:
  Wrapping the OTLP exporter via `Langfuse(span_exporter=...)` keeps all SDK
  batching and LangChain callback structure while guaranteeing one enforceable
  egress choke point, at the cost of explicitly configuring OTLP endpoint,
  auth, gzip, batch size, and timeout on the delegated exporter.
- **Deferring `stuck_loop` & `full`-mode LLM Diagnosers**: Keeps Phase 1
  claims strictly honest to what `privacy`-mode structural spans can prove.

## Rejected Alternatives

- **Side-by-side `SpanProcessor` before Langfuse SDK processor**: Rejected
  after empirical loopback testing showed un-sanitized spans still egressing.
- **Phase 1 manual observation-API mirror of `observation_contract.md` only**:
  Rejected because it duplicates existing flat telemetry without delivering
  subgraph waterfalls or per-call LLM visibility.
- **External Langfuse server bridged into AI Vision / NVIDIA NeMo Relay /
  global callback injection**: Rejected for AgentLens incompatibility,
  documented upstream bugs (`NR-001/002/003`), and cross-run leakage risk.

## Consequences

- Executable SDD implementation plan is tracked at
  [Implementation Plan: DRA x Ant AI Vision Observability Integration](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md).
- Phase 1 cannot close on loopback tests alone; it requires at least one real
  AI Vision `v0.6.1` Native Query readback proving `trace_id` -> slow/cancelled
  child localization alongside the 0-canary wire test and isolation proofs.

## References

- [Candidate Design Spec (Rev 3): DRA x Ant AI Vision Observability And Diagnostics Integration](../superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)
- [Executable Implementation Plan](../superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md)
- [Observability Guide](../observability.md)
- [Privacy-Safe Observation Contract](../reference/observation-contract.md)
- [Framework And Runtime Boundaries](framework-runtime-boundaries.md)
- [Fieldwork Local Authority And Evidence](fieldwork-local-authority.md)
