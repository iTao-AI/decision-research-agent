# Opportunity diagnosis verification

This record covers the Fieldwork runtime reviewed for v0.2.1. It separates
compatibility, delivery with a controlled model, and an observation from a
live model. Use the [public example](../../examples/fieldwork/diagnosis-demo/README.md)
to repeat the local source and human-draft journey with synthetic records.

| Check | Observation | How to inspect it |
|---|---|---|
| Open old work after an upgrade | v0.2.0 created a project and exports. The candidate and then v0.2.0 reopened the same isolated databases. Two historical revisions yielded four identical JSON/Markdown exports. Three old deep links opened and refreshed at every stage. All 60 application requests from those navigations were GET. | [Fieldwork state and evidence](../decisions/fieldwork-local-authority.md) |
| Recover a research result while preserving an edit | The local research service accepted a public question and its acknowledgement was dropped. The operator saved an edit. One empty-body receipt lookup recovered the original run in the original store. The manual edit and native citation survived restart and clipboard readback. | [Research integration and recovery checks](../../tests/integration/test_fieldwork_diagnosis_research.py) |
| Separate a source read from an authorization | A real local MKE published a short synthetic PDF. The workbench reopened the exact page. A subsequent draft saved during diagnosis retained its edits and the UI showed which prior draft revision had entered the model input. | [Evidence reader](../../fieldwork/diagnosis_evidence.py), [workspace tests](../../frontend/src/fieldwork/DiagnosisWorkspace.test.tsx) |

The compatibility exercise used archived source from the v0.2.0 release and
runtime commit `22523ad0545beaef6346ae5506f6ae50e6d37856`. The local
acceptance commit `2831f8cacfd87a46a481e2c8d776cc0f5cc3a553` adds one
line to its run-identity decision record. Four native runs used fixture model
and search responses with zero external calls. The 586-byte text copied after
restart matched the saved draft, SHA-256
`c61ebc343711d1e2a3aaab36c9e938d21fa9137bc65a8f263af1f38ef429ba32`.
The digest identifies that execution's artifact.

## Live diagnosis

A separate pre-release check compared Fieldwork and a project chat with the
same official DeepSeek Flash model, a synthetic case, the same professional
method and access to the same starting material. In the
initial spreadsheet, 480 minutes across eight released orders were attributed
to waiting for a reply. A corrected sheet allocated 20 minutes to the reply
and 460 minutes to the subsequent handoff. Fieldwork changed the proposed
investigation to the handoff and cited the revised rows. An operator still
needed to specify the missing timestamps and confirm who could authorize a
trial. Both proposals required human edits to the trial scope. Both edited
briefs met all five case criteria and could be reopened. An earlier sample at
a smaller response limit exhausted it before Fieldwork submitted its update.
The cases differed, so they do not isolate the effect of the response limit.
These observations support assisted drafting with review. Human attention,
time saved and comparative product value remain unmeasured.

For the live input boundaries and the checks that can be replayed with
fixtures, see the [diagnosis runtime](../../fieldwork/diagnosis_runtime.py),
[its tests](../../tests/test_fieldwork_diagnosis_runtime.py) and the
[operator guide](../operations/fieldwork-local.md#start-an-opportunity-diagnosis).
