# Run Fieldwork locally

Fieldwork runs as a local single-operator workbench. The [opportunity diagnosis guide](#start-an-opportunity-diagnosis) starts with your own records. The Northstar Equipment replay at `/fieldwork` ships a separate simulated site investigation. The existing
research console remains at `/`. Run the normal DRA backend separately if
you want to submit a new general research task from that console. Configure
its `DECISION_RESEARCH_AGENT_CORS_ALLOWED_ORIGIN=http://127.0.0.1:7195`
when opening the console from Fieldwork's default address. Use the actual
Fieldwork origin if you change the host or port.

## Start an opportunity diagnosis

From a checkout with the locked Python dependencies and a built frontend:

```sh
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 python -m fieldwork.web \
  --root output/fieldwork-diagnosis --port 7226
```

Open [现场诊断](http://127.0.0.1:7226/fieldwork/diagnosis). Create a project,
paste or upload UTF-8 text or Markdown, and import a small UTF-8 CSV.
Use unique headers and up to 200 records and 32 columns. CSV references count
logical records with the header at position 1. Column summaries report the
total and nonempty sample sizes, skipped empty rows, and the underlying cells.
Numeric operations accept plain decimal numbers. Keep the measurement unit and
time window in the header or accompanying notes. Text and CSV inputs are
limited to 96 KiB each. To include a text-layer PDF, add `--mke /path/to/mke`
and confirm local processing on import. Split PDFs into at most eight pages
and stay within 8 MiB per file.

Use a separate `--root` and port from any existing workbench.
Keep the same root to reopen projects, prior proposals and drafts after a
restart. Without a model you can still import, read, save and copy your
draft.

### Configure private diagnosis

Start the Fieldwork service with
`--diagnosis-model-env /path/to/operator-managed.env` only when you have an
approved single model route for your materials. Set these fields in the
operator-managed file.

- `FIELDWORK_DIAGNOSIS_PROVIDER` accepts `openai-compatible` or `deepseek`.
- `FIELDWORK_DIAGNOSIS_BASE_URL` is that route's HTTPS API base, or an HTTP loopback
  API base. Include the provider's path prefix when required.
- `FIELDWORK_DIAGNOSIS_MODEL` is the exact model identifier. For the official
  DeepSeek route use `deepseek-flash` at `https://api.deepseek.com`. Fieldwork
  uses the DeepSeek thinking adapter and a single destination. Each official
  DeepSeek reply has a 16,384-token output limit, including reasoning tokens.
- `FIELDWORK_DIAGNOSIS_API_KEY` holds that destination's credential when required.

The workspace displays the configured destination. Grant model processing
to each version you intend it to use. For follow-up diagnosis, grant your
current saved working draft separately if desired. Review the question before
starting. The model can read approved source passages or rows and recompute
whole-column summaries. Open the cited sources to check decisive statements
and sample sizes. The run also lists reads and remaining omissions.

Each proposal shows the saved revision at start and whether its text was
included in the model input. When the current saved draft has since changed,
compare it with the startup revision in draft history before adopting any
part of the proposal. Keep your working draft open beside the proposal.
Add only the parts you want, make your own edits and save. Copy retrieves the
visible draft locally. A retained draft whose evidence is later withdrawn stays readable. Withdraw
the relevant version's processing grant to stop further use. During an
active run withdrawal blocks subsequent calls and result commit. Check your
provider for data already sent. A new draft revision requires a new grant
for model use.

For a follow-up, add a new record or replace a material with a new version.
Replacements retain the older source for local review and preserve its
separate grant. Ask the model to explain the conflict and identify what
changes. Compare its proposals and preserve your own wording on save.
A page refresh or service restart preserves submitted intent. An interrupted
diagnosis needs a new explicit start. A model completion that reaches its
length limit without a proposal leaves the saved working draft available and
shows a length-limit failure in the run history.

### Bring public research back to the draft

Use the isolated Research service command under
[Supplemental public research](#start-supplemental-public-research-from-an-action).
Use a separate database and port, and add its loopback origin with
`--research-api` when starting Fieldwork. The research service must have its
own approved public model and search routes. Before sending, review the
actual question, its displayed destination and the draft revision it supports.
Use public methods and remove confidential details. A filtered request is a
second check for known local text and names. The operator is responsible for
catching paraphrased or otherwise sensitive details.

Return to the workbench to open the native findings and source citations.
Record their applicability to the problem and merge only what you intend to
retain. Your working draft remains available while research is unconfigured
or unavailable. If an acknowledgement is lost, open the saved research
entry and use its recovery control. The workbench checks the original store
for the accepted run without sending the question again. You can recover
it even if you later recorded the question in your private draft. If there
is no receipt or the older service cannot look it up, an explicit retry can
resend the original question only if it passes the current privacy check.
Reopening the workbench makes no new submission.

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

## Start supplemental public research from an action

Use the [after-sales sandbox](fieldwork-after-sales.md#先用本地模拟表走查) to
confirm sample preparation and accept the reviewed walkthrough arrangement.
The confirmed action opens a research draft. The original customer reply,
work order and confirmed feedback stay in Fieldwork. A separate Research
service receives the public-method questions and report language shown in
the draft's outbound preview.

Run the Research API as an explicit public-only deployment with a new,
dedicated SQLite path. Provide the selected model endpoint and credential,
the Tavily credential, and no private connectors, tracing or provider proxies
in that process. Set `LLM_MODEL`, `TAVILY_API_KEY`, `OPENAI_BASE_URL` and
`OPENAI_API_KEY` in the private process environment. For a `deepseek-*` model,
`DEEPSEEK_API_BASE` and `DEEPSEEK_API_KEY` take precedence over their OpenAI
counterparts when set. Use `deepseek-flash` at `https://api.deepseek.com` for
official DeepSeek. Leave `API_SECRET` and `OPENAI_CUSTOM_HEADERS` empty or unset
for this loopback connection. A separately
configured general Research service can continue on its own port and database.

```sh
mkdir -p output
PYTHON_DOTENV_DISABLED=1 DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH=true \
DECISION_RESEARCH_AGENT_DB_PATH="$PWD/output/public-research.sqlite3" \
LLM_FALLBACK_MODEL=disabled \
  python -m uvicorn api.server:app --host 127.0.0.1 --port 8761 --no-proxy-headers

# In the Fieldwork terminal, restart with the same sandbox state and MKE executable.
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
Stop the Research service for database maintenance. Moving or replacing its
SQLite file changes the identity used for retry on startup. Reconcile
outstanding requests before any backup restore. Overwriting an existing
database file in place can preserve its identity and is unsupported.

### Reproduce the research boundaries without provider calls

Use the locked environment from the replay. The Fieldwork integration tests
exercise outbound preview, keyed acceptance and recovery over loopback with a
controlled Research HTTP peer. The isolation tests exercise the native public
run with a synthetic model and search fixture.

```sh
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m pytest -q tests/integration/test_fieldwork_supplemental_research.py \
  tests/unit/test_fieldwork_research_isolation.py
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
