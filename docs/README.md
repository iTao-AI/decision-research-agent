# Decision Research Agent Documentation

Fieldwork is DRA's local desk for FDE work. Start from field notes, identify the
next business decision, and review the evidence and interview plan. A new
record can change that judgment before the operator edits and saves a working
draft. The research service supplies source-backed public findings through its
console, API and first-party Tool Client.

- [Use Vision Desk locally](operations/desk-vision-v4.md)
- [Pick a case and a question for a four-minute visit](evidence/fieldwork-four-minute-visit.md) (Chinese, current checkout) · [Evidence, scope and the next question](reference/fieldwork-next-question.md)
- [Browse the online walkthrough](https://itao-ai.github.io/decision-research-agent/)
- [Fieldwork Business Discovery API](reference/fieldwork-business-discovery.md)
- [Understand diagnosis, evidence, and authority](architecture.md#opportunity-diagnosis)
- [Vision release evidence](evidence/fieldwork-vision-release.md) and
  [the earlier guided opportunity diagnosis case](../examples/fieldwork/diagnosis-demo/README.md)

## Tutorial

- [Getting Started](getting-started.md) — create a Python 3.11 environment,
  start the backend, verify health, run the Tool Client, and open Static Demo.

## How-to And Operations

- [Run Fieldwork locally](operations/fieldwork-local.md) — import your
  records, read sources, and save a diagnosis draft without credentials.
  Optionally configure MKE PDF readback, private model proposals, and a separate
  public Research service. The guide also preserves the Northstar replay.
- [After-sales walkthrough](operations/fieldwork-after-sales.md) — read the
  synthetic work order and customer reply with an installed MKE CLI, recover
  a task from the local test table, and confirm its feedback.

- [Inspectable Research Findings](operations/research-evidence-delivery.md) —
  implemented opt-in native producer, frozen source binding, fenced delivery,
  JSON/Markdown readers and structured Live UI; runnable provider-free fixtures
  and a separate proposed paid-provider gate.

- [Agent Integration](AGENT_INTEGRATION.md) — use the first-party Tool Client.
- [Demo Console](demo-console.md) — run Static Demo, consume service-owned Live
  state, reconcile the same create intent, resume known runs with GET only, and
  understand the public showcase and recording boundary.
- [Observability](observability.md) — configure privacy-first LangSmith traces.
- [Secure Local Runtime](operations/secure-local-runtime.md) — operate the
  source-loopback and authenticated Compose launch boundaries, verify health
  and security settings, and preserve existing volumes during rollback.
- [Controlled Review](operations/controlled-review-workflow.md) — operate the review queue.
- [Durable HITL Feasibility](operations/durable-hitl-feasibility.md) — enable and verify the bounded workflow.
- [Evidence Verification](operations/evidence-verification-workflow.md) — operate append-only verification.
- [Real-Source Proof](operations/real-source-proof-workflow.md) — reproduce the bounded proof workflow.

## Reference

- [Runtime, CLI, API & Verification Reference](reference/runtime-and-verification.md) ([中文](reference/runtime-and-verification-cn.md)) — complete Tool Client commands, Core API surface, controlled feature flags, 9 Required CI proofs, and Evidence-Gated Loop Kernel details.

- [Observation Contract](reference/observation-contract.md) — closed,
  provider-free WebSocket, `stream_writer`, console, and telemetry metadata.
- [API Contract](reference/api-contract.md) — REST, WebSocket, authentication,
  errors, and the additive durable run failure-cause status projection.
- [Strict Citation Profile](reference/strict-citation-profile.md) — opt-in
  exact-source ready invariant, bounded correction, producer pinning, and
  non-claims.
- [Downstream Consumer Contract](reference/downstream-consumer-contract.md) — deterministic status, result, Evidence, fallback, and failure-handling proof.
- [Agent Evaluation Regression Gate](reference/agent-evaluation-regression-gate.md) — deterministic eight-case, six-evaluator release gate and baseline workflow.
- [Agent Evaluation Sensitivity Gate v2](reference/agent-evaluation-sensitivity-gate.md)
  — provider-free six-anchor, three-control evaluator-sensitivity evidence and
  explicit non-claims.
- [Context Reliability Pytest Regression Pack](reference/context-reliability-regression.md)
  — provider-free paired native-summary regression over application-owned
  persisted projections.
- [Bounded Live Producer Evaluation](reference/bounded-live-producer-evaluation.md)
  — provider-free contract check, separately authorized live command, bounded
  loopback lifecycle, stable output, and explicit non-claims.
- [Bounded Live Producer Observation](evidence/bounded-live-producer-v1.md)
  ([JSON](evidence/bounded-live-producer-v1.json)) — historical reviewed record
  of one bounded DeepSeek producer observation: `completed / not_required /
  ready`, `supported / accept_draft`, 59 Evidence rows, cited sources from
  `docs.python.org` and `peps.python.org`, and cost/search cost `not_observed`;
  not a required CI or current release baseline.
- [Data Models](reference/data-models.md) — run, Evidence, artifact, review, and publication records.
- [State Machines](reference/state-machines.md) — execution, delivery, review, and verification transitions.
- [Tool Registry](reference/tool-registry.md) — server-owned tool and Skill boundaries.
- [Evidence-Gated Loop Kernel](reference/evidence-gated-loop-kernel.md) —
  provider-free offline lineage, fixed-profile, and reviewer contract.
- [External Services](reference/external-services.md) — provider and storage dependencies.

## Explanation And Decisions

- [Architecture Deep Dive](architecture.md) — runtime layers, authority boundaries, verification, and deployment separation.
- [Demo Console Design](../DESIGN.md) — operator-console visual and authority boundaries.
- [Product Requirements](prd.md) — product intent and current scope.
- [Framework And Runtime Boundaries](decisions/framework-runtime-boundaries.md) — framework ownership.
- [Run Identity Boundaries](decisions/run-identity-boundaries.md) — identity scopes.
- [Research Findings Delivery Authority](decisions/research-findings-delivery-authority.md) —
  implemented native producer, resolver/readers, source binding and delivery non-claims.
- [Evidence Verification Authority](decisions/evidence-verification-authority.md) — immutable Evidence decisions.
- [Evidence-Gated Evolution Authority](decisions/evidence-gated-evolution-authority.md)
  — candidate/verifier isolation and human-owned release/rollback authority.
- [Product Naming](decisions/product-naming.md) — canonical identity.
- [AI Vision Observability Boundaries (Accepted · Rev 8)](decisions/ai-vision-observability-boundaries.md), [approved integration spec (Rev 8)](superpowers/specs/2026-12-08-ai-vision-observability-integration-design.md), and [approved implementation plan (Rev 8)](superpowers/plans/2026-12-08-ai-vision-observability-integration-plan.md). See the [Phase 0 compatibility probe](evidence/ai-vision-phase0.md), [ordinary Research setup](observability.md) and [privacy integration evidence](evidence/ai-vision-research.md).
- [AI-Assisted Engineering](development/ai-assisted-engineering.md) — governed implementation workflow.
- [Superpowers Lifecycle](superpowers/README.md), the
  [Console Live Authority Closure design](superpowers/specs/2026-07-16-console-live-authority-closure-design.md),
  and its [implementation plan](superpowers/plans/2026-07-16-console-live-authority-closure-implementation.md)
  — approved public-neutral implementation record.
- [Live Demo design](superpowers/specs/2026-06-30-react-demo-console-live-flow-design.md)
  and its [implementation plan](superpowers/plans/2026-06-30-react-demo-console-live-flow-implementation.md)
  — earlier Console flow implementation record.

## Evidence

- [Talent Hiring Signal Benchmark v1](../benchmarks/talent-hiring-signal-v1/README.md)
  — bounded profile and renderer gates.
- [Evidence Index](evidence/README.md) — current bounded evidence.
- [Run Creation Idempotency Proof](evidence/run-creation-idempotency-v1.md) — deterministic lost-response identity reconciliation and limits.
- [Run Dispatch Reconciliation Proof](evidence/run-dispatch-reconciliation-v1.md) — deterministic committed pre-start recovery, migration safety, and explicit non-claims.
- [Durable Run Failure Cause Proof](evidence/run-failure-cause-v1.md) and
  [JSON report](evidence/run-failure-cause-v1.json) — deterministic 16-case
  production-path contract proof for the bounded terminal-cause projection.
- [Secure Local Runtime v1 Proof](evidence/secure-local-runtime-v1.md) and
  [JSON report](evidence/secure-local-runtime-v1.json) — deterministic 16-case
  production-path access and container-configuration evidence; real Docker
  runtime remains a separate required lane.
- [Agent Evaluation Report](evidence/agent-evaluation-regression-v1.md) and
  [JSON baseline](evidence/agent-evaluation-regression-v1.json) — deterministic
  contract regression evidence and limits.
- [Agent Evaluation Sensitivity v2 Report](evidence/agent-evaluation-sensitivity-v2.md)
  and [JSON baseline](evidence/agent-evaluation-sensitivity-v2.json) —
  deterministic provider-free sensitivity evidence over three reviewed
  post-traversal synthetic controls.
- [Research Evidence Delivery Native Proof](evidence/research-evidence-delivery-v1.md)
  ([JSON](evidence/research-evidence-delivery-v1.json)) — four declared synthetic
  complete/partial/contradictory/insufficient outcomes through real native runtime
  and persisted HTTP readers; browser and paid-provider observations are separate.
- [Research Evidence Delivery Browser Observation](evidence/research-evidence-delivery-reader-v1.md)
  — actual local desktop/narrow geometry, keyboard snippet inspection and screenshots
  against the native synthetic fixture API; no paid-provider or research-quality claim.
- [Durable HITL Gate Report](evidence/durable-hitl-gate-report.json) — 13-gate result artifact.
- [Real-Source Proof](evidence/real-source-proof.md) and
  [JSON report](evidence/real-source-proof.json) — bounded proof and limitations.

## Crash-Safe Run Recovery

- [Operator Runbook](operations/run-execution-recovery.md) — single-writer
  startup, migration, diagnostics, explicit replacement, and rollback.
- [Architecture](architecture.md), [API](reference/api-contract.md),
  [Data Models](reference/data-models.md), and
  [State Machines](reference/state-machines.md) — current authorities.
- [Approved Spec](superpowers/specs/2026-07-28-crash-safe-agent-run-recovery-v1-design.md)
  and
  [Approved Implementation Plan](superpowers/plans/2026-07-29-crash-safe-startup-convergence-v1-implementation-plan.md)
  — retained public-neutral design and implementation record.
- Canonical provider-free proof:
  `python scripts/run_execution_recovery_proof.py check`.

## Release

GitHub lists the published stable version and source assets.
[Latest stable release](https://github.com/iTao-AI/decision-research-agent/releases/latest)
The v0.1.9 tagged Release, archive, release note and changelog identities
are retained in its
[historical publication record](superpowers/plans/2026-09-01-v0-1-9-bounded-release-implementation-plan.md).

- [v0.2.2 Release Notes](releases/v0.2.2.md) — Vision Desk, business discovery,
  interview preparation and evidence-based follow-up.
- [v0.2.1 Release Notes](releases/v0.2.1.md) — post-investigation diagnosis,
  source review, human working drafts and isolated public research.
- [v0.2.0 Release Notes](releases/v0.2.0.md) — local Fieldwork, after-sales
  review and task feedback, supplemental research, and source reproduction.
<details>
<summary>Historical Release Notes (v0.1.0 – v0.1.9)</summary>

- [v0.1.9 Release Notes](releases/v0.1.9.md) — historical stable Console
  showcase and provenance, Node 22/24 maintenance, bounded Live Backend
  question input, failure diagnosis, and GET-only known-run reattachment.
- [v0.1.8 Release Notes](releases/v0.1.8.md) — historical stable tool-safety, SELECT-only
  database authority, bounded output/time, dependency closure, migration,
  rollback, verification, and explicit limits.
- [v0.1.7 Release Notes](releases/v0.1.7.md) — historical supported surface,
  including evidence-governed reliability, privacy-safe observation, strict
  citation, Loop verification, crash-safe recovery, migration, rollback,
  verification, and explicit limits.
- [v0.1.6 Release Notes](releases/v0.1.6.md) — historical bounded producer and
  provider-protocol surface,
  including bounded live producer evaluation, the official DeepSeek provider
  protocol, artifact and Evidence closures, verification, and explicit limits.
- [v0.1.5 Release Notes](releases/v0.1.5.md) — historical secure local runtime surface,
  including secure local runtime access and container delivery, compatibility,
  rollback, verification, and explicit limits.
- [v0.1.4 Release Notes](releases/v0.1.4.md) — historical durable failure
  cause and Console live authority closure surface,
  including durable run failure causes and Console live authority closure,
  compatibility, rollback, verification, and explicit limits.
- [v0.1.3 Release Notes](releases/v0.1.3.md) — historical durable run
  dispatch reconciliation surface,
  including single-node durable run dispatch reconciliation, compatibility,
  rollback, verification, and explicit limits.
- [v0.1.2 Release Notes](releases/v0.1.2.md) — historical run-creation
  reliability and optional idempotency contract.
- [v0.1.1 Release Notes](releases/v0.1.1.md) — historical console,
  downstream-consumer and Agent evaluation contract gates.
- [v0.1.0 Release Notes](releases/v0.1.0.md) — migration, rollback, and release gates.

</details>

- [Contributing](../CONTRIBUTING.md) — contributor setup and verification.

Completed implementation history is retained in Git. Current contracts live in
code, tests, ADRs, and the reference documentation above.
