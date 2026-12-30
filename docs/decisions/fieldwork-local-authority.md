# Fieldwork local authority and evidence

## Decision

Fieldwork is an opt-in, single-operator loopback workbench. Its SQLite state
owns project stage, material versions, proposals, approvals and export
metadata. A separate MKE library per project produces and serves Evidence. The
browser and model receive logical identifiers. The service supplies database
paths, original file paths and the MKE command arguments.

A verified MKE reference identifies the producing Run, Source, Publication
revision and Evidence ID. DRA records the consuming Run, source page range,
UTF-8 byte offsets, digest and text returned to the model. Chinese display
text uses the decoded string, with byte offsets explicitly labelled. A frozen
excerpt remains a snapshot even if the provider later retires the identity.
Live reread reports current availability separately.

Adoption is a DRA transaction. A pending replacement prevents confirmation;
after admission, the material and project revisions determine whether an
outstanding proposal is still current. Accepting the same proposal twice
returns the recorded state. Replacing a document keeps the old original and
frozen references. Independently confirmed investigation work survives failed
intake, analysis and approval.

The Fieldwork provider adapter makes one bounded proposal-generation call
with the admitted material and project state. It has no tools or write
authority. The general research Agent harness, public web evidence contract,
RAGFlow integrations and existing CLI/API authority stay in their established
paths. The opt-in workbench serves the same frontend build from a separate
loopback entry point with same-origin storage operations.

The standalone decision-html skill works from a confirmed snapshot. Local
operator registration verifies the identified snapshot fingerprint, then binds the HTML bytes and digest to that version. Serving uses a
sandboxed document and the registered file contains inert markup. The
snapshot and application record remain the source of the business decision.

## Paired after-sales review and external preparation

Fieldwork can analyze a correspondence and work order together. The two
current material identities and exact MKE passages are stored before model
generation. MKE provides evidence and does not own decisions. The analyst
extracts sign-off and handling facts, including authorization scope and time.
A local rule distinguishes batch confirmation, final sign-off, closure
eligibility, and a matching recorded closure. The operator adopts or
returns this proposal. Adoption preserves the cited versions and has no
external effect.

One separately authorized preparation task can be created in a fixed,
opt-in test table. The decision lock fences intake and adoption until the
submitted write has been attempted. The application commits the intent,
target, exact payload and UUIDv4 before that attempt. A process restart,
failed receipt, or unconfirmed search never starts a second create. The
table's status and matched fields are operational feedback. Readback and
operator confirmation for the current decision and material basis determine
whether the paired sample state enters a subsequent analysis. The external
provider cannot approve live reads, advance the project or close a work
order. Older actions and confirmed exports remain retrievable.

The outbound gate requires the current correspondence and blocks while newer
admitted material is omitted. For the same work order, it also respects
earlier adopted, still-active restrictions and a need to regain approval
after previously confirmed customer use. A reissued copy carrying the
original approval time cannot grant permission again. A new named decision
can use a later supported approval time, or explicitly replace the earlier
correspondence when its effective time cannot be established.

The live analyst receives the paired business prose without fixture-control
lines. Positive conclusions depend on direct, bounded document assertions
for the relevant sign-off, scope, completion, and actual closure event.
Exact MKE binding establishes where a statement came from. The application
recognizes a limited set of document forms and routes detected gaps and
contradictions to the named role. An order heading establishes context;
verification requires a separate result for the matching scope. The first
outbound write additionally requires the current prose to support the
signer's scope and sample pair. Replay labels do not provide this authority.

Immediately before saving a first write intent, DRA rechecks the target
schema, expected status options and known synthetic row. An existing
intent remains available for readback without this first-write recheck.
The remote service can change the table between that check and creation.

A scoped restoration in a current correspondence binds a dated issuance
and an explicit signing duty to the order, session and indexed sample pair.
An identified replacement changes only its demonstrated scope. Detected
conflicts and gaps remain pending and show the responsible role when the
correspondence establishes it. The review stores verbatim quotes linked to
the same-run Evidence. Historical reviews keep their original versions.
A supported clause that suspends the current permission or moves the named
session makes the prior arrangement pending review. The replacement time
requires its own permission to show the samples.

The walkthrough service may project a read-only local preview from the
current adopted basis with no configured external provider. It carries
the scope and expected sample codes. External preview and authorization
still require the opted-in target and existing preflight and write rules.

## Supplemental public research

For an eligible confirmed action, Fieldwork can submit an operator-edited
public question set to an explicitly enabled local DRA research deployment.
Fieldwork owns the business association, frozen confirmation and material
basis, exact outbound request, and operator judgment. The native research
store owns execution, findings, reports and citations. The association
binds the same create key to the same store before dispatch. Reading an
association leaves native submission to the explicit submit or retry action.
The store identity includes the database marker and its local file identity.
Reconcile outstanding requests before restoring a database from backup.

The dedicated deployment uses the native run contract with a restricted
public-tool graph and explicit provider configuration. Fieldwork sends the
reviewed questions and report language. The native run can derive public
search terms. Its operations have no access to Fieldwork storage, the MKE
library, Bitable, the knowledge-base connector or the database tool. The
ordinary Research deployment retains its existing capabilities.

An operator judgment records the cited native artifact and current business
revision. A later revision can make the judgment historical while leaving its
original basis readable. Applying a judgment to a formal project decision
requires the established Fieldwork review path. Saving a research judgment
has no external write authority and cannot confirm progress or advance the
project. An operator may also record a question and responsible role on the
current action while research is absent or unavailable. That local follow-up
uses the same revision fence and can coexist with an evidence-backed judgment.

## Opportunity diagnosis from project records

A new local diagnosis project starts with a blank, human-owned working draft.
It does not depend on the Northstar case, a work order, or an adopted snapshot.
SQLite owns material versions, model grants, diagnostic intents and results,
and draft revisions. An operator can use text and CSV without a model or MKE.
A supported text-layer PDF enters a project-specific MKE publication only
after the operator confirms local processing. An exact local reread resolves
the selected material version, publication, and page. CSV rows and calculations
are read from the selected immutable version. A source binding verifies the
origin and reproduction of the returned content. Business interpretation
and any formal decision remain with the operator.

A diagnosis uses a dedicated compiled DeepAgents graph with native Skills,
tool dispatch, call limits and schema submission. The release-owned Skill is
loaded into an in-memory StateBackend. Model-visible tools open approved
passages and rows or compute a bounded column summary. Default delegation
and summarization are disabled for this profile. A production model route
uses a single configured destination, no fallback, no client retries, and
no traces containing private input. The application checks phase and grants
before model calls, before transport dispatch, when the transport pulls the
request body, and at result commit. Local source
reads remain available independently of grants for model processing. A
revoked grant cancels pending work and fences later sends and result publication. The transport can
have already sent a request when the operator withdraws permission.

A model-run key is bound to one question and destination. Startup marks
unfinished private runs interrupted and leaves a new explicit submission to
the operator. Graph checkpoints carry no workbench authority. A proposal
identifies its source snapshot and the human draft version at launch. The
human can keep, combine and rewrite selected text using an optimistic
revision check. A newly saved revision requires its own grant for model use.
Dependencies of accepted proposal excerpts follow the working draft when
saved. A withdrawal also fences any draft grant that depends on that
material. A prior proposal is eligible as model context only while its
source and draft grants still match.

From any diagnosis draft revision, the operator can confirm an exact public
question for the isolated Research deployment. The workbench submits the
confirmed question and a fixed report language. It binds the keyed intent
to the isolated store before sending and checks native run and artifact
identity on readback. No project materials or draft bodies accompany the
request. Applicability and any selected findings can be edited and saved
locally with the draft. Research results have no formal write authority.

## Business discovery candidates

Natural notes and a bounded first set of text or CSV records can be admitted
as one local transaction. A caller-owned intake key binds the normalized
submission to the resulting project. The admission leaves grants disabled
and does not initiate model work. PDF continues through the existing explicit
local MKE path.

Business discovery is a second structured-output profile of the existing
private harness. It uses the same native tools, in-memory Skill, per-send
authorization, limits, and fenced run lifecycle. The single active run per
project covers both diagnosis and discovery. The two run tables preserve the
existing Opportunity Diagnosis read model and older SQLite readers. An
earlier candidate can enter the model only while its exact grant basis still
matches. Manually saved artifacts remain local.

The model emits a candidate combining workflow observations, uncertainties,
testable hypotheses and an interview kit. Citations must resolve to tool
results actually present in the model's context. Saving confirmed artifacts
requires a separate operator action against one shared revision. A pending
candidate cannot overwrite manual edits, and a candidate whose inputs have
changed cannot be attached directly. The operator can submit reconciled
content after explicitly reviewing previous human edits. Local manual
saves recheck project-owned source locators, and keep historical revisions.
Candidate status changes are informational comparisons using stable node
IDs. Neither generation nor local artifact confirmation performs external
or formal business actions.

[API and frontend handoff](../reference/fieldwork-business-discovery.md)

## Field visit questions

The [v1 question](../reference/fieldwork-next-question.md) is part of the
existing native diagnosis proposal. The same restricted harness provides
bounded comparisons through its source reader. Only complete evidence in
the final model input can support a citation. The workspace verifies the
record identity, field set and grant snapshot. It calculates coverage from
the visible tool receipt, independently of any later operator inspection.
A still-authorized previous proposal may contribute its case, contrast and
opening as historical context. Current claims require new reads.

The local visit book uses separate append-only SQLite revisions. The service
reconstructs each selection and checks its current basis at save and before
copy. A new source can be compared without changing a choice. Replacement
retains earlier references and requires selection on the new version.
Withdrawal hides dependent visit content and blocks new samples from that
version. A later grant permits a fresh sample without reviving withdrawn
questions. The existing local operator source reader and draft history
retain their original authority. A model grant is never required to inspect
an ordinary local record that has not been withdrawn.

Only the operator saves a question. Their words, rationale, visit
observations and handout edits never enter a model run automatically.
The clipboard belongs to the operator. Revocation cannot recall earlier
copies or content already displayed. Undelivered browser edits require a
save to survive closing the page.
