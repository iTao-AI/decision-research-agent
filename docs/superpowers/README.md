# Superpowers Workspace

This directory stores active, approved, public-neutral specifications and plans
and selected retained completed implementation records. Current release records
are in [docs/releases](../releases/).

This directory is artifact storage, not a workflow phase or current contract
authority. Code and tests are the primary implementation authority. Accepted
architecture decisions and current reference documentation outrank plans when
they conflict. Historical skill or subagent instructions describe their
original execution only and do not override the current repository
[`AGENTS.md`](../../AGENTS.md).

When implementation finishes, promote durable decisions into ADRs or reference
documentation. Retained completed records remain implementation history, not
current authority. Do not delete or rewrite historical specifications or plans
solely because they are complete.

Private rationale, raw prompts, transcripts, local paths, generated review
artifacts, and tool-specific restore data never belong in this directory.

## Opportunity diagnosis

- [v0.2.1 release scope and verification](../releases/v0.2.1.md)
- [Implementation and framework decisions](plans/2026-12-04-fieldwork-opportunity-diagnosis.md)
- [Fieldwork authorization and evidence](../decisions/fieldwork-local-authority.md)

## v0.2.0 Source Release Notes

- [Release notes](../releases/v0.2.0.md)
- [Fieldwork authority and supplemental research](../decisions/fieldwork-local-authority.md)
- [Latest published stable release](https://github.com/iTao-AI/decision-research-agent/releases/latest)

## v0.1.9 Publication Record

- [Release notes](../releases/v0.1.9.md)
- [Approved implementation plan](plans/2026-09-01-v0-1-9-bounded-release-implementation-plan.md)

The v0.1.9 publication record binds the reviewed tree, tag, GitHub Release,
and archive proof. Current code, tests, release notes, Git identities,
hosted checks, and public Release state remain authoritative.

## Historical v0.1.8 Release Records

- [Approved design](specs/2026-07-30-v0-1-8-tool-safety-and-runtime-closure-design.md)
- [Approved implementation plan](plans/2026-07-30-v0-1-8-tool-safety-and-runtime-closure-implementation-plan.md)

Current code, tests, release notes, Git identities, hosted checks, and public
Release state remain authoritative.

## Historical v0.1.7 Release Records

- [Approved design](specs/2026-07-29-v0-1-7-evidence-governed-reliability-release-design.md)
- [Approved implementation plan](plans/2026-07-29-v0-1-7-evidence-governed-reliability-release-implementation-plan.md)

Phase A and Phase B are separately reviewed release records. Current code,
tests, release notes, Git identities, hosted checks, and public Release state
remain authoritative.

## Current Crash-Safe Recovery Records

- [Approved design](specs/2026-07-28-crash-safe-agent-run-recovery-v1-design.md)
- [Approved implementation plan](plans/2026-07-29-crash-safe-startup-convergence-v1-implementation-plan.md)
- [Current operator runbook](../operations/run-execution-recovery.md)

The spec and plan are implementation records; current code, tests, ADRs,
reference contracts, and the runbook remain authoritative.

## A field question worth the next visit

See the [local design](specs/2026-12-30-fieldwork-next-question-design.md) and
[implementation and acceptance plan](plans/2026-12-30-fieldwork-next-question-implementation.md)
for a second visit grounded in inspected records and an editable question.
