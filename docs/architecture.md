# Architecture Deep Dive: Decision Research Agent

Decision Research Agent includes a local Fieldwork workbench for
post-investigation business diagnosis and a research service with run-scoped
APIs, DeepAgents-native execution, service-owned persistence, and bounded
result delivery. The workbench combines private project evidence with
operator review. A separate public-only Research deployment can investigate
public methods when the operator confirms an outbound question.

Terminology contract: LangChain = Agent Framework; DeepAgents = research
harness; LangGraph = durable workflow runtime; LangSmith = privacy-first
tracing/evaluation; Application DB = business authority.

Canonical call path: ResearchExecutionService -> AgentHarness -> DeepAgentsHarness.

## Opportunity Diagnosis

At `/fieldwork/diagnosis`, import interviews, observation notes, sample tables,
and short text-layer PDFs. The workbench helps prepare a decision about what to
validate next. The original `/fieldwork` still serves the Northstar replay and
after-sales workflow. The Research Console remains at `/`.

| Boundary | Ownership and code |
| --- | --- |
| Browser and local API | The [diagnosis workspace](../frontend/src/fieldwork/DiagnosisWorkspace.tsx) opens one project at a time. [Fieldwork's loopback service](../fieldwork/web.py) owns local endpoints and rejects cross-origin writes. |
| Source evidence | [Versioned intake and exact reads](../fieldwork/diagnosis_evidence.py) resolve text spans with line ranges, CSV rows, deterministic column calculations, and MKE text-layer PDF pages. PDF readback rechecks the MKE publication and page evidence. Replacement retains the older version's anchors. |
| Private diagnosis | The [DeepAgents 0.6.11](../constraints.txt) [harness](../fieldwork/diagnosis_runtime.py) loads the repository-authored [Opportunity Diagnosis skill](../fieldwork/skills/opportunity-diagnosis/SKILL.md) from an in-memory backend. The allowed tool actions read that skill, read authorized sources, and compute supported CSV aggregates. Diagnosis has no subagents, network search, general filesystem, or writeback tools. |
| Project and draft authority | The [project store](../fieldwork/diagnosis.py) owns the material versions, destination-bound grants, run receipts, proposals and draft revisions. Proposals cite exact sources already returned to the model. The operator inspects the evidence and chooses what to edit and save. Formal business status is recorded by a person based on the relevant authority, for example a confirmed customer approval. |
| Public methods research | [Fieldwork's research association](../fieldwork/diagnosis_research.py) binds the operator-reviewed question to a saved draft revision and the original Research store. The [public-only process](../agent/research_deployment.py) owns the native `generic-evidence-report@1` run and public findings. The private source collection and draft remain in Fieldwork. |

A diagnosis starts from one destination and a snapshot of authorized material
versions. An authorized saved draft may also enter the run. The model sees the
question and source manifest, then obtains individual passages, rows and
calculations through the bounded tools. Grant checks fence tool access, provider
sends and result commit. Source binding makes the proposal checkable. The
operator still judges whether the evidence supports the business decision.

Public research sends the separately approved public question and routing
metadata. Fieldwork checks for known private text and names as a secondary
filter. The operator reviews the actual question for other sensitive details.
The workbench returns native findings and citations for an applicability
assessment. An explicit recovery action looks for an accepted run in its
original store before any permitted retry. Reopening the project reads the
saved draft and research association without starting a new run.

[Local setup and operations](operations/fieldwork-local.md#start-an-opportunity-diagnosis) ·
[Project and evidence tests](../tests/test_fieldwork_diagnosis.py) ·
[Harness and grant tests](../tests/test_fieldwork_diagnosis_runtime.py) ·
[Native Research and recovery tests](../tests/integration/test_fieldwork_diagnosis_research.py)

The [visit book](reference/fieldwork-next-question.md) stores the operator's
field questions apart from the draft. It uses the same immutable evidence
readers for offline comparison and rechecks the selected materials on save.
Native diagnosis can return a question with a case, contrast and coverage
based only on evidence visible at submission.

The Vision Desk live route `/desk?view=local` uses this same project,
authorization, evidence, run, Research and draft authority. The fictional
`/desk` scenario uses its own in-browser state. A second private harness
profile produces reviewable business discovery and interview candidates.
It guides the model to organize investigation around the next decision,
competing explanations and evidence gaps. Follow-up discovery asks the model
to reread decisive sources before retaining or revising an earlier judgment.
Field-level correction uses LangChain's bounded structured-output retry.
Cold intake, candidate execution and confirmed artifact revisions have
separate application records within the same Fieldwork SQLite workspace.
The operator confirms map and interview revisions, and opportunity diagnosis
has a separate editable working draft.
[Vision Desk guide](operations/desk-vision-v4.md) ·
[Business discovery contract](reference/fieldwork-business-discovery.md)

## Layered Architecture

```mermaid
flowchart TB
    subgraph Interfaces["Interfaces"]
        Web["Agent Research Operations Console"]
        CLI["Tool Client CLI"]
        Rest["REST / WebSocket API"]
        Automation["First-party automation"]
    end

    subgraph Services["Application Services"]
        ApiBoundary["FastAPI boundary"]
        Execution["ResearchExecutionService"]
        Result["RunResultService"]
        Review["Review / verification services"]
    end

    subgraph Domain["Domain Authority"]
        Runs[("ResearchRun")]
        Evidence[("EvidenceLedger")]
        Artifacts[("Artifacts and publications")]
        Brief["DecisionBrief / canonical result"]
    end

    subgraph Runtime["Framework Runtime"]
        Harness["DeepAgents harness adapter"]
        LC["LangChain agent framework"]
        LG["LangGraph workflow runtime"]
        Tools["Approved tools, profile adapters, skills"]
    end

    subgraph Verification["Verification"]
        ContractTests["API / docs / data contract tests"]
        Benchmarks["Benchmark and proof reports"]
        ReleaseAudits["Presentation and identity audits"]
        LS["LangSmith diagnostics only"]
    end

    subgraph Deployment["Deployment Boundary"]
        Loopback["Loopback local backend"]
        CORS["Single explicit CORS origin"]
        Flags["Default-disabled controlled features"]
        Videos["Deterministic loopback demo videos"]
    end

    Web --> ApiBoundary
    CLI --> ApiBoundary
    Rest --> ApiBoundary
    Automation --> ApiBoundary
    ApiBoundary --> Execution
    ApiBoundary --> Result
    Execution --> Review
    Execution --> Runs
    Execution --> Evidence
    Review --> Artifacts
    Result --> Brief
    Harness --> LC
    LC --> LG
    Harness --> Tools
    Execution --> Harness
    ContractTests --> ApiBoundary
    Benchmarks --> Evidence
    ReleaseAudits --> Interfaces
    LS -. diagnostic correlation .-> Execution
    Loopback --> ApiBoundary
    CORS --> Web
    Flags --> Review
    Videos -. contract demo only .-> Web
```

## Ownership Boundaries

The durable rationale and rejected alternatives are recorded in
[Framework And Runtime Boundaries](decisions/framework-runtime-boundaries.md).
This document summarizes the current implementation.

| Layer | Owns |
|---|---|
| Interfaces | Web, CLI, REST, WebSocket, and automation access to canonical contracts |
| Application services | ResearchRun lifecycle, fenced finalization, result projection, review and verification workflows |
| Domain authority | ResearchRun, EvidenceLedger, artifacts, publications, DecisionBrief, and canonical result state |
| Framework runtime | DeepAgents execution, LangChain model/tool binding, LangGraph workflow execution |
| Verification | Tests, release proof scripts, bounded benchmark evidence, presentation and identity audits |
| Deployment boundary | Loopback local service, exact CORS origin, disabled-by-default controlled features, public demo limits |

LangSmith and LangGraph checkpoints are not business ledgers. LangSmith is
diagnostics only. Service-owned tables remain the source of truth for
ResearchRun, EvidenceLedger, review decisions, verification snapshots,
publication state, and delivery.

The opt-in local Fieldwork workbench owns project materials, formal
decisions, confirmed task feedback, and the operator's applicability judgment
in its own project store. From an eligible action it submits the reviewed
public-method questions and report language to a separate loopback Research
deployment. The native Research store owns execution, findings, reports and
citations. Fieldwork preserves the association and confirmation basis across
restarts, and a project revision can make an earlier judgment historical.
Customer permission, operator acceptance, and permission to register a task
are recorded independently. [Fieldwork authority and evidence](decisions/fieldwork-local-authority.md)

For generic research, the harness exposes validated nested
`internet_search` `ToolMessage` results to the application observer. Those
source-tool results pass through the existing Evidence extraction and freeze
boundaries; arbitrary nested output and subagent summaries do not become
Evidence. Exact source URLs in a researcher summary preserve citations for the
coordinator, but are not subagent summaries elevated to business authority.

The opt-in `generic-evidence-report@1` selects a server-owned JSON candidate
contract on that same graph. Native root `write_file` and stream capture provide
bounded candidate material; the application resolver binds unique exact excerpts
to frozen same-run Evidence, never a source refetch. Observed source intake stores
normalized snippets bounded to 1000 Unicode code points; offsets use code points.
Canonical JSON and deterministic Markdown are each bounded to 1 MiB. Source
binding is not truth, entailment or verification, and model-reported contradictions
remain unreviewed. See the [delivery ADR](decisions/research-findings-delivery-authority.md)
and [runnable walkthrough](operations/research-evidence-delivery.md).

The opt-in strict citation profile uses the same generic graph and configured
chat model; this is the configured chat model already owned by the runtime.
Application finalization first recomputes exact citations. If none
exist, it prepares bounded report targets and admitted source candidates,
checks the live repository fence, and performs at most one direct semantic
placement invocation. The model returns opaque IDs only; application code owns
the exact URL bytes, rendering, artifact bounds, recomputation, persistence,
and terminal state. A failed strict correction retains Evidence and exposes no
artifact.

## Interface Consistency

Web, CLI, REST, WebSocket, and first-party automation all consume canonical
service contracts. The Agent Research Operations Console can create a
ResearchRun, observe lifecycle state, and retrieve
`GET /api/runs/{run_id}/result`. Ready observed `generic-evidence-report` runs
also consume the independent `GET /api/runs/{run_id}/findings` projection with
inspectable persisted excerpts. The console does not own business authority or
define a separate runtime.

The CLI golden path `run --wait --result` and the demo console Live Backend
mode resolve the same canonical result contract. Static Demo mode is a
deterministic bundled snapshot for explanation, not a replacement for the API.

Reference contracts:

- [API Contract](reference/api-contract.md)
- [Strict Citation Profile](reference/strict-citation-profile.md)
- [Data Models](reference/data-models.md)
- [State Machines](reference/state-machines.md)
- [Tool Registry](reference/tool-registry.md)

## ResearchRun Lifecycle And Fenced Finalization

`run_id` owns one isolated execution. `thread_id` groups caller conversation
for compatibility and correlation; it is not the execution ledger. Run-scoped
workspace, runtime context, token accounting, telemetry, monitor routing, and
search cache must not leak across concurrent runs.

The service finalizes terminal states through fenced transactions. Completion,
timeout, cancellation, and stale writer paths must preserve frozen Evidence
and cannot silently overwrite terminal run state. Generic runs persist a
canonical Markdown report artifact. The opt-in `generic-evidence-report` also
persists canonical findings JSON and bounded diagnostics in the same transaction;
wholly empty or invalid findings complete with blocked delivery. Honest unresolved
questions may accompany deliverable candidates. Talent runs may also persist structured
packets, review bundles, publications, and DecisionBrief artifacts under the
same run-owned authority.

The state-machine reference remains the contract source for transition detail:
[State Machines](reference/state-machines.md).

## Run creation and dispatch reconciliation boundary

The application database owns the optional idempotency-key hash, canonical
request hash, and run/thread/segment binding. FastAPI owns header validation
and stable transport errors. The Tool Client owns key preservation and the
caller's retry choice. The same transaction that creates the run and initial
segment also creates a private `run_dispatches_v1` intent. An unconditional
single-node worker reconciles pending or expired pre-start leases, while an
application dispatch authority fence atomically moves dispatch, run, and
segment to started/running before Agent invocation.

This dispatch gap is before the Agent framework boundary, so no Agent middleware,
LangGraph checkpoint, or LangSmith trace owns it. DeepAgents and
LangGraph begin only after the application start fence; LangSmith remains
diagnostics only. Keyed replays may wake targeted reconciliation but cannot win
a second claim. The proof covers committed pre-start recovery, not exactly-once
execution, recovery after running begins, provider/tool side effects,
multi-instance high availability, or a live-provider result.

## Durable Failure-Cause Authority

The application database owns the immutable bounded cause for a failed run.
Framework exceptions, packet validation, the task tracker's termination origin,
and private dispatch diagnostics are inputs only. A cause becomes authoritative
when the application terminal transaction or exact dispatch fence wins together
with the failed run and segment; framework state, LangGraph checkpoint data, and
LangSmith traces cannot fill, revise, or repair it.

`GET /api/runs/{run_id}` provides the additive status-only projection. New
failures expose an observed cause, historical failures expose `not_observed`,
and nonfailed runs expose `null`. The result endpoint remains unchanged, as do
its stable errors and the frozen downstream v1 fixture.

Migration `009_run_failure_cause_v1` protects first application with the
dedicated `.pre-run-failure-cause.bak`. Rollback is operator-controlled: stop
application writers, preserve the failed database for diagnosis, and restore
the complete backup with a compatible application revision before writers
restart.

This bounded contract is not exactly-once execution, not hard preemption, not
provider diagnosis, not multi-instance high availability, and not a billing
record. It also does not make framework runtime, trace, or checkpoint storage a
business ledger.

## EvidenceLedger, DecisionBrief, And Canonical Result Authority

Evidence is application-owned. Findings and claims must resolve to run-scoped
Evidence references where the profile requires them, and missing or invented
references fail closed. Review approval permits delivery, but approval does
not verify Evidence. Verification decisions are explicit persisted snapshots.

`GET /api/runs/{run_id}/result` is the delivery projection. For generic runs it
returns the canonical Markdown report when available. For Talent runs it
resolves the current publication artifact when publication is enabled, or the
canonical `decision-brief.md` artifact when that is the active contract.

For the structured profile, `GET /api/runs/{run_id}/findings` independently
rechecks current delivery, actual own-byte artifact hashes and same-run persisted
Evidence bindings. Its canonical report carries candidates, questions, frozen
snippets and dispositions; Markdown remains available through the original result
endpoint. The browser reads these projections without promoting counts or binding
to business or verification authority.

Detailed fields and publication semantics live in
[Data Models](reference/data-models.md) and
[Evidence Verification Authority](decisions/evidence-verification-authority.md).

## Verification And Release Proof Boundaries

Verification is intentionally bounded:

The **Evidence-Gated Loop Kernel** sits under Verification, separate from
Framework Runtime and domain authority. It reads reviewed public-safe offline
records, executes code-owned provider-free profiles, and validates candidate,
consumer, closure, release-hold, and recommendation-only rollback axes. It
does not own application state, mutate the Agent, infer a human verdict, or
publish a release.

- Unit, contract, integration, and documentation tests check repository
  behavior and public presentation.
- Benchmark and proof artifacts state their own scope and limitations.
- `scripts/final_presentation_audit.py` checks public-neutral presentation and
  tracked Markdown links.
- `scripts/check_canonical_identity.py` checks canonical repository identity.
- Release notes describe required gates without claiming a tag, GitHub
  Release, deployment, or Docker smoke that has not been run.

Evidence artifacts are not universal product claims. For example, the durable
HITL gate proves only the documented single-node SQLite feasibility boundary,
and real-source proof covers a small declared workflow sample.

Secure local runtime evidence is deliberately split. The deterministic
16-case proof exercises production access, WebSocket, CORS, source-launcher,
and checked-in container-configuration paths without starting Docker. The
required Docker lane separately owns real image build, exact backend/MySQL
health, loopback host bindings, privilege inspection, named-volume persistence
across restart, and task-owned cleanup. A later tag-archive smoke remains a
separately authorized post-publication check. None is a hosted deployment,
provider-quality, research-quality, TLS, identity, or RBAC certification.

The bounded live producer harness is another project-owned proof boundary. Its
required `check` validates deterministic manifest, report, error, and lifecycle
contracts without Docker, credentials, network, or Agent runtime imports. The
required Docker lane separately builds an exact tracked archive and verifies
protected create, application-owned persistence, dynamic loopback rebinding
after backend restart, same-key replay, privilege isolation, and exact cleanup
through a provider-free fixture. One separately authorized and reviewed bounded
DeepSeek observation is retained as a historical record. Required CI and current
release authority remain provider-free; the record does not prove source truth,
provider or research quality, downstream business acceptance, provider billing,
exactly-once execution, production readiness, or an SLA. It does not move
business authority into LangGraph, LangSmith, the frontend, or an external
consumer.

## Credential, CORS, Public Demo, And Local-Prod Separation

The current repository release is backend, API, CLI, tests, docs, scripts, and
the separately built Agent Research Operations Console. The console defaults
to Static Demo and can use bounded Live Backend mode only against a loopback
backend.

The browser client is not an authentication or deployment boundary. Live
Backend mode accepts only a loopback base URL, requires one exact CORS origin,
and does not accept or store API credentials. Authenticated environments should
use the first-party Tool Client.

The runtime access boundary is frozen when the FastAPI app is constructed.
With an empty secret, the direct peer and literal Host must both be loopback;
with a configured secret, protected HTTP and WebSocket access requires the
shared `X-API-Key`. CORS and Origin checks are not authentication. WebSocket
credentials are header-only, and query credentials are rejected before run
identity or connection ownership. Review and Evidence verification continue
through independent feature-owned gates after the shared access boundary.

The source launcher binds `127.0.0.1` with reload disabled. The source and
Compose launchers use Uvicorn warning-level logging, avoiding info-level
transport logging of rejected legacy query credentials. Compose requires
explicit API/MySQL secrets. Its backend listens on container-internal
`0.0.0.0:8000`, while backend and MySQL host publication remains exact on
`127.0.0.1`; private service communication stays on the Compose network. The
MySQL root credential value is isolated to the MySQL service and explicitly
suppressed from the backend service environment.

Compose gates backend startup on MySQL health, declares an exact backend
process/service identity check, drops all backend capabilities, and enables
`no-new-privileges`. Health does not establish database-query, provider,
model, tool, or research readiness. The container root UID remains in place
for compatibility with existing root-owned `data` and `output` volumes; a
non-root image is a separate ownership migration.

Non-loopback direct use requires a configured key plus operator-owned TLS and
is not a supported hosted deployment. The shared key does not provide TLS,
caller identity, authorization, RBAC, or multi-tenant hosting; those remain
outside this local runtime boundary.

Public demo videos are deterministic loopback contract demos. They are not
live provider research recordings, not a public production service, and not
evidence of an online multi-user deployment.

Controlled durable review and evidence verification stay disabled by default
and remain limited to the documented single-node SQLite boundary unless a
later architecture decision expands the deployment model.

The historical v0.1.0 delivery scope was Markdown-only. The current result
endpoint still returns canonical Markdown and does not generate PDF files; the
opt-in structured profile additionally exposes application-owned findings JSON.
The [native proof](evidence/research-evidence-delivery-v1.md) uses deterministic
model/source fixtures through real graph/file/stream/DB/HTTP paths. It does not
measure paid-provider adherence, truth/entailment, research quality or browser
geometry. Actual UI observations and paid-provider proof have separate receipts.

## Crash-Safe Startup Convergence

The run lifecycle now has four separate reliability boundaries:

1. durable pending dispatch reconciliation before Agent invocation;
2. a process-lifetime DB-scoped exclusive writer gate acquired before writable
   startup and held through tracked-task drain;
3. startup-only convergence using a private boot generation and exact owner
   fence for application-owned `running` state;
4. explicit authenticated creation of a one-hop replacement after the source
   becomes immutable failed.

The gate is a supported local-process capability, not a distributed lock or
leader election. Repository helpers and proof scripts do not gain permission
to write the live DB concurrently. A clean-checkout bootstrap may create only
the missing canonical DB parent before the empty sibling lock; DB, backup,
output, probe, migration, boot, and workers remain behind the gate.

Execution interruption maps to `execution/execution_error`; finalization
interruption maps to `finalization/run_finalization_failed`. External requests
already in flight cannot be undone or deduplicated. LangGraph checkpoint replay
is not used: incomplete graph nodes, model/API calls, and tools may re-execute,
and the current tool set has no uniform external idempotency contract. This is
Harness reliability and application authority, not runtime self-evolution,
automatic retry/resume, or exactly-once execution.
