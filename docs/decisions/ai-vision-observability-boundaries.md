# AI Vision Observability And Diagnostics Boundaries

## Status

Proposed (pending independent review, owner approval, and Phase 1
implementation). Current runtime behavior remains governed by
[Framework And Runtime Boundaries](framework-runtime-boundaries.md),
[Fieldwork local authority and evidence](fieldwork-local-authority.md), and
[Privacy-Safe Observation Contract](../reference/observation-contract.md).

## Decision

Decision Research Agent may integrate **Ant AI Vision** as an optional,
self-hosted runtime observability and post-hoc diagnostics backend for the main
research service, while keeping all business authority, closed local telemetry,
Fieldwork privacy isolation, and deterministic release gates strictly
unchanged.

### 1. Authority Non-Transfer

- AI Vision traces, spans, model-pricing estimates, and AgentLens
  `DiagnosisRecord` / Quality Board verdicts are **diagnostic signals only**.
- `ResearchRun`, `EvidenceLedger`, canonical artifacts, review decisions,
  verification records, failure-cause codes, and delivery readiness remain
  exclusively application-owned in the DRA database.
- Telemetry export is **fail-open**: an unavailable AI Vision collector, OTLP
  HTTP 503, or timeout must never fail a `ResearchRun`, alter its terminal
  failure cause, or drop frozen Evidence.

### 2. Reuse Over Custom Instrumentation

- Main Research integration reuses the Langfuse Python SDK (`>=5.0.2,<6`)
  exporting OTLP protobuf/gzip to AI Vision's `/api/public/otel/v1/traces`
  endpoint, paired with a request-scoped cancellation lifecycle adapter
  (modeled on AI Vision's `streaming_lifecycle.py`) rather than building a
  custom OpenTelemetry LangChain instrumentor or bridging an external Langfuse
  server (which cannot run AgentLens diagnostics).
- The dependency remains **opt-in and lazy-imported** so minimal and offline
  DRA installations do not require `langfuse` or `opentelemetry-*`.

### 3. Coexistence With Existing LangSmith And Closed Telemetry

- Existing LangSmith support (`docs/observability.md`) and DRA's closed
  observation contract (`dra.monitor-event.v1`, `dra.telemetry-record.v1`) are
  preserved.
- External tracing backends are selected explicitly and remain mutually
  exclusive by default (`none` | `langsmith` | `aivision`) to avoid duplicate
  spans and ambiguous credential routing.
- Raw AI Vision trace payloads never become a fallback for missing closed
  telemetry or WebSocket monitor fields.

### 4. Fieldwork And Isolated Public Research Boundaries

- `fieldwork/diagnosis_runtime.py` keeps its existing strict isolation:
  rejecting non-empty `model.callbacks`, executing inside a fresh `Context()`,
  disabling tracing via `tracing_context(enabled=False, parent=False)`, and
  passing `config={"callbacks": []}`.
- Any future Fieldwork observability (deferred to Phase 3) is restricted to
  post-run, metadata-only structural spans derived from safe runtime counters
  (zero document text, prompts, or host paths) plus optional `TRACEPARENT`
  propagation to `fieldwork/mke.py`.
- `agent/research_deployment.py` (`validate_public_research_environment`) must
  reject `LANGFUSE_*` and `DRA_TRACING_BACKEND=aivision` by default, matching
  its existing rejection of `LANGSMITH_*`.

### 5. Honest Usage Accounting And Eval Harness Separation

- Missing provider usage or cancelled-stream usage remains `null` /
  `not_observed`; DRA and its tracing adapter must never fabricate zero usage
  or infer token counts from text length.
- AgentLens built-in/specialist diagnosers and optional OpenShell sandbox rules
  complement—and do not replace—DRA's deterministic CI release gates
  (`agent-evaluation-v1/v2`, `research-evidence-delivery-v1`,
  `evidence-gated-loop-v1`).

## Trade-offs

- **Optional Langfuse SDK vs. custom OTLP**: Accepting an optional SDK
  dependency avoids maintaining a fragile custom LangChain-to-OTel mapper and
  unlocks AgentLens diagnostics immediately, at the cost of verifying SDK
  compatibility against DRA's pinned `langchain-core` / `deepagents` versions.
- **Keeping Fieldwork out of Phase 1 callbacks**: Defers granular per-step
  Fieldwork trace trees, but preserves DRA's single-operator grant and
  zero-leakage guarantee without weakening existing security tests.
- **Mutual exclusion of LangSmith and AI Vision**: Prevents dual-export setups
  out of the box, but eliminates duplicate span inflation and accidental cloud
  egress when operators intend self-hosted tracing.

## Rejected Alternatives

- **External Langfuse server bridged into AI Vision**: Rejected because AI
  Vision's AgentLens diagnostic engine requires traces ingested into its own
  SigNoz/OceanBase store.
- **NVIDIA NeMo Relay**: Rejected due to documented upstream limits in AI
  Vision `KNOWN_ISSUES.md` (no native OTLP 503 retry, streaming cancellation
  gaps, Windows Python 3.12 timestamp ordering).
- **Global callback injection into `fieldwork/diagnosis_runtime.py`**: Rejected
  because it violates the explicit grant-scoped privacy boundary enforced in
  [Fieldwork local authority and evidence](fieldwork-local-authority.md).

## Consequences

- Phase 1 implementation must add provider-free unit/contract tests verifying
  default-off behavior, fail-open collector handling, run-scoped callback
  isolation, stream cancellation cleanup, and unchanged Fieldwork/Public
  Research isolation tests.
- Moving any business or release-gate authority into AI Vision or enabling
  full-content tracing for Fieldwork requires a subsequent explicit ADR update.

## References

- [Candidate Design Spec: DRA x Ant AI Vision Observability And Diagnostics Integration](../superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md)
- [Observability Guide](../observability.md)
- [Privacy-Safe Observation Contract](../reference/observation-contract.md)
- [Framework And Runtime Boundaries](framework-runtime-boundaries.md)
- [Fieldwork Local Authority And Evidence](fieldwork-local-authority.md)
