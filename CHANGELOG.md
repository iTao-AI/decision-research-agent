# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

## [0.2.2] - 2026-12-06

### Vision Desk for Fieldwork

- Start from rough project records, review a source-linked business map and
  role-specific interview plan, and compare a follow-up candidate against the
  confirmed revision. Carry a hypothesis into Opportunity Diagnosis and save
  an operator-owned working draft.
- Preserve per-project state, run receipts, material versions, interview
  progress, source links, and conflicting draft edits across reopen and retry.
- Organize the investigation around the next decision, competing explanations,
  missing evidence, and the people who can clarify it. Reuse the configured
  DeepAgents runtime and its bounded field-level structured-output retry.
- Publish the [online walkthrough](https://itao-ai.github.io/decision-research-agent/)
  with real captures from a synthetic case, and record the
  [verification results](docs/evidence/fieldwork-vision-release.md).

## [0.2.1] - 2026-12-05

### Fieldwork opportunity diagnosis

- Start a project from field notes and small tables. Review a proposed business
  diagnosis against exact passages, rows, calculations and authorized local MKE
  pages. Edit the working brief, then reopen it after a correction arrives.
- Scope private model access to the chosen destination and material or draft
  revisions. Show which saved draft was in scope for a suggestion and flag
  later edits. Official DeepSeek uses Flash.
- Review a separate public research question in the project. The original
  Research service returns native findings and citations for an operator to use
  in the brief. Recover an accepted request by its receipt in the original
  store after an acknowledgement is lost.
- Explore the [credential-free walkthrough](examples/fieldwork/diagnosis-demo/README.md)
  or follow the [operator guide](docs/operations/fieldwork-local.md).

## [0.2.0] - 2026-12-02

### Local Fieldwork

- Resume a confirmed project from its action queue, compare a new proposal
  against the prior decision, and reopen historical evidence and exports.
- Review paired after-sales work orders and customer correspondence against
  exact MKE passages. Verify the signer, time, scope and two sample references
  before previewing a customer walkthrough. Route missing or conflicting facts
  to the responsible role. Revised permissions preserve the historical basis
  and require a fresh review of current applicability.
- Optionally register a single, separately authorized preparation task in a
  designated Feishu Bitable test table. Reconcile unclear results using the
  original action ID and confirm independently read feedback against the
  current work order before using it in a follow-up analysis.

### Research and Fieldwork

- Open a supplemental research draft from a confirmed Fieldwork action, review
  the outbound public-method questions, and read native findings and citations
  on return. Record an applicability judgment or who to consult in Fieldwork.
  A changed business revision requires rechecking the judgment.
- Bind a lost-acknowledgement retry to the original request, key and Research
  store. Keep project documents and connectors outside the dedicated public
  research deployment.
- Package the standalone Research workspace updates merged since v0.1.9,
  including structured multi-question results, linked evidence excerpts,
  selected report language, and a read-only findings CLI.

## [0.1.9] - 2026-09-01

This release preparation records changes already merged on the current default
branch after stable `v0.1.8`; it is not a promise of a future release and does
not itself claim publication.

### Frontend lock/security maintenance

- Refreshed frontend transitive security locks after stable `v0.1.8`.

### Native showcase/provenance

- Added native deterministic Static Demo showcase frames and their provenance
  contracts.

### Node 22/24 support matrix

- Modernized the frontend Node.js 22/24 support matrix and related
  documentation and CI metadata.

### Frontend test-patch/provenance refresh

- Replaced frontend test patches and refreshed the showcase provenance/assets.

### Blocked failure diagnosis

- Clarified bounded blocked-failure diagnosis in the Console while preserving
  `review_required` and `not_delivered` for the failed source.

### Live Backend research question input

- Added one bounded user-authored generic research question to Live Backend,
  limited to a nonblank value of at most 4096 UTF-8 bytes.
- The browser sends the exact question and keeps it only in a temporary
  browser-session intent for same-key, byte-equivalent ambiguous-create replay;
  known-run recovery remains GET-only and service-owned status/result authority
  is unchanged.
- This current-main increment leaves stable `v0.1.8` unchanged and makes no
  provider, deployment, quality, or business-impact claim.

### Known-run GET-only reattachment

- A retained known `run_id` can be re-entered after a page refresh through a
  health-gated Live Backend control using the exact syntax
  `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` (128 characters maximum).
- Reattachment is browser-session-only and GET-only. It does not add run
  list/history or browser persistence, and it does not reconstruct an
  ambiguous POST after refresh; stable service-owned status/result and
  authority boundaries remain unchanged.
- This current-main increment leaves stable `v0.1.8` unchanged and makes no
  provider, deployment, quality, or business-impact claim.

## [0.1.8] - 2026-07-30

### Tool safety and runtime closure

- Added a fail-closed one-statement SELECT/CTE scanner, dangerous construct
  rejection, bounded 100-row/65,536-byte custom query output, and configurable
  100–30,000 ms server statement time limits (default 5,000 ms).
- Separated Compose MySQL server, one-shot SELECT-only principal bootstrap, and
  backend credential authority; startup now attests `CURRENT_USER()` and exact
  grants, including convergence for retained volumes.
- Closed exception delivery across tool, logger, observation, API, harness,
  task, and affected provider-adapter boundaries with stable codes and fixed
  messages.
- Returned Connector/Python pooled wrappers through public `close()` paths and
  added reuse coverage beyond the five-connection pool size.
- Added `greenlet==3.5.4` to the exact transitive lock and a fail-closed
  dependency compatibility checker for the one approved RAGFlow/pytest
  metadata diagnostic.
- Prepared provider-free v0.1.8 documentation and release verification. No
  deployment, provider, hosted, multi-tenant, or business impact claim is made.

## [0.1.7] - 2026-07-29

### Context Reliability Regression

- Added retained provider-free regressions that reject unknown and
  production-incoherent resolver/persisted terminal-state combinations while
  preserving application-owned state authority.

### Immutable v0.1.6 release-lineage selector

- Corrected the fixed strict-consumer profile's final selector to verify the
  immutable v0.1.6 release record rather than requiring the mutable repository
  root to remain at version 0.1.6.
- The selector argument vector, profile binding, canonical cases, episode
  decisions, runtime, dependencies, and release version remain unchanged.

### Crash-safe startup convergence and explicit replacement

- Added a process-lifetime DB-scoped exclusive writer gate, private boot/owner
  fencing, and startup-only convergence of abandoned application-owned
  `running` state.
- Added authenticated, idempotent, one-hop replacement creation: the source is
  immutable failed and recovery creates a new run, not resume.
- Added a provider-free real-process, migration, replay, stale-writer, and
  rollback proof at
  `python scripts/run_execution_recovery_proof.py check`.
- Historical `release_disposition=hold` remains unchanged. v0.1.7 is a later
  separate human-reviewed repository release decision, not a kernel action.
  This is not automatic retry/resume, exactly-once execution or side effects,
  heartbeat monitoring, production HA, live-provider success, or business
  impact.

### Evidence-Gated Loop Kernel

- Added a provider-free offline verification kernel for three reviewed DRA
  failure and verification lineages, with fixed retained/safety profiles,
  immutable candidate and consumer identities, explicit reviewed verification,
  accept/reject/no-change decisions, and evidence-bound rollback semantics;
  historical `release_disposition=hold` remains unchanged. v0.1.7 is a later
  separate human-reviewed repository release decision, not a kernel action.
  This is not runtime self-modification or live-provider success. It also does
  not claim historical-candidate execution.

### Strict exact-source citation profile

- Added opt-in `generic-strict-citation@1`, reusing generic research while
  requiring at least one exact admitted current-run source URL before ready
  delivery.
- Added a zero-call already-cited path and at most one bounded semantic
  placement invocation with application-owned URL insertion, recomputation,
  fencing, persistence, and fail-closed terminal behavior.
- Literal `generic`, Talent, `dra.downstream-consumer.v1`, the immutable
  v0.1.6 fixture, and Release status remain unchanged.

### Agent evaluation sensitivity evidence

- Added a provider-free v2 gate proving that all six independently persisted
  healthy anchors pass all six deterministic evaluators before three
  post-traversal synthetic evaluator-input controls exercise one responsible
  evaluator each.
- Added canonical JSON and Markdown evidence, public diagnosis/navigation, and
  the required Backend CI check.
- This evidence is not a runtime incident, model-quality result, failure
  capture, API/UI change, deployment, or release claim.

### Privacy-safe observation contract

- Hardened project-owned WebSocket, existing LangGraph `stream_writer`,
  console, and retained telemetry/API observations to closed descriptors,
  stable error codes, registered aliases, and fixed messages.
- Raw observation `args`, `result`, and `error` semantics intentionally change
  in place; consumers must use canonical tool input, result/artifact, or
  terminal result for content.
- Application-owned run, Evidence, result, review, and delivery authority,
  `dra.downstream-consumer.v1`, immutable `v0.1.6`, and Night Voyager's pinned
  consumption boundary remain unchanged.

## [0.1.6] - 2026-07-24

### DeepSeek provider protocol

- Routed `deepseek-*` primary and fallback models through the official
  LangChain DeepSeek integration, pinned as `langchain-deepseek==1.1.0`.
- Added a narrow provider adapter that preserves exact non-empty
  `reasoning_content` across thinking-mode tool-call turns and fails before
  transport when required protocol state is missing or unalignable.
- Canonicalized every DeepSeek request to an explicit `enabled` or `disabled`
  thinking mode, omitted automatic `tool_choice` in thinking mode, and bound
  the documented 120-second client request timeout on primary and fallback.
- Only `deepseek-v4-pro` and `deepseek-v4-flash` are durable supported model
  IDs. `deepseek-chat` and `deepseek-reasoner` retain local fixed-mode
  compatibility semantics only through 2026-07-24 15:59 UTC; this is not a
  post-retirement provider-availability claim. Conflicting mode or semantic
  tool-choice configuration still fails before provider transport.
- Preserved the OpenAI-compatible path for non-DeepSeek models, existing
  credential aliases, forced-tool-choice compatibility, call budgets, and
  application-owned Evidence and delivery authority.
- Added bounded local provider-protocol telemetry and privacy-safe
  LangSmith-ready tags/metadata while keeping remote tracing disabled for
  required and bounded-live verification.
- No live provider result, research-quality result, cost result, consumer
  acceptance, deployment, or release claim is made by this provider-free
  change.

### Frontend and CI maintenance

- Updated the `actions/setup-node` full commit SHA pin from `6.4.0` to `7.0.0`.
- Updated `Vite` from `8.1.4` to `8.1.5` and locked `TypeScript` from `6.0.3`
  to `7.0.2`.
- These changes affect the contributor/CI toolchain only and introduce no
  runtime API or business-authority change.

### Bounded live observation evidence

- Retained one reviewed bounded DeepSeek producer observation as a historical
  JSON/Markdown record: `completed / not_required / ready`, `supported /
  accept_draft`, 59 Evidence rows, cited sources from `docs.python.org` and
  `peps.python.org`, and cost/search cost `not_observed`.
- The observation is not a required CI or current release baseline and does not
  claim source truth, research/provider quality, downstream business
  acceptance, provider billing, exactly-once execution, production readiness,
  or an SLA.

### Bounded live producer evaluation

- Added a deterministic provider-free contract check and a separately
  authorized `observe-live` harness for one bounded generic scenario.
- Added a clean tracked-archive Docker lifecycle for protected create,
  application-owned persistence, backend restart, same-key replay, privilege
  inspection, and exact task-owned cleanup.
- Moved the secure-runtime precheck from the host production dependency graph
  into the exact locked backend image before service or provider startup while
  retaining the existing network, privilege, mount, and cleanup boundaries.
- Adjusted the generic named researcher tool-call run limit from 12 to 16;
  LangChain's native limiter remains fail closed with `exit_behavior="error"`.
- Upgraded the existing five-call `network_search` prompt boundary to a
  runtime-enforced `internet_search` named-tool limit with
  `exit_behavior="continue"`; blocked calls return bounded feedback to the
  model without executing the tool.
- The generic researcher global tool limit 16 and model limit 20 remain
  fail-closed ceilings. This policy does not claim research quality, provider
  cost, business acceptance, or a successful live proof.
- Captured validated nested subgraph source-tool results from completed
  `internet_search` calls through the existing Evidence extractor, with
  deterministic deduplication before freeze. Researcher summaries remain
  context for the coordinator rather than Evidence authority.
- Recorded one timezone-aware UTC observation time for all Evidence rows from
  each completed source-tool response. Successful generic finalization
  recomputes `cited` or `uncited` from the canonical persisted artifact, while
  failure, cancellation, timeout, and Talent paths retain frozen Evidence.
- Added an opt-in, post-cleanup Evidence diagnostic receipt with closed
  structural stage/reason values; public errors, Evidence authority, raw
  content, and retry behavior remain unchanged.
- Filtered search results to canonical publishable public HTTPS URLs before
  model, monitor, and Evidence observation. Only
  `network_search`/`internet_search` tool results own generic source Evidence;
  consumer and receipt validation remain independent fail-closed boundaries.
- Derived the bounded live create query from the ordered required cited
  domains while preserving the immutable manifest. The create payload and
  request hash bind the same effective query, and acceptance still requires
  cited admitted sources from every required domain.
- Required CI remains provider-free. The reviewed observation remains historical
  evidence rather than a required CI baseline.

## [0.1.5] - 2026-07-18

### Secure local runtime access

- Source execution now allows credential-free requests only when the direct
  peer and literal Host are both loopback; configured environments require
  the shared `X-API-Key` credential.
- CORS remains a browser boundary rather than authentication. WebSocket
  credentials are header-only, and legacy query credentials are rejected
  before run identity or connection ownership.
- The supported source launcher binds `127.0.0.1` with reload disabled and
  warning-level logging. Remote direct use requires a key and operator-owned
  TLS and is not a supported hosted deployment.

### Secure local container delivery

- Compose now requires `API_SECRET`, `MYSQL_ROOT_PASSWORD`, and
  `MYSQL_PASSWORD`, publishes the backend and MySQL only on `127.0.0.1`, and
  keeps the MySQL root credential value out of the backend service.
- MySQL health gates backend startup; the backend declares an exact
  process/service health check. It drops all capabilities and enables
  `no-new-privileges` while retaining the root UID for existing `data` and
  `output` volume compatibility.
- Added a deterministic 16-case local contract proof and a disjoint required
  Docker lane for build, health, security inspection, named-volume restart
  persistence, bounded task-owned cleanup, and no observed provider, model, or
  tool request. This evidence does not claim TLS, identity, RBAC, hosted
  deployment, non-root operation, or provider quality.

## [0.1.4] - 2026-07-16

### Durable run failure causes

- Added immutable application-database `run_failure_causes_v1` through
  `009_run_failure_cause_v1`; historical failed runs report `not_observed`
  without inferred diagnosis, while new terminal failures atomically persist
  bounded dispatch, execution, or finalization causes.
- Added an additive `failure_cause` field only to
  `GET /api/runs/{run_id}` and a deterministic 16-case proof.
  `GET /api/runs/{run_id}/result`, `409 run_failed`, and the frozen
  `dra.downstream-consumer.v1` fixture remain unchanged.
- The contract does not claim exactly-once execution, hard preemption,
  provider diagnosis, multi-instance high availability, or a billing record.

### Console live authority closure

- Live Backend now renders only real service-owned run status and canonical
  result observations while Static Demo remains isolated.
- Ambiguous create reconciliation reuses the same key and byte-equivalent
  request, and a known `run_id` enables GET-only observation resume without a
  replacement create.
- The loopback-only Console still accepts no credentials and owns no review,
  verification, publication, or delivery authority. It does not claim durable
  browser intent, production deployment, exactly-once execution, or
  live-provider quality.

## [0.1.3] - 2026-07-14

### Durable run dispatch

- Added atomic `run_dispatches_v1` intent creation and migration
  `008_run_dispatch_reconciliation`, with exact verification, no backfill, and
  isolated `.pre-run-dispatch.bak` restore protection.
- Added single-node pre-execution reconciliation, exact start fencing, bounded
  asynchronous retry through three attempts, and deterministic public proof
  artifacts. `status: started` remains an acceptance acknowledgement; the
  contract does not claim exactly-once or running-execution recovery.

## [0.1.2] - 2026-07-14

### Run creation reliability

- Added optional durable `Idempotency-Key` handling for run creation, including
  atomic replay/conflict behavior, concurrent duplicate serialization, and
  Tool Client recovery after a lost response.
- Added a deterministic public reconciliation proof while explicitly excluding
  crash-before-schedule recovery and exactly-once execution claims.

## [0.1.1] - 2026-07-13

### Tool Client

- Added a structured Tool Client golden flow for creating a run, waiting with
  a bounded client deadline, and retrieving the canonical result through
  `--wait --result`.
- Added bounded structured errors for connection, polling, review-required,
  invalid-response, and result-delivery failures.

### Agent Research Operations Console

- Added the React-based Agent Research Operations Console with deterministic
  Static Demo and a bounded loopback-only Live Backend flow for
  `health -> run -> canonical result`.
- Added visual and accessibility QA plus public architecture, setup, and demo
  documentation. The console does not accept credentials or own business
  authority.

### Deterministic contract proof

- Added a deterministic downstream consumer fixture and validator proof for
  status, canonical result, Evidence, fallback, and failure boundaries.

- Added a credential-free deterministic regression gate with eight fixed cases,
  six policy evaluators, reviewed JSON/Markdown baselines, bounded comparison
  output, and stable public error codes.
- Reused Pydantic for structural contracts while keeping DRA policy evaluation,
  deterministic serialization, and authority boundaries project-owned.

### Maintenance

- Completed scoped frontend and CI maintenance for `actions/setup-node`,
  `jsdom`, Vite, and Vitest, with Node compatibility documentation and the demo
  route kept current.

## [0.1.0] - 2026-06-28

### Backend-and-CLI release

- Established Decision Research Agent as the canonical backend service, REST
  API, Tool Client, Docker, and health identity.
- Reworked execution around a DeepAgents-native generic harness, LangChain
  Agent Framework integration, LangGraph runtime configuration, and
  privacy-first LangSmith diagnostics.
- Added canonical run-scoped execution and result delivery through
  `POST /api/runs` and `GET /api/runs/{run_id}/result`.
- Persisted generic Markdown result artifacts and Talent DecisionBrief /
  publication artifacts through service-owned application database contracts.
- Added controlled durable review and controlled evidence verification
  workflows behind explicit disabled-by-default feature flags.

### Verification and evidence

- Added deterministic runtime version reporting for DeepAgents, LangChain,
  LangGraph, LangSmith, FastAPI, Pydantic, and Python.
- Added document contract tests for current framework terminology, canonical
  first-run flow, Markdown-only delivery, and removed surface checks.
- Preserved existing real-source proof, durable review, evidence verification,
  canonical identity, and migration test coverage.

### Breaking Changes

- Pre-v0.1.0 compatibility aliases and task/thread routes were removed from the
  active product surface.
- Pre-v0.1.0 Tool Client shims were removed; use
  `tools/decision_research_agent_tool.py`.
- The repository no longer ships a frontend service.
- File upload/download and in-agent PDF generation are not part of v0.1.0.
- Canonical delivery is Markdown-only delivery through the result endpoint.

### Migration

- Set canonical `DECISION_RESEARCH_AGENT_*` environment variables before
  starting the service.
- Run `python scripts/run_identity_migration.py --db "$DECISION_RESEARCH_AGENT_DB_PATH" --backup "$BACKUP_DB"` for explicit database migration when upgrading an
  existing database outside normal startup.
- Run `python scripts/retire_legacy_database.py --database "$DECISION_RESEARCH_AGENT_DB_PATH" --backup "$BACKUP_DB" --archive "$ARCHIVE_DB"` to archive pre-v0.1.0
  tables; add `--drop-legacy-tables` only during an operator-reviewed cleanup
  window.

## [0.0.1.0] - 2026-06-02

### Added

- Added API key protection for REST API routes and WebSocket connections, with
  development-mode passthrough when `API_SECRET` is unset.
- Added SQLite-backed task persistence so task status can be queried after
  server restarts.
- Added GitHub Actions CI for backend tests and frontend production builds.
- Added Phase 8 production-readiness spec, implementation plan, and public
  evidence documentation.

### Changed

- Switched example LLM configuration toward DeepSeek defaults while keeping
  OpenAI-compatible environment variables.
- Wired frontend API calls to send `X-API-Key`, and WebSocket connections to
  pass `api_key` where browser APIs cannot set custom headers.
- Reduced duplicate Tavily calls by routing the real internet search tool
  through per-session search de-duplication.
- Restored prompt execution-order instructions and normalized prompt config
  line endings.

### Fixed

- Fixed CORS preflight handling so browser requests still work when API key
  auth is enabled.
- Fixed repeated frontend submissions by resetting existing SQLite task rows
  instead of failing on duplicate caller identity.
- Fixed WebSocket auth failures retrying forever by surfacing a clear
  client-side error.
- Fixed evidence docs so benchmark and E2E follow-up status no longer claim
  unsupported token before/after conclusions.
