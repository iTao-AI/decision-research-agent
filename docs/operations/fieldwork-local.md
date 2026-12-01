# Run Fieldwork locally

The Fieldwork workbench is a local single-operator workflow for the simulated
Northstar Equipment customer case. It starts at site investigation. The existing
research console remains at `/`. Run the normal DRA backend separately if
you want to submit a new general research task from that console. Configure
its `DECISION_RESEARCH_AGENT_CORS_ALLOWED_ORIGIN=http://127.0.0.1:7195`
when opening the console from Fieldwork's default address. Use the actual
Fieldwork origin if you change the host or port.

## Start the credential-free replay

Install the repository's locked Python and frontend dependencies, then run
from the repository root. Use a new state directory for a fresh project.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --root output/fieldwork-demo
```

Open [Fieldwork](http://127.0.0.1:7195/fieldwork). This mode uses stored exact
readbacks for the three fictional PDFs shipped under `examples/fieldwork/`
and scripted suggestions. Each browser operation still goes through the
local service and durable project database.

### Three-minute walkthrough

1. **0:00–0:45** Review the initial recommendation and the frozen interview
   and pilot commitments. In **变更收件箱**, submit the PDF from
   `examples/fieldwork/A/` as new material.
2. **0:45–1:30** Analyze the submitted material. In **阶段评审**, compare the
   prior arrangement to the proposal. Open the demo decision's citation and
   confirm the quoted words and page. Confirm the proposed changes.
3. **1:30–2:15** Reload the workbench, open **交付成果** and download V2 JSON
   and Markdown. The workbench still shows **现场调查**.
4. **2:15–3:00** Submit the identically named PDF from `examples/fieldwork/B/`
   as a replacement. The next proposal distinguishes internal rehearsal from
   customer display. Review the previous evidence in the history. Use the C
   document to see an acknowledgement leave a concrete question for IT.

Before starting another workflow, use a fresh state directory or build on the
recorded history. Closing the page and restarting the service preserve state.

The confirmed plan and pending proposal are displayed separately. The overview
lists the demo, live access, and interviews as parallel items. In the review,
use the follow-up owner and the unresolved question to see who needs to act
and what needs confirmation. Accepting a review records the plan; it leaves
external permissions pending and does not advance the stage.

If a cited document is replaced, or a pending proposal cites new material and
changes a recommendation that depends on authorization, the workbench flags
the affected plan and the latest delivery for review. The previous confirmed
snapshot and HTML remain available with their original content and fingerprints.
The field investigation still shows independently supported work that can continue.

## Start supplemental public research from an action

The after-sales project offers a research draft from a confirmed action to
walk through prepared samples. The action uses the original customer reply,
work order and confirmed feedback in Fieldwork. A separate Research service
receives the public-method questions that the operator reviews on the draft.

Run the Research API as an explicit public-only deployment with a new,
dedicated SQLite path. Provide the selected model endpoint and credential,
the Tavily credential, and no private connectors, tracing or provider proxies
in that process. Leave the Research API secret unset for this loopback-only
connection. Keep provider credentials in the operator's private service environment.
For a local HTTP model fixture, use an explicit loopback address. An
independently configured general Research service can continue on its own
port and database.

```sh
DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH=true \
DECISION_RESEARCH_AGENT_DB_PATH=/absolute/path/to/public-research.sqlite3 \
LLM_FALLBACK_MODEL=disabled \
  python -m uvicorn api.server:app --host 127.0.0.1 --port 8761 --no-proxy-headers

PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web \
  --root output/fieldwork-demo --research-api http://127.0.0.1:8761
```

1. In the action queue, open the research draft from the confirmed sample
   walkthrough. Review the local evidence separately from the question set
   and report language the Research service will receive. Edit only the
   public-method questions, then check the outbound preview and submit.
2. Return to the action while research runs. Reopen the linked report to
   read native findings and citations. Compare them with the separately
   shown business facts. State how a finding applies and name the role to
   consult if the evidence is insufficient.
3. Reopen the action after refresh or restart with the same two databases.
   The judgment and its basis persist. A changed project revision moves
   the prior judgment into history and requires a new applicability check.

Use **保存待核事项** to record a question and the role who can answer it
even before submitting research or while the Research service is unavailable.
The follow-up stays in Fieldwork, alongside any later research judgment.

If the starting reply was lost, use the draft's explicit retry against the
same Research store. Returning to the action, refreshing, or opening a
report does not submit another run. Research availability is shown separately
from the business action. For formal changes, use the established Fieldwork
review. Saving a research judgment does not authorize any external write.
Stop the Research service for database maintenance. Moving or replacing its
SQLite file changes the identity used for retry on startup. Reconcile
outstanding requests before any backup restore. Overwriting an existing
database file in place can preserve its identity and is unsupported.

### Resume the same project after a new reply

1. In a fresh replay, submit and analyze the PDF from
   `examples/fieldwork/C/` as **客户 IT 收件回执**. Accept the follow-up plan,
   download the V2 brief from **交付成果**, and close the browser session.
2. Open **项目现场** again with the same service state. **行动队列** puts work
   that can continue first, then shows what still needs a reply and who owns
   each item. Find the two separate permissions and the interview that can
   continue while waiting.
3. Upload the A PDF as new material named **客户 IT 补充回函**. The inbox
   highlights this upload and identifies the version still confirmed. Analyze
   the highlighted row. In **阶段评审**, **本次建议的变化** compares the previous
   and proposed actions by area. Open the frozen quotation for the changed
   demo arrangement before deciding. Returning the proposal preserves V2.
4. Accept the new arrangement and reopen **项目现场**. Preparing the
   anonymized demo samples can now proceed, live access still needs a reply,
   and the interview continues during site investigation. In **交付成果**,
   open **查看 V2 安排与依据** to read the historical snapshot and its C
   quotation. The original V2 downloads remain available.

## Use a real MKE library

For the paired after-sales workflow, use the
[work-order and test-table guide](fieldwork-after-sales.md).

Use the independently installed MKE CLI compatible with the v1 catalog,
scoped search and exact evidence read contracts. Pass its executable path
on the server command line. The workbench chooses the project database.

```sh
python -m fieldwork.web --mode mke-replay --mke /path/to/mke --root output/fieldwork-mke
```

`mke-replay` uses real PDF intake, scoped search, bounded browse and exact
read, with scripted suggestions. A local text-layer PDF is kept under its
content digest. Reuse the same state directory for replaying a response that
may have been lost. The browser does not configure paths.

An explicit `--mode live` uses the configured `DEEPSEEK_API_KEY` and the
official `deepseek-flash` endpoint. The operator can pass `--env-file` for
their private service configuration. By default the service permits one
model request per process, with a 12,000-byte input cap and 1,600 output
tokens. It sends the verified passages and project context, with zero
external search or tools. Inspect the source provenance and semantic support
before accepting. Use isolated state for replay and live exercise runs.

## Build and register a confirmed HTML brief

Save the desired confirmed JSON version from **交付成果**. Review which
material is approved for sharing, then follow the
[decision-html skill](../../operator-skills/decision-html/SKILL.md). For the fictional
demo, a local operator can use:

```sh
python operator-skills/decision-html/scripts/render_brief.py confirmed-v2.json fieldwork-v2.html --fictional
python -m fieldwork.web --root output/fieldwork-demo --register-html 2 fieldwork-v2.html
```

The service verifies that the HTML identifies V2's snapshot and registers the HTML bytes and SHA-256. A registered version
can be opened or downloaded from the workbench. Old versions can be revisited.
Inspect the downloaded file offline and use the evidence disclosures to
check the selected excerpts.

## Local interface

The opt-in service binds to IPv4 loopback. It rejects cross-origin writes and
hosts other than loopback. It owns all storage paths and accepts an explicit
replacement ID, which belongs to the current version of that material.
Select a PDF with an extractable text layer on every page. A failed or
unsupported PDF leaves the previous confirmed plan and unaffected work intact.

All routes below are relative to `/api/fieldwork/projects/northstar`.

| Method and resource | Contract |
| --- | --- |
| `GET /` (project path with no suffix) | Project stage, current execution mode, confirmed plan, optional intake or proposal, material versions and registered HTML fingerprints |
| `POST /materials?title=&replace=` | Raw `application/pdf`, up to 8 MiB. Omit `replace` to add a new document. Retry the same name, bytes and replacement target if a receipt was lost. |
| `POST /analysis` | JSON `{material_id}` for one current material. Optional `work_order_id` pairs a separate current work order with the correspondence. The case proposal carries both frozen sources and a structured case review. |
| `POST /review` | JSON `{proposal_id, decision, feedback}`, with `accept` or `return`. Return requires feedback. Stale proposals receive HTTP 409. |
| `POST /progress` | JSON `{sample_prepared: true}` records preparation for the original single-material workflow. A paired case uses the sample readback confirmation below. |
| `GET /health` | Fieldwork state readiness, analysis mode and configured connector type. It performs no external test. |
| `GET /walkthrough` | Local state for the single preparation task and the current eligible preview, if any. The read makes no external call. |
| `POST /walkthrough/preflight` | JSON `{}`. Run explicit, read-only field and known-row checks on the configured test table. |
| `POST /walkthrough/authorize` | JSON `{preview_id, authorized: true}`. Authorize the exact decision revision, target and payload. Save one durable create intent before contacting the provider. Repeating it reads the existing intent. |
| `POST /walkthrough/reconcile` | JSON `{action_id}`. Search the configured original table for the exact action. Record ambiguity without creating another row. |
| `POST /walkthrough/confirm` | JSON `{action_id, readback_digest, verified: true}`. Confirm the independently checked pair against current materials and decision, making it available to the next paired analysis. |
| `GET /research` and `GET /research/{id}` | Read the current action's draft or a saved association. An accepted association reads the original Research store for status, findings and report. These reads cannot create a run. |
| `POST /research/{id}/submit` | JSON `{questions, report_language}`. Save the reviewed public scope and native create key before requesting a run. |
| `POST /research/{id}/retry` | JSON `{}`. Check an uncertain acceptance with the same request, key and Research store. |
| `POST /research/{id}/assessment` | Record the operator's judgment against the native findings artifact and current project revision. This endpoint leaves the formal plan unchanged. |
| `POST /research/{id}/follow-up` | JSON `{revision, note, owner}`. Record a local question and responsible role for the current action, without creating a research run or changing the formal plan. |
| `GET /history` and `GET /proposals/{id}` | Read the published revisions and past proposals, including their original quotations. |
| `GET /proposals/{id}/evidence/{id}/live` | Compare that frozen reference against an exact current read. Explicitly reports unavailable evidence, while preserving the frozen quotation. |
| `GET /exports/{version}.{format}` | Read a confirmed snapshot as JSON or Markdown, or serve the independently registered HTML. Add `?download=true` to download the HTML. |

Material `material_version` is DRA's version within one logical document.
Evidence records also include the MKE Publication `revision` and both run IDs.
Fieldwork errors use `detail.code` and `detail.message`. The analysis audit
lives in the local project database. Its inputs show the exact admitted passages,
their source and publication identity, page and UTF-8 byte offsets. Live results
also record the request fingerprint and the provider usage when available.
