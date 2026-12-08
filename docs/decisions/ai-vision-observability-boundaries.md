# AI Vision Observability And Diagnostics Boundaries

## Status

Proposed — **Revision 2** (updated after Round-1 architecture review; pending
re-review, owner approval, and Phase 1 implementation). Current runtime
behavior remains governed by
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
  **fail-open**: collector unavailability, 401/403, 429, 503, export timeouts,
  or SDK cleanup errors must never fail a `ResearchRun`, alter its terminal
  failure cause, hijack control flow (e.g. via `StreamClosedEarlyError`), or
  drop frozen Evidence. Export queues and shutdown drains must be bounded.

### 3. Net-New Phase 1 Value With A Verifiable 5-Surface Outbound Privacy Contract

- Ordinary Research integration reuses the optional, pinned Langfuse Python
  SDK (`langfuse==5.3.0` in a separate reproducible optional lock) exporting
  OTLP protobuf/gzip to AI Vision's `/api/public/otel/v1/traces` endpoint,
  paired with a DRA-owned `StreamCancellationGuard` and an isolated
  `TracerProvider` (no process-wide auto-instrumentation, no callbacks bound
  onto shared model instances).
- `ResearchExecutionService` owns trace selection and run/segment lifecycle;
  the root span is scoped to the harness execution segment (`run_id` +
  `segment_id`), with `thread_id` used strictly for session grouping so
  concurrent runs on the same `thread_id` produce distinct traces.
- Default `DRA_AIVISION_COLLECTION_MODE=privacy` enforces a **verifiable
  5-surface outbound OTLP contract** via a DRA-owned `PrivacySanitizingSpanProcessor`
  before protobuf serialization—covering span `attributes`, `status.message`,
  `events`, `resource`, and `media` (`LANGFUSE_MEDIA_UPLOAD_ENABLED=false`)—so
  Phase 1 delivers subgraph waterfalls, per-LLM-call token/cost accounting,
  cancellation cut-off visibility, and zero-cost AgentLens structural rules
  without leaking prompts, tool bodies, host paths, or raw exception strings.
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
  and loopback) **before** provider or tracer initialization, extending its
  existing active-toggle checks rather than assuming prior `LANGSMITH_*`
  coverage. Both Fieldwork and Public Research must prove zero outbound OTLP
  requests.

### 5. Honest Usage Accounting And Eval Harness Separation

- Missing provider usage or cancelled-stream usage remains `null` /
  `not_observed` in AI Vision's native Query contract; raw SDK error-callback
  `cost_details.total=0` placeholders must never be treated as verified zero
  cost.
- Retroactive model pricing covers recorded LLM usage only; external search
  costs (e.g. Tavily) remain `not_observed` until independent unit, rate, and
  reconcilable call evidence exists.
- AgentLens diagnosers complement—and do not replace—DRA's deterministic CI
  release gates (`agent-evaluation-v1/v2`, `research-evidence-delivery-v1`,
  `evidence-gated-loop-v1`).
- Developer Coding Agent hooks (Codex/Claude Code), OpenShell sandbox rules,
  Fieldwork summary spans, and MKE `TRACEPARENT` propagation are decoupled from
  DRA's shipping gate.

## Trade-offs

- **Sanitized Callback Tree vs. Manual Closed-Telemetry Mirror**: Adding a
  5-surface outbound `SpanProcessor` requires wire-level protobuf canary tests
  in Phase 1, but immediately delivers genuine incremental value (subgraph
  waterfalls, per-LLM-call tokens/cost, cancellation cut-offs, two-run diff)
  and avoids writing throwaway manual mirroring glue.
- **Pinned Optional Lock (`langfuse==5.3.0`)**: Narrowing the initial lock
  requires re-running compatibility tests on SDK upgrades, but keeps DRA's 97
  core release pins reproducible and untouched.

## Rejected Alternatives

- **Phase 1 manual observation-API mirror of `observation_contract.md` only**:
  Rejected because it largely duplicates existing flat telemetry without
  capturing per-LLM-call token/cost or DeepAgents subgraph waterfalls, and
  creates throwaway instrumentation code.
- **External Langfuse server bridged into AI Vision**: Rejected because
  AgentLens diagnostics cannot run on external Langfuse data sources.
- **NVIDIA NeMo Relay**: Rejected due to documented upstream 503-retry and
  streaming-cancellation limits (`KNOWN_ISSUES.md` `NR-001/002/003`).
- **Global callback or `TracerProvider` injection**: Rejected because it risks
  cross-run leakage into `strict_citation_finalization`, Fieldwork, and
  dedicated Public Research.

## Consequences

- Before Phase 1 implementation begins, an executable implementation plan will
  be added under `docs/superpowers/plans/` after Spec/ADR consensus.
- Phase 1 acceptance must include a wire-level loopback OTLP protobuf canary
  test proving zero leakage across `attributes`, `status.message`, `events`,
  `resource`, and `name`, plus zero-export proofs for finalizer, Fieldwork,
  and Public Research.

## References

- [Candidate Design Spec (Rev 2): DRA x Ant AI Vision Observability And Diagnostics Integration](../superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)
- [Observability Guide](../observability.md)
- [Privacy-Safe Observation Contract](../reference/observation-contract.md)
- [Framework And Runtime Boundaries](framework-runtime-boundaries.md)
- [Fieldwork Local Authority And Evidence](fieldwork-local-authority.md)
