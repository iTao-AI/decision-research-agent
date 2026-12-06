# PRD: Decision Research Agent

## Product Overview

DRA is a context-aware Decision Copilot for forward-deployed engineers (FDEs).
Its product goal is to reduce the work of finding an important question,
organizing its evidence, and making a sound handoff. Fieldwork is the local
project desk. Decision Research investigates public questions when approved.
MKE provides traceable local knowledge and PDF evidence.

The current release focuses on investigation and opportunity diagnosis. In
Vision Desk, operators start from natural field records, review a candidate
business map and role-specific interview prompts, revise their understanding
after a supplement, and turn a hypothesis into an editable working draft.
Operators confirm their own map, working draft, and business actions.

The original evidence-driven Research service remains available through
its console, HTTP API, WebSocket monitoring and Python Tool Client.
[Vision Desk operations](operations/desk-vision-v4.md) ·
[Release evidence](evidence/fieldwork-vision-release.md)

## Target Users

- FDEs and AI delivery practitioners preparing discovery interviews, deciding
  what to validate, or handing a reviewed working draft to a teammate.
- Agent and LLM application engineers who need a reference implementation for
  evidence-governed long-task research.
- Operators or first-party automation that need run-scoped research execution
  and bounded result retrieval.
- HR or hiring-intelligence workflows that need traceable capability signals
  from declared evidence.

## Core Value

1. **Evidence-governed delivery**: findings, claims, review bundles, and
   DecisionBrief outputs bind to persisted evidence snapshots instead of raw
   prompt text.
2. **Framework-native execution**: DeepAgents handles harness behavior, skills,
   middleware, runtime context, and tool filtering while the service layer owns
   business state.
3. **Auditable run lifecycle**: `ResearchRun`, evidence, review, verification,
   publication, and canonical result state are persisted in the application DB.
4. **Operator-safe gates**: durable HITL and evidence verification are
   default-disabled and require explicit readiness checks before use.

## Core Capabilities

| Capability | Description | Status |
|---|---|---|
| Local Vision Desk | Natural intake, versioned evidence, business discovery, targeted interviews, follow-up and hypothesis-to-diagnosis handoff | Implemented |
| Human-owned work | Saved and revisioned maps, interview progress and working drafts, source readback and recovery | Implemented |
| Optional knowledge and public research | Local MKE page readback and a separate native Research service for a confirmed public question | Implemented |
| Canonical run execution | `POST /api/runs` creates a run-scoped execution with `thread_id`, `run_id`, and `segment_id` | Implemented |
| Reliable run creation | Optional idempotent create reconciles a lost response without creating a replacement run | Implemented |
| Durable pre-start dispatch | Persisted intent, bounded leases, and reconciliation protect the pre-start dispatch boundary | Implemented |
| Durable failure cause | Terminal failures persist a bounded phase and cause without inferred diagnosis | Implemented |
| Canonical result delivery | `GET /api/runs/{run_id}/result` returns bounded deliverable artifacts only when ready | Implemented |
| Generic research profile | DeepAgents-native generic harness with read-only skills and approved tools | Implemented |
| Talent Hiring Signal profile | Restricted profile, declared evidence scope, deterministic review bundle and DecisionBrief | Implemented |
| Evidence preservation | Timeout, cancellation, and completion paths preserve frozen evidence through fenced finalization | Implemented |
| Durable HITL feasibility | Single-node SQLite review gate, disabled by default, with 13-gate safety report | Implemented |
| Evidence verification authority | Append-only human verification decisions and revisioned publications | Implemented |
| Tool Client integration | Canonical Python client for health, run, result, review, and evidence commands | Implemented |
| Agent Research Operations Console | One bounded user-authored generic research question plus explicit known `run_id` re-entry after refresh through keyed create/status/result observation, strict response identity, health-gated GET-only resume, and rendering limited to service-owned status plus the canonical result | Implemented |

## Product Directions Beyond v0.2.2

Proactively identify affected decisions when work changes, support teams
through more delivery stages, and use project feedback to improve handoffs.
The concept scenario shows ideas for requirements planning, ROI, delegated
work, rollout outcomes and learning across projects. These stages currently
use simulated content.

## Success Criteria

- From a new record, produce a reviewable question, competing explanations and
  next evidence to request. A colleague can inspect the basis and recover the
  working draft with its sources.
- Report model quality, human review effort and handoff usefulness separately
  from execution and persistence checks.

- Backend test suite passes on clean checkout.
- Active files use the canonical technical identifier
  `decision-research-agent`.
- Canonical identity scanner returns no violations.
- `docker compose config --quiet` succeeds with a generated `.env`.
- Durable review and evidence verification remain disabled by default.
- API and Tool Client docs describe only active public contracts.
- Frontend test, type/lint, build, and dependency audit gates pass.

## Technical Constraints

- Agent framework: LangChain.
- Runtime foundation: LangGraph.
- Research harness: DeepAgents.
- Trace diagnostics: LangSmith, privacy-first, not a business ledger.
- Business ledger: application SQLite database through service-owned
  repositories.
- Deployment target: backend Docker service plus optional MySQL dependency.
- UI: the separately built Agent Research Operations Console can create a
  ResearchRun and consume canonical API/result contracts, but never becomes
  business authority.

## Current Non-Goals

- Multi-tenant deployment, RBAC, Postgres, or multi-replica coordination.
- Runtime Async Subagents beyond the approved profile architecture.
- LLM-based evidence verification authority.
- Browser automation or automatic real-source proof fetching.
- Public hosted research execution or authenticated browser access.
- Frontend-owned review, verification, publication, or delivery state.
- Run list/history, browser persistence, or reconstruction of an ambiguous POST
  after page refresh.
- Chat, multi-turn interruption, run cancellation, or task editing.
- Legacy task/thread API compatibility.

## Change Log

| Date | Change |
|---|---|
| 2026-05-19 | Initial PRD created |
| 2026-06-26 | Rewritten for v0.1.0 canonical backend, DeepAgents-native harness, and legacy runtime removal |
| 2026-06-30 | Added the separately built Agent Research Operations Console and bounded local Live Backend consumer flow |
| 2026-07-16 | Added v0.1.2-v0.1.4 run reliability and Console observation capabilities |
| 2026-09-01 | Added bounded browser-session-only Live Backend research question input and explicit known `run_id` GET-only re-entry without changing backend authority |
| 2026-12-06 | Set the FDE decision-support scope and document the shipped Vision Desk workflow and future concepts |
