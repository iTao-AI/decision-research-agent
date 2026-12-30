# Release Evidence

[Opportunity diagnosis verification](fieldwork-diagnosis-release.md) covers cross-version readback, manual draft recovery and the scope of the live-model comparison.

This directory contains several evidence lifecycles. A tracked file is not
automatically a current release gate, an independent verification, or a live
observation; the section and the artifact's own limits define its role.
Directory presence does not confer verification or current release authority.

## Required Deterministic CI/Release Baseline

| Artifact | Boundary |
|---|---|
| [agent-evaluation-regression-v1.json](agent-evaluation-regression-v1.json) | Canonical deterministic Agent evaluation report for eight fixed cases and six evaluators; not runtime output or truth verification. |
| [agent-evaluation-regression-v1.md](agent-evaluation-regression-v1.md) | Human-readable rendering derived only from the validated JSON report. |
| [agent-evaluation-sensitivity-v2.json](agent-evaluation-sensitivity-v2.json) | Canonical provider-free sensitivity report for six healthy persisted anchors and three post-traversal synthetic evaluator-input controls; not a runtime incident or model-quality result. |
| [agent-evaluation-sensitivity-v2.md](agent-evaluation-sensitivity-v2.md) | Human-readable rendering derived only from the validated v2 JSON report. |
| [downstream-consumer-contract-v1.json](downstream-consumer-contract-v1.json) | Deterministic synthetic compatibility fixture for the versioned downstream status/result/Evidence boundary; it is not runtime output or independent verification. |
| [run-failure-cause-v1.json](run-failure-cause-v1.json) | Machine-readable deterministic durable run failure-cause proof. |
| [run-failure-cause-v1.md](run-failure-cause-v1.md) | Human-readable rendering derived from the validated failure-cause report. |
| [run-creation-idempotency-v1.json](run-creation-idempotency-v1.json) | Deterministic machine-readable lost-response identity reconciliation proof. |
| [run-creation-idempotency-v1.md](run-creation-idempotency-v1.md) | Human-readable cases and limits, including `crash_before_schedule_recovery: not_proven`. |
| [run-dispatch-reconciliation-v1.json](run-dispatch-reconciliation-v1.json) | Deterministic machine-readable single-node committed pre-start dispatch proof. |
| [run-dispatch-reconciliation-v1.md](run-dispatch-reconciliation-v1.md) | Human-readable cases and limits, including `commit_before_execution_start_recovery: proven` and `crash_before_schedule_recovery: proven`. |
| [secure-local-runtime-v1.json](secure-local-runtime-v1.json) | Canonical deterministic 16-case secure local runtime contract report; not a Docker runtime observation or deployment certification. |
| [secure-local-runtime-v1.md](secure-local-runtime-v1.md) | Human-readable rendering of the validated secure local runtime report, ordered boundaries, and explicit limits. |
| [JSON](evidence-gated-loop-kernel-v1.json) | Canonical provider-free Evidence-Gated Loop Kernel report over three reviewed lineages. |
| [Markdown](evidence-gated-loop-kernel-v1.md) | Deterministic projection of the canonical JSON. See the [Reference](../reference/evidence-gated-loop-kernel.md). |

## Optional Operator/Workflow Proof

| Artifact | Boundary |
|---|---|
| [Fieldwork four-minute visit](fieldwork-four-minute-visit.md) | Local branch observation on synthetic materials. Separates a saved operator choice from two granted native diagnosis runs. |
| [AI Vision Phase 0](ai-vision-phase0.md) | Local v0.6.1 AIO readback, synthetic controls, two bounded public tasks and the accepted UI workflow. |
| [AI Vision Research](ai-vision-research.md) | Opt-in privacy, shutdown and isolation, pricing, real AgentLens Jobs and the four-run local duplicate-search contrast on v0.6.1. |
| [ai-vision-local-rates.json](ai-vision-local-rates.json) | Local weekend price snapshot for the AI Vision diagnostic experiment. Estimates apply only to the documented window. |
| [durable-hitl-gate-report.json](durable-hitl-gate-report.json) | Machine-readable result for the 13 controlled single-node SQLite durability and safety gates; the capability remains disabled by default. |
| [source-archive-findings-reproduction-v1.json](source-archive-findings-reproduction-v1.json) | Selected local observation of four declared synthetic native/HTTP/CLI/consumer cases from an exact tracked source archive and fresh locked Python environment. Optional operator reproduction, not a required CI/release baseline, installable-package result or quality verification; see the [guide](../operations/source-archive-findings-reproduction.md). |

## Historical Reviewed Record

| Artifact | Boundary |
|---|---|
| [Vision Desk release evidence](fieldwork-vision-release.md) | Reviewed public-source cases, a synthetic holdout, and a browser handoff from the v0.2.2 preview. The record separates observed model outcomes from engineering verification. |
| [real-source-proof.json](real-source-proof.json) | Machine-readable bounded real-source workflow proof and report hashes. |
| [real-source-proof.md](real-source-proof.md) | Human-readable proof procedure, verification/publication outcome, and explicit limitations. |
| [bounded-live-producer-v1.json](bounded-live-producer-v1.json) | Machine-readable sanitized record of one bounded DeepSeek producer observation: `completed / not_required / ready`, `supported / accept_draft`, 59 Evidence rows, cited sources from `docs.python.org` and `peps.python.org`, and cost and search cost remain `not_observed`. |
| [bounded-live-producer-v1.md](bounded-live-producer-v1.md) | Deterministic human-readable projection of the same reviewed observation and its explicit limits. |

This bounded observation remains a valid historical reviewed record. It is
not a current deterministic release gate and is
not comprehensive truth verification.

The bounded live pair is one bounded DeepSeek producer observation, not a
required CI or current release baseline. It does not prove source truth,
research or provider quality, downstream business acceptance, provider billing,
exactly-once execution, production readiness, or an SLA.

## Absent Future Evidence

The [Bounded Live Producer Evaluation](../reference/bounded-live-producer-evaluation.md)
documents a deterministic provider-free contract check and a separately
authorized live observation path. Any future observation remains absent until
it receives its own authorization and reviewed evidence-only change. The
historical record above does not authorize a retry or become a current
deterministic release gate.

The dispatch proof explicitly records `exactly_once_execution: not_claimed`,
`running_execution_recovery: not_proven`,
`provider_tool_side_effect_exactly_once: not_claimed`,
`multi_instance_high_availability: not_proven`, and
`live_provider_result: not_observed`. Its recovery cases exercise the
production lifespan, worker, scheduler, start fence, handler cancellation, and
fresh-worker restart boundaries rather than direct repository-only starts.

The failure-cause report uses schema `dra.run-failure-cause-proof.v1`. It is a
fixed 16-case offline, provider-free, network-free, and credential-free proof
whose two fresh builds are byte-identical to the committed JSON and Markdown.
It proves bounded single-node application-database terminal authority and
status projection behavior, not a live-provider result, external side-effect
exactly-once behavior, multi-instance operation, provider diagnosis, or billing.
Result and frozen downstream v1 compatibility remain owned by separate gates.

The secure local runtime report uses schema `dra.secure-local-runtime.v1` and
is generated by `scripts/secure_local_runtime_proof.py`. It is a deterministic
16-case report that exercises the production source launcher, HTTP access
middleware, WebSocket endpoint, CORS loader, and checked-in
container-configuration paths without starting Docker. The
required Docker lane separately owns real image build, health, loopback
bindings, privilege inspection, restart persistence, and cleanup. A later
tag-archive smoke remains separately authorized. No provider, model, or tool
request is part of the deterministic proof, and none of these layers claims
TLS, identity, RBAC, hosted deployment, non-root operation, provider quality,
or research quality.

The durable HITL artifact proves only the documented feasibility boundary; its
feature flag remains disabled by default. The real-source artifact proves a
small declared workflow sample, not source archiving, automatic truth
verification, market coverage, or hiring outcomes.

The downstream fixture is generated and strictly checked by
`scripts/downstream_consumer_contract.py`. Its reusable consumer and
failure-handling boundary is documented in
[`docs/reference/downstream-consumer-contract.md`](../reference/downstream-consumer-contract.md).
The Agent evaluation artifacts and baseline review workflow are documented in
[`docs/reference/agent-evaluation-regression-gate.md`](../reference/agent-evaluation-regression-gate.md).
The v2 sensitivity artifacts, commands, diagnosis, and non-claims are
documented in
[`docs/reference/agent-evaluation-sensitivity-gate.md`](../reference/agent-evaluation-sensitivity-gate.md).

## Research findings delivery native proof

[Native report](research-evidence-delivery-v1.md) and [JSON receipt](research-evidence-delivery-v1.json)
record four declared synthetic cases traversing the installed graph, native file
write/stream, application execution, fenced database and persisted HTTP readers.
They are local provider-free structural evidence, not a required hosted gate,
paid-provider quality result, truth/entailment verification or browser receipt.
The [walkthrough](../operations/research-evidence-delivery.md) separates temporary
fixture serving and a concrete proposed paid-provider gate. The separate
[browser observation receipt](research-evidence-delivery-reader-v1.md) records
actual desktop/narrow geometry, keyboard inspection and synthetic local screenshots.
Earlier evidence retains its original scope.
