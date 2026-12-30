# A field question worth the next visit

Approved for local implementation on 2026-12-30. [Plan and probes](../plans/2026-12-30-fieldwork-next-question-implementation.md) · [Working desk](../../operations/desk-vision-v4.md) · [Authority](../../decisions/fieldwork-local-authority.md)

## The decision

A newcomer has ten minutes before a second visit. The client wants a rule that acts automatically. People currently intervene, and every recent case ended well. Did the proposed rule work, or did a person prevent a failure? Start with a successful case. Identify a single observed event, ask what the proposed rule could actually see before the intervention and decide which record would change the next step.

Make the real desk useful both before leaving and when returning with a contradiction. Aim for a better encounter, including a justified choice to postpone a build. Moving an interview down a list is no evidence of time saved. A provisional question has value even when no appointment can be cancelled.

## Why spend product effort here

A [Strategyzer Test Card](https://www.strategyzer.com/library/validate-your-ideas-with-the-test-card) makes a hypothesis and test explicit. [Contextual observation](https://www.gov.uk/service-manual/user-research/contextual-research-and-observation) brings that test to work as it happens. [OpenRefine facets](https://openrefine.org/docs/manual/facets) let an investigator inspect subsets before interpreting them. A simple note and a filter are strong alternatives. The desk earns its place if it can find the example, show what was actually examined and bring a later correction back to the proposed encounter, while preserving what the operator chose.

Three local probes motivated the change.

* A copy shop sends pickup messages when a job first shows complete. The cover was upside down. At 16:42 the first signal appeared. A clerk held the message. A rework flag was first written at 16:51 and the item was available at 17:08. The end-of-day flag and a happy customer cannot validate the trigger. Moving the write to 16:41 still leaves the receiving system's read unknown. A script with a wrong inference and two inspected citations could reach a ready proposal. Both runs preserved the draft.
* An investigation asked whether a rental desk could promise ten items against twelve green indicators. One diagnostic run read a normal row and counted four nonempty cells in a single column. Changing the inspection results on the other three rows left all returned values unchanged. The first record to request should change. A second probe showed that one extra row was enough to change a question, while a claim about all three needed a wider check.
* A correction revealed that a "removed" column was filled from the inspection column after the fact. The apparent two observations were one observation. The unchanged table is still useful. Asking the same person to repeat those cells misses the original event. See the [replay cases](../plans/2026-12-30-fieldwork-next-question-implementation.md#the-counterexamples).

## A usable encounter

1. Start at **/desk?view=local** with a normal project, using text, a table or already authorized PDF evidence. With no model configured, be able to choose a record, see its surrounding evidence, compare rows, compose or adapt a useful question from that record, and keep it for the visit. Avoid forcing a business map, manual timeline, second project, unstructured copy-paste or full diagnostic run before this is useful. Show an honest way to begin with a text-only case.
2. On the real desk, put **who, which case, the first sentence and what answer changes the plan** within one glance when available. Start with one compact, editable proposal. Show the principal competing explanation, a useful contrast or missing field, a stop or change condition and what remains valid. Link each factual anchor to the correct row, page or passage. Let the investigator choose a different sample, rewrite, keep, decline or copy a field note. Preserve the current choice after restart without rewriting the working draft. Do not interpret the operator's choice as a booking or business approval.
3. Use the authorized diagnosis path to do the reading a machine can do. For a small permitted CSV, inspect the relevant fields together within the same version and row, looking for a counterexample and a comparison case before recommending another interview. Recover useful row evidence even when the first row is ordinary. Give the actual model a bounded way to see it with genuine anchors. A count, a sampled passage and complete visible rows must remain separately auditable. Ordinary language, variable names, order or a particular company's headings must never be a hidden fixture. With an ambiguous schema, seek the smallest missing interpretation or propose a grounded record for human inspection.
4. Inspect further evidence from the question without losing the draft or chosen case. A new independent source, a replacement, a changed access grant or a later diagnostic run can all matter. Show the previous question beside a proposed change and why. Keep a correction separate from a historical fact. Preserve the operator's words until explicitly adopted. For an unrelated addition allow a quick return to the unchanged choice. Distinguish cancelled, deferred and still needed work in words. No automatic deletion or rescheduling.
5. After a visit, take one observation or newly selected source back to the same question. Record what changes and why, what remains unverified, and the next test or reason to stop. Keep prior versions identifiable. A recipient needs a compact, editable handout with a safe scope and next action. Do not force a dump of private deliberation or raw machine data. Let the person review the actual text before manually copying it. No external send.
6. The existing diagnosis workbench, desk, saved data, source readers and operator drafts remain usable. A result consumed by another host must carry the same case, question, limits and source identity as the local desk. Versioned, bounded, documented output with an early concrete example is required. Use the native workspace/runner and its existing authorization checks. A host that receives a diagnostic result should not need to recover the next question by parsing prose or looking it up by title.

## Operator-selected comparisons

An investigator can pick two columns in an unfamiliar table and ask where
their contents disagree on the same row. Default to comparing text, including
numeric-looking identifiers. Offer quantity subtraction as a separate choice.
Distinguish a locally suggested calculation from a comparison chosen by the
operator. Neither establishes who recorded the values or what they mean.
Show both values, comparable rows, exceptions and missing pairs. Prefer a
similar row with the opposite outcome when available. A different spelling
can be an alias. Ask for the original object or record that could decide it.
When no exception exists, say so. Preserve existing words, choices and
locators across review and restart. Material availability alone says nothing
about when a source was added or read. Keep the native diagnosis contract.

## One first encounter

Anchor the visit in one event from inspected evidence. Choose the unknown
whose possible answers lead to different next steps. Then select one person
close to that step and give the investigator one brief question to say aloud.
Try answering it from the records first. If inspecting an available original
could settle the unknown, ask the person to point out the decisive detail.
This includes checking authenticity or what was visible at the time.
If the record only identifies the event, ask what the person experienced
there or what changed at one step, if anything.

A correction or later review alone cannot identify who noticed a problem
or how. A known intervention may reveal a safeguard worth keeping. Pursue
what remains uncertain without assuming another record exists. Allow for
no change, another person acting or the colleague having seen nothing.
Treat their account as a lead to verify. Keep the contrast, other people,
evidence limits, alternative, decision rule and safeguards in the supporting
fields. Preserve native v1, authorization, grounding and the call budget.

## Evidence and agency

* Bind observations to project, material identity and revision, locator, inspected cells or field set, inspectable supporting record, run and predecessor where applicable. Keep the actual model view, deterministic local inspection, later human observation and copied summary distinguishable. A post-run check cannot retroactively alter the model's read log. Revalidate any generated reference against real inspection and active authority. Never let a model invent row IDs, write human state, activate granted material on its own or infer permission from a file.
* Distinguish a value written, a value observable to a specific decision at a particular time, the actual read and the resulting action. A snapshot cannot establish the ordering. Matching totals, filenames and equipment IDs alone cannot join separate events. If order, sample, contradictory fields, role or permission is unclear, say what is missing and offer a way to establish it. One counterexample can disprove a universal claim. It cannot prove prevalence or justify launch.
* Preserve current bounds, privacy, idempotency, restart behavior, version conflicts and revocation across generated and derived data. A restricted record may not surface through a sample, suggestion, comparison, copy or rerun. Maintain the distinction between local human viewing and permission to send to a given model. Keep useful partial results honest. No network calls for offline use.
* Reuse the existing fieldwork authority and local read paths. Record any lasting authority changes in the appropriate reference or decision. Keep unrelated research, talent, replay and production service contracts stable.

## Acceptance and limits

The [plan](../plans/2026-12-30-fieldwork-next-question-implementation.md) covers the decisive variations and both operator and agent entry points. If a run is ready, all citations open, and an uninspected row is still being called proof, reject the result. Also reject a beautiful diagram that confidently treats yesterday's final state as the input to a live decision. This iteration promises a usable choice and a way to change it. Cross-client memory, a universal causal simulator, appointment management, autonomous business actions, automatic ROI claims and indexing a private provider account are out of scope.

## Keeping a question when evidence changes

Approved after a second local trial on 2026-12-30. A fresh record can settle a separate doubt while leaving the visit exactly as planned. At a gift shop, a packer reopened a gift box and found no card. That resolves the contents of this box. It says nothing about what the customer chose at the till. At a rental stand, someone counted twelve parked bicycles and no empty slots. The number fit to rent remains unknown. A note beside a filter handled both decisions. Neither trial demonstrated an extra avoided visit. Do not add another classifier, filtering language or automatic cancellation rule.

The desk can keep the original question, answer condition and precise evidence together. Compare the new source against what the operator said would change the plan. Provide a direct way to include the inspected source while keeping every word, without first accepting a proposed change. Distinguish this from dismissing the comparison. Save, close and recover that choice with both references and the previous version. Do not infer that attaching a source resolves a question or that it describes the same event. Surface any limits on what was selected and seen.

A different sample deserves a different treatment. The old visit may explicitly exclude the new example. Show which record changed, show the human words being carried forward and obtain a deliberate choice before allowing a mixed revision to leave the editor. Preserve the previous visit and allow an intentional comparison across cases. Editing a sentence or adding support to the same case should stay easy. Identity comes from the sources, versions and selected records. Avoid scanning natural language for a case number.

Value comparisons alone cannot establish that two fields should agree. Offer the smallest check the evidence supports, such as pointing to the entry used for an actual decision. Ask about receiving systems or event order when the supplied material warrants it. A single ordinary verb in a personal note is insufficient. [Process history and current state](https://learn.microsoft.com/en-us/power-automate/process-mining-processes-and-data) are different evidence. Preserve genuinely useful time-sensitive probes.
