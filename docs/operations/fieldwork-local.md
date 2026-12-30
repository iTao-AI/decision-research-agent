# Run Fieldwork locally

Fieldwork runs as a local single-operator workbench. Use
`/fieldwork/diagnosis` to work with your own investigation records. The Northstar
Equipment replay at `/fieldwork` ships a separate simulated site investigation.
The Research Console remains at `/`. To submit a general research task from
that console, run the normal DRA backend separately and set its
`DECISION_RESEARCH_AGENT_CORS_ALLOWED_ORIGIN` to the Fieldwork origin, such as
`http://127.0.0.1:7226` for the diagnosis launch below.

## Start an opportunity diagnosis

Use Python 3.11 and Node.js 22.22.2 or newer within 22.x, or 24.15.0 or newer
within 24.x. Start in the root of the extracted release source or a checkout.
Dependency installation can use the package registries.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web \
  --root output/fieldwork-diagnosis --port 7226
```

Open [业务诊断与机会评估](http://127.0.0.1:7226/fieldwork/diagnosis) and
create a project. Follow the [sample case](../../examples/fieldwork/diagnosis-demo/README.md)
or import your own notes and sample table. Choose a locator and click **回读来源**
to open the original passage or row. Edit **我的工作稿**, then **保存工作稿**
or **复制工作稿**. Copy uses the text currently visible, including unsaved edits.
Save before closing if you want to resume those edits later.

Import, local evidence readback, and draft editing work without a model
or Research credentials. Start a new workbench with a separate `--root`
and port. Reuse the same root to reopen projects, historical versions,
proposals and saved drafts after a restart. Choose an existing project from
the workbench or reopen its project link. `--mode` selects the Northstar
analysis path. Diagnosis uses the independent options below.

To prepare a visit, open [the local desk](http://127.0.0.1:7226/desk?view=local)
on the same service. The first tab **现场下一问** works without a model.
[Try a synthetic case](desk-vision-v4.md#现场下一问) and review the
[operator API and native receipt](../reference/fieldwork-next-question.md).

### Import material and read it back

| Material | What the workspace can read |
| --- | --- |
| UTF-8 text or Markdown | Paste or import up to 96 KiB per document. The reader locates passages by line range. |
| UTF-8 CSV | Import up to 96 KiB, with unique nonempty headers, 1–200 equal-width records and at most 32 columns. The header is logical record 1. Numeric calculations use plain decimals. Keep units and the time window in the header or accompanying notes. Calculation citations show total records, nonempty sample size, skipped empty rows, and the underlying cells. |
| Text-layer PDF | Add `--mke /path/to/mke` to the same launch command with an installed compatible MKE CLI. Confirm local processing on import. Use files of at most 8 MiB and eight pages with an extractable text layer on every page. The source reader reopens exact page evidence from the local library. |

For MKE installation and CLI contract details, see the
[after-sales guide](fieldwork-after-sales.md#先用本地模拟表走查).
Keep the original files and MKE data in the same state directory for readback
after restarting. Replacing one material preserves the older source and its
locators for comparison. Both versions have their own model grants.

The Vision v4 integration branch also provides a [Desk preview and local evidence walkthrough](desk-vision-v4.md).

### Configure private diagnosis

Choose one approved tool-calling model route. Put its settings in a private,
operator-managed file outside the checkout, and keep provider credentials
there. This example uses official DeepSeek Flash.

```dotenv
FIELDWORK_DIAGNOSIS_PROVIDER=deepseek
FIELDWORK_DIAGNOSIS_BASE_URL=https://api.deepseek.com
FIELDWORK_DIAGNOSIS_MODEL=deepseek-flash
FIELDWORK_DIAGNOSIS_API_KEY=
```

Fill in the key in that private file, then add the flag to the startup command.

```sh
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web \
  --root output/fieldwork-diagnosis --port 7226 \
  --diagnosis-model-env /path/to/operator-managed.env
```

The provider can be `deepseek` or `openai-compatible`. Enter the exact model
identifier and the approved HTTPS API base, or an HTTP loopback API base for a
local model. Include any required API path prefix, such as `/v1`, before
`/chat/completions`. A non-loopback destination requires a key. Official DeepSeek
uses the thinking adapter and accepts only `deepseek-flash`. Its per-reply
output limit is 16,384 tokens, including reasoning tokens. The diagnosis uses
a single configured route with redirects and automatic retries disabled.
Keep provider SDK debug logging and private-run tracing off.

1. Check the displayed model destination. Grant at least one material version
   that the model may read. Local MKE approval is a separate operation and
   does not grant a model access. For a follow-up, separately grant the
   current saved draft if you want its text included. Any versions cited by
   the draft must also be authorized for that destination.
2. Review the question and start the diagnosis. The model receives the
   question and the approved manifest, then requests specific source spans
   or supported CSV calculations. Prior proposals can enter a follow-up
   only while their original grant basis remains valid. Open decisive
   citations and review omissions and sample sizes in the run history.
3. Compare the proposal with the saved revision at start, including whether
   that revision's text was used. If the current draft has changed, open
   its history before adopting content. Choose what to add, revise and save.
   The operator retains authority over formal business decisions.

A new saved draft revision needs its own grant. Withdraw individual material
grants or use the draft withdrawal control to revoke all draft-version grants
for the project. Withdrawal fences further calls and proposal commit for
affected active runs. Material passages and saved drafts remain locally
readable. Ask the provider about data already sent.

For follow-up diagnosis, add a record or replace the relevant material.
Check which parts of the previous reasoning change and keep your edits when
saving. Refresh or restart to read the saved intent and run history. If
diagnosis was interrupted, start a new run explicitly. A reply that exhausts
its length limit before producing a valid proposal appears in the run history
and leaves the saved draft available.

### Bring public research back to the draft

Run the [isolated public Research service](#run-the-isolated-public-research-service)
and add `--research-api http://127.0.0.1:8761` when starting Fieldwork.
Use Research to check public methods or external benchmarks. Review the actual
question, destination and saved draft revision before sending. The native
Research service receives only the approved public question and request
metadata. A filter detects known local names and source text. Remove
paraphrased or otherwise sensitive details yourself before confirming.

Return to the workspace to open native findings and source citations. Assess
their applicability and transfer relevant material into the working draft as
an intentional edit. Draft editing and saving remain available while Research
is unconfigured or unavailable.

If an acknowledgement is lost, open the saved research entry and use its
recovery control against the original store. It checks for a receipt without
sending the question again. If the original service cannot find or look up
the receipt, the explicit action can resend the same question only after
it passes the current privacy check. Reopening the workspace never creates
a run.

## Start the credential-free replay

Use Python 3.11 and Node.js `22.22.2` or newer within `22.x`, or `24.15.0` or
newer within `24.x`. Start in the root of the extracted release source or a
checkout. Dependency installation can use the package registries. The replay
itself needs no credentials, provider, MKE installation, or external table.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web --mode replay --root output/fieldwork-demo
```

Open [Fieldwork](http://127.0.0.1:7195/fieldwork). This mode uses stored exact
readbacks for the three fictional PDFs shipped under `examples/fieldwork/`
and scripted suggestions. Each page action goes through the local service and
its project database. Upload the bundled files from the extracted source;
regenerated PDF bytes may have different fingerprints. Use a new `--root` for
a fresh project, or reuse it to resume the same project. Previously saved
operator exercises and their data are local to their original machine. These
steps create a separate, reproducible exercise from the source archive.

### Three-minute walkthrough

1. **0:00–0:45** Review the initial recommendation and the frozen interview
   and pilot commitments. In **变更收件箱**, submit the PDF from
   [scenario A](../../examples/fieldwork/A/pilot-arrangement-letter.pdf) as
   new material.
2. **0:45–1:30** Analyze the submitted material. In **阶段评审**, compare the
   prior arrangement to the proposal. Open the demo decision's citation and
   confirm the quoted words and page. Confirm the proposed changes.
3. **1:30–2:15** Reload the workbench, open **交付成果** and download V2 JSON
   and Markdown. The workbench still shows **现场调查**.
4. **2:15–3:00** Submit the identically named
   [scenario B](../../examples/fieldwork/B/pilot-arrangement-letter.pdf) PDF
   as a replacement. The next proposal distinguishes internal rehearsal from
   customer display. Review the previous evidence in the history. In a fresh
   project, [scenario C](../../examples/fieldwork/C/pilot-arrangement-letter.pdf)
   is a receipt that leaves a concrete question for IT.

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

## Run the isolated public Research service

Start a dedicated public-only Research API in its own process and give it a new
SQLite path outside the Fieldwork state directory. In that process environment,
set `LLM_MODEL`, `TAVILY_API_KEY`, and the approved model endpoint and key. For
official DeepSeek, use `LLM_MODEL=deepseek-flash`,
`DEEPSEEK_API_BASE=https://api.deepseek.com` and `DEEPSEEK_API_KEY`. For an
explicit OpenAI-compatible route, provide the exact `LLM_MODEL`,
`OPENAI_BASE_URL` and `OPENAI_API_KEY`. An explicit DeepSeek-compatible
third-party route can use `DEEPSEEK_API_BASE` and `DEEPSEEK_API_KEY`; when
present, these settings take precedence for `deepseek-*` models.

Leave `API_SECRET` and `OPENAI_CUSTOM_HEADERS` unset or empty for this loopback
connection. Start with private connector variables, proxy variables and
tracing unset. Use no private connectors in this process. Keep the generic
Research backend on a separate port and database if you run both.

```sh
mkdir -p output
PYTHON_DOTENV_DISABLED=1 DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH=true \
DECISION_RESEARCH_AGENT_DB_PATH="$PWD/output/public-research.sqlite3" \
LLM_FALLBACK_MODEL=disabled \
  python -m uvicorn api.server:app --host 127.0.0.1 --port 8761 --no-proxy-headers
```

Set the same service origin in Fieldwork with
`--research-api http://127.0.0.1:8761`. Keep both stores to reopen a saved
research association. Stop the Research service for database maintenance.
Reconcile outstanding submissions before restoring a backup. Replacing the
database can change its identity. Overwriting its bytes in place can preserve
the original identity and is unsupported.

## Start supplemental public research from an action

In the [after-sales sandbox](fieldwork-after-sales.md#先用本地模拟表走查),
confirm sample preparation and accept the reviewed walkthrough arrangement.
That action opens a research draft. The original customer reply, work order
and confirmed feedback remain in Fieldwork. The dedicated Research service
receives only the public-method questions and report language shown in the
outbound preview.

Start the [isolated public Research service](#run-the-isolated-public-research-service),
then restart Fieldwork with the same sandbox state and MKE executable.

```sh
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web \
  --root "$fieldwork_state" --mode mke-replay --mke "$FIELDWORK_MKE" \
  --port 7207 --sandbox-bitable --research-api http://127.0.0.1:8761
```

1. In the action queue, use **研究走查方法** on the confirmed sample
   walkthrough. Compare **项目里供我参考的材料** and
   **即将发给研究服务的内容**. Verify the public-method questions and
   report language before submitting the preview.
2. Return to the action while research runs. Use **打开研究报告** when
   results are ready. Check **通用研究发现** and native citations alongside
   **项目事实与原句**. Record an applicability decision or the role to consult
   in **本项目适用判断**.
3. Reopen the action after refresh or restart with the same two databases.
   The judgment and its basis persist. A changed project revision moves
   the prior judgment into history and requires a new applicability check.

To practice without any Research deployment, leave out `--research-api`.
Open the draft to inspect the proposed outbound content. Back on the action,
use **保存待核事项** to record a question and its responsible role locally.
This also works while the Research service is unavailable, and the follow-up
can be read alongside any later research judgment.

If the starting reply was lost, use the draft's explicit retry against the
same Research store. Returning to the action, refreshing, or opening a
report does not submit another run. Research availability is shown separately
from the business action. For formal changes, use the established Fieldwork
review. Saving a research judgment does not authorize any external write.

### Reproduce the research boundaries without provider calls

Use the locked environment from the replay. The Fieldwork integration tests
exercise outbound confirmation, keyed acceptance and recovery over loopback.
The public isolation tests cover deployment and native public execution with
synthetic providers. The diagnosis tests cover grants, exact evidence reads,
and the private harness.

```sh
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m pytest -q tests/integration/test_fieldwork_supplemental_research.py \
  tests/integration/test_fieldwork_diagnosis_research.py \
  tests/unit/test_fieldwork_research_isolation.py \
  tests/test_fieldwork_diagnosis.py tests/test_fieldwork_diagnosis_runtime.py
```

For an independent browser and CLI exercise of the native report reader, use
the [provider-free Research fixture service](research-evidence-delivery.md#temporary-api-for-actual-reader-observation).
That fixture has its own fixed questions. The Fieldwork draft uses the dedicated
public Research service shown above.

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
