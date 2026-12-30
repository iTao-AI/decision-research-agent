# Fieldwork visit question v1

[Local walkthrough](../operations/desk-vision-v4.md) · [Authority](../decisions/fieldwork-local-authority.md) · [API index](api-contract.md)

## Native diagnosis

Run the existing private `DiagnosisWorkspace` with a `DiagnosisRunner`. Configure
one destination and grant each exact material version before calling
`start(project, key, question, destination)`. Only execute a new running intent.
Use the existing run key for receipt recovery. Read back the proposal by run ID
from `view(project)["proposals"]`. Never assume the newest proposal belongs to
the request. A host still verifies its own authorization, project, run,
destination, selected file bindings and current withdrawal state on each use.

The optional `proposal.next_question` has a versioned object value or null.
An absent field, null, or unknown version means the host should omit the card.
The following synthetic response shows the object in isolation. IDs are abbreviated.

```json
{
  "version": 1,
  "project_id": "project1",
  "run_id": "run2",
  "previous_proposal_id": "run1",
  "origin": "model",
  "case": {"material_id": "table1", "version": 1, "anchor": "row-3"},
  "comparison": {"material_id": "table1", "version": 1, "anchor": "row-2"},
  "role": "保管当次请求记录的值班员",
  "opening": "W2 亮灯那次的请求里有验收结果吗？",
  "alternative": "可能是有人后来划掉才避免误承诺。",
  "stop_condition": "若请求中没有验收结果，暂停自动承诺。",
  "keep": "保留人工核对。",
  "gap": "即使请求带了结果，接收端是否使用仍需另核。",
  "coverage": [{
    "material_id": "table1",
    "version": 1,
    "kind": "csv",
    "total": 4,
    "inspected": ["row-2", "row-3", "row-4", "row-5"],
    "columns": ["编号", "归还", "状态", "验收", "收班划掉"],
    "calculations": []
  }],
  "limit": "现场待核。记录不能单独证明决策时实读、因果、普遍性或上线许可。"
}
```

The existing `DiagnosisProposal` tool accepts `next_question` with six nonempty
strings (`role`, `opening`, `alternative`, `stop_condition`, `keep`, `gap`,
each at most 360 characters), a required `case` and an optional `comparison`.
The model supplies only `material_id` and `anchor` in each reference. DRA adds
versions, run lineage, origin, coverage and limit. `model` marks an authored
suggestion. `inspection` is a conservative question built by the application
from a visible record, including for older responses without a question.
When neither is possible, the field is null. The report body is never the
input for extracting a question.

Start with the unknown that could change the next step in the cited event.
Choose one person and write one short question in `opening`. If an accessible
original can settle the issue, ask them to point out the detail. When it
only identifies the event, ask what they experienced or what changed at
one step. Their account still needs verification. Explain the choice and
contrast in `rationale`, link the direct answer to `stop_condition`, put
later checks in `gap` or `test` and preserve useful safeguards in `keep`.
This guidance reaches the model through the diagnosis prompt, method and
tool descriptions. It adds no field, role parser, word-count rule, retry
or post-processing of the wording. The operator reviews the question before use.

For example, ask the dresser who spotted a mix-up what alerted them.
Having a fitting photo on file leaves that question open. If the dresser
has already identified a red thread, ask whether the garment maker's
earlier work card recorded it. Preserve the visual check while that
remains unknown. A signed handover can likewise look the same whether
the recipient repeated a task or skipped it. Ask the recipient what
happened at that step. A later reviewer may have missed it entirely.
[Scripted examples](../../tests/test_fieldwork_encounter.py) supply the
question wording and exercise both paths within two model calls.

Every case and contrast must resolve to active evidence in the visible tool
results. Both appear in `proposal.citations` (40 maximum). Open each with
`workspace.source(project, material_id, anchor, consumer_run_id=run_id)`.
Match the returned ID, version and anchor, and the host file binding. Preserve
these fields alongside the display excerpt. A title is a label. An anchor
is only unique inside its immutable material version. A comparison is a
second record for investigation. Distinct row numbers do not prove event
independence.

### What the model received

The private tool set is unchanged. Read the method and decisive sources
in the first round, then submit in a separate round. On the first eligible
CSV row read per material, `read_source` can include up to 11 other complete
rows in `peers`, within a 16 KiB window including the requested row. A wide
requested row can stand alone. Pass `include_peers: false` for a single read.
All rows count against the existing 48 reads and 128 KiB of evidence per
run. Additional rows may use at most 24 reads and 32 KiB between them.
A returned row includes all cells with column names. Ask explicitly for
additional anchors within the authorized budget. A column calculation,
including its list of contributing cells, never opens an entire row.

Coverage describes only records actually present before final submission.
Each selected version has one entry. `total` counts row, passage or page
locators. `inspected` contains distinct visible record anchors in manifest
order. `columns` lists the field set for complete rows. `calculations` has
separate calculation anchors resolvable through the source reader. For
example, with only the first row and a count returned, the case may be
`row-2`, the contrast is null and the coverage is partial.

```json
{"material_id":"table1","version":1,"kind":"csv","total":4,
 "inspected":["row-2"],"columns":["编号","归还","状态","验收","收班划掉"],
 "calculations":["calc-count-4"]}
```

An instrumented read, a local comparison and a claim by the model have
different meanings. The service rejects unknown structured references and
identical contrasts. It also checks explicit contradictions such as references
to unread anchors and common whole-table claims. It can downgrade unsupported
assertions of a decision-time read to an inspection question. These language
checks are conservative and incomplete. They cannot validate arbitrary prose,
infer timing from a snapshot, or establish that a human or system actually
acted. Show the limit and the underlying evidence alongside the question.

## Operator API

All routes below are relative to
`/api/fieldwork/diagnosis/projects/{project}/visit`. Existing loopback and
origin checks apply. Older clients can ignore `visit_available`.

| Request | Result |
| --- | --- |
| `GET` | Selection, suggestion, records, options, rationale (`why`), current saved note, 20 most recent revisions, eligible and incoming IDs, latest model candidate and an opaque revision. |
| `POST /preview` | Given `revision`, `selection` and an `observation`, proposes edits locally without saving or sending. |
| `POST /check` | Rechecks `revision` and `selection` before preview and manual copy. Returns the same revision if still usable. |
| `PUT` | Appends one choice. Returns its integer revision. |

GET query fields are strings. Select `material` with optional `anchor`, or
`run` for a model question. Use `left` and `right` together as zero-based
CSV column indices. A manual choice in the desk also sends `mode`. Keep
these fields on row changes, supplement reads, checks and saves. They are
local to the visit book. They never change `proposal.next_question`.

* `mode=text` is the initial manual choice. Compare the two cells of each
  row after trimming leading and trailing whitespace. Internal whitespace,
  case, Unicode spelling and leading zeroes matter. Blank cells exclude a
  row. Zero is present. Rank disagreements first, then matches, then
  excluded rows, retaining source order within each group. For a contrast
  take the opposite outcome with the most matching nonempty other fields.
  If none exists, return no contrast. A spelling discrepancy alone cannot
  establish that someone used the wrong object. Start by asking which entry
  informed the decision. Ordinary notes about completing an entry do not
  establish that a receiving system exists.
* `mode=identity` uses the same literal comparison. The operator explicitly
  asks whether the fields refer to the same object. Only then does a difference
  prompt a check for aliases, spelling or two different objects.
* `mode=quantity` uses exact decimal subtraction, right minus left. Exclude
  blanks and cells outside the numeric grammar. Prefer rare differences,
  then nonzero, then larger absolute differences, then source order. Prefer
  a contrast with a different delta and similar context. Recheck units and
  timing. Equal quantities can still have different spellings.
* Without a mode, existing index pairs retain their numeric behavior.
  When neither column was selected the desk can suggest a calculation
  for a unique eligible numeric pair with different deltas. It skips
  mixed or zero-padded columns and avoids collapsing different spellings
  of the same number in a row. An automatic suggestion or an older
  selection with no mode carries no recorded human interpretation.
  Other tables may offer a pending row or ask for field meaning.

On a paired GET, `pair.comparable` and `pair.excluded` partition the selected
table's inspected row anchors in source order. `pair.different` is the
subset with unequal text or a nonzero delta. The server rebuilds these
lists from the selected version. With no comparable row, the question
asks about the gap and the comparison is null. Long values in a question
can be excerpted around the first difference. Read full cells in `records`.

For the [dual-entry example](../../examples/fieldwork/next-question/labels.csv)
select `left=2&right=3&mode=text`. All eight rows are comparable. Only
`row-7` differs. `row-5` shares the same group and agrees. This choice
records the operator's comparison method only. The author of the original
entries, their interpretation and any action taken remain unknown.

`incoming` offers eligible first versions added since a known saved material
inventory. Replacements and renewed grants do not count. An old revision
without an inventory supplies no baseline. In an open page the desk can also
offer newly imported material observed in that session. These shortcuts say
nothing about whether a person or a model has read the material.

Use `supplement` and `passage` together for a second source and anchor. A
text supplement in a different source includes up to two following passages.
All returned records remain inspectable. Model coverage stays frozen.
A local comparison against a model question has separate `local_coverage`.
A PDF requires the existing explicit local processing permission and a
successful exact MKE reread. Text and tables need no configured provider.

The desk can keep the entire edit and attach the inspected passage, adopt
checked changes with it, or dismiss the comparison. Each revision holds at
most one supplemental locator. Attaching it leaves the relationship between
events and the operator's decision open. When a proposed edit changes the
primary material, version or anchor, the desk shows the old and new samples
and any retained fields. Review those fields before saving, previewing or
copying. A direct switch starts fresh apart from a carried scope. Returning to
the saved selection restores that revision. This is an editor safeguard.
Version and permission checks remain on the server.

When a supplemental version becomes unavailable and the primary records
are still eligible, a default GET restores the saved sample and pair without
the stale passage. The desk recovers the saved words, identifies the missing
supplement and lets the operator inspect a replacement before attaching it.
An explicit request for the obsolete version still fails. Withdrawal hides
the affected saved revision, including its words.

Send the exact GET `selection` object and opaque `revision` on writes. The
save body also carries a caller-owned `key`, `words` (the six text fields),
`decision` (`needed`, `deferred`, `cancelled` or `declined`), nonempty `reason`
(up to 600 characters), optional `observation` (1200) and optional `scope`
(360). A repeat with identical key and body returns the saved revision.
Changed key contents or stale basis return 409. Invalid selections or fields
can return 422. A missing project or run returns 404. Refresh after conflicts.
A save never creates a draft revision, model grant, appointment or commitment.

[Operator tests](../../tests/test_field_visits.py) · [Revisiting a sample](../../tests/test_visit_returns.py) · [Column comparisons](../../tests/test_visit_pairs.py) · [Native receipt tests](../../tests/test_visit_evidence.py)
