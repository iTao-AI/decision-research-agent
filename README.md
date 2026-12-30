English | [中文](README_CN.md)

# Decision Research Agent (DRA)

> A **Decision Copilot** for forward-deployed engineers (FDEs). **Fieldwork Vision Desk** connects raw field notes, role-specific interviews, follow-up evidence, and opportunity diagnosis in one traceable local workbench — integrating **MKE** for verifiable PDF readback and **Decision Research** for supplemental public questions.

[Online Walkthrough (Vision Desk)](https://itao-ai.github.io/decision-research-agent/) · [Documentation Map](docs/README.md) · [Latest Release v0.2.2](https://github.com/iTao-AI/decision-research-agent/releases/latest) · [Architecture](docs/architecture.md)

**[Choose a question for a four-minute visit](docs/evidence/fieldwork-four-minute-visit.md)** (Chinese). A new tool cut sorting time. Did it save the shop any work? In the current checkout, [open the local desk](docs/operations/desk-vision-v4.md), compare two rows and save your own question. You can attach a later record without changing that question. These steps work offline.

![DRA v0.2.2 Vision Desk — Business Discovery and Competing Explanations](examples/fieldwork/vision-desk-tour/assets/discovery.png)

## Local Desk Workflow: From Field Notes to Governed Handoff

1. **Cold Intake & Business Discovery**: Import field notes, interview transcripts, or small tables. Explicitly grant which material versions a configured model may read to generate a business map covering the next decision, competing explanations, missing evidence, and role-specific interview questions.
2. **Follow-Up Re-Evaluation**: Add new evidence and compare the next candidate against the confirmed version — inspecting exactly which earlier judgments changed and opening the exact cited passages ([follow-up view](examples/fieldwork/vision-desk-tour/assets/evolved.png)).
3. **Opportunity Diagnosis & Human Handoff**: Carry verified hypotheses into Opportunity Diagnosis, then edit, save, and copy the working draft ([draft view](examples/fieldwork/vision-desk-tour/assets/draft.png)). Reopen the project anytime to recover the evidence chain and draft.

## Three Core Engineering Judgments

- **Service-owned facts stay authoritative**: The UI renders a readable projection and models propose candidates; the application database (`ResearchRun`, `EvidenceLedger`, review state, and canonical result endpoint) remains the sole business authority.
- **Evidence, citation, and verification are separate gates**: A cited claim is not automatically verified, and a visual state is never a decision. Formal business judgments and external handoffs stay with the operator.
- **Failure stays visible and fail-closed**: Insufficient evidence, invalid citations, or tool failures remain review-required with a bounded durable `failure_cause` and fenced terminalization — never manufacturing a canonical report.

## Architecture & Deterministic Verification

DRA separates framework runtime from application-owned business state and protects core contracts with 9 provider-free CI proofs defined in `.github/workflows/ci.yml`:

| Layer | Core Stack | Authority & Responsibility |
| :--- | :--- | :--- |
| **Workbench & Console** | React / TypeScript (`frontend`) + `fieldwork` | Vision Desk (`/desk?view=local`), Opportunity Diagnosis, and Research Console; consumes canonical API contracts without owning backend state |
| **Orchestration & API** | Python 3.11 · FastAPI · LangChain · DeepAgents · LangGraph | `run_id`-scoped durable execution, optional `Idempotency-Key` reconciliation, and LangGraph durable checkpoints |
| **Diagnostics & Evidence** | LangSmith (privacy-first tracing) + MKE CLI | Redacted execution diagnostics and traceable local PDF page readback |
| **Business Authority** | Application DB (`ResearchRun` / `EvidenceLedger`) | Source of truth for runs, versioned grants, evidence, review, verification, and canonical delivery |

**Required CI Proof Highlights** (full commands, CLI flags, Core API, and Loop Kernel contracts in [Runtime & Verification Reference](docs/reference/runtime-and-verification.md)):
- **Agent Evaluation Regression Gate** (8 deterministic cases, 6 evaluators) & **Sensitivity Gate v2** (3 healthy persistence replay pairs + synthetic negative controls to catch evaluator false positives).
- **Evidence-Gated Loop Kernel**, run creation idempotency, dispatch reconciliation, crash-safe execution recovery, bounded `failure_cause`, bounded live producer contract check, and secure local runtime proof.

> **Verification Boundary**: The online walkthrough and `/fieldwork` replay use synthetic business records and real local captures; the local `/desk` route holds a concept demo for later stages. Public demos verify product interaction and engineering contracts, not a hosted multi-tenant production deployment.

## Quick Start (Local Vision Desk)

Requires Python 3.11 and Node.js `22.22.2+` (22.x) or `24.15.0+` (24.x). Cold intake, source readback, and draft editing work without any model key; **model-assisted generation (business maps, interview plans, follow-up re-evaluation, and diagnosis proposals) requires configuring a model provider and explicitly granting specific material versions** (see [Fieldwork Local Setup](docs/operations/fieldwork-local.md) for model, MKE PDF readback, and optional Research service configuration):

```bash
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps --requirement constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build

PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m fieldwork.web --mode replay --root output/vision-desk --port 7287
```

Open `http://127.0.0.1:7287/desk?view=local` to run the Local Vision Desk.

<details>
<summary>More Ways to Run: Full FastAPI Backend, CLI Tool Client, and Zero-Dependency Static Demo</summary>

- **Backend + CLI**: Copy `.env.example` to `.env`, configure your model provider, start `python api/server.py`, verify `http://127.0.0.1:8000/health`, and run:
  ```bash
  python tools/decision_research_agent_tool.py doctor
  python tools/decision_research_agent_tool.py run \
    --query "Compare the evidence behind the proposed decision" \
    --wait --result
  ```
  See [Getting Started](docs/getting-started.md) and [Runtime & Verification Reference](docs/reference/runtime-and-verification.md).
- **Zero-Dependency Static Demo**: Inside `frontend/`, run `npm ci && npm run dev -- --host 127.0.0.1` and open `/?showcase=overview`, `/?showcase=evidence`, or `/?showcase=blocked`.
- **MKE PDF Readback & Supplemental Research**: See [Fieldwork Local Setup](docs/operations/fieldwork-local.md) and [After-Sales Walkthrough](docs/operations/fieldwork-after-sales.md).

</details>

## AI-Native Development

The project owner leads product direction, scope trade-offs, architecture boundaries, evaluation criteria, and release acceptance — orchestrating **Gemini** (Vision Desk interface design and implementation) and **Codex** (backend integration, harness hardening, automated regression, and Chromium end-to-end verification). See [AGENTS.md](AGENTS.md) and [v0.2.2 Release Notes](docs/releases/v0.2.2.md).

## Documentation & License

- [Documentation Map](docs/README.md) · [Architecture Deep Dive](docs/architecture.md) · [Framework & Runtime Boundaries](docs/decisions/framework-runtime-boundaries.md) · [Runtime & Verification Reference](docs/reference/runtime-and-verification.md) · [Evidence Index](docs/evidence/README.md) · [Inspectable Research Findings](docs/operations/research-evidence-delivery.md) ([Native Proof](docs/evidence/research-evidence-delivery-v1.md)) · [Security Policy](SECURITY.md)
- License: [MIT](LICENSE)

<details>
<summary>Additional Reference & Historical Release Links</summary>

- [API Contract](docs/reference/api-contract.md) · [Secure Local Runtime Operations](docs/operations/secure-local-runtime.md) ([Secure Local Runtime v1 Proof](docs/evidence/secure-local-runtime-v1.md)) · [Bounded Live Producer Evaluation](docs/reference/bounded-live-producer-evaluation.md) · [Evidence-Gated Loop Kernel](docs/reference/evidence-gated-loop-kernel.md) ([canonical JSON](docs/evidence/evidence-gated-loop-kernel-v1.json))
- [v0.2.2 Release Notes](docs/releases/v0.2.2.md) · [v0.2.1 Release Notes](docs/releases/v0.2.1.md) · [v0.2.0 Release Notes](docs/releases/v0.2.0.md) · [v0.1.9 Release Notes](docs/releases/v0.1.9.md) ([v0.1.9 tag](https://github.com/iTao-AI/decision-research-agent/releases/tag/v0.1.9)) · [v0.1.8 Release Notes](docs/releases/v0.1.8.md) · [v0.1.7 Release Notes](docs/releases/v0.1.7.md) · [v0.1.6 Release Notes](docs/releases/v0.1.6.md) · [v0.1.5 Release Notes](docs/releases/v0.1.5.md) · [v0.1.4 Release Notes](docs/releases/v0.1.4.md) · [v0.1.3 Release Notes](docs/releases/v0.1.3.md) · [v0.1.2 Release Notes](docs/releases/v0.1.2.md) · [v0.1.1 Release Notes](docs/releases/v0.1.1.md) · [v0.1.0 Release Notes](docs/releases/v0.1.0.md)

</details>

