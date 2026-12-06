# Vision Desk release evidence

The runtime and front end verified in `vision-v4.2-preview.1` are the basis of
v0.2.2. This record links the staged experiments and the local handoff so
readers can separate model quality from working software. The formal release
updates presentation and version metadata for the same workflow.

- [Frozen preview and evidence bundle](https://github.com/iTao-AI/decision-research-agent/releases/tag/vision-v4.2-preview.1)
- [Public case sources and synthetic exercise](https://itao-ai.github.io/decision-research-agent/)
- [Local workflow](../operations/desk-vision-v4.md) and
  [business discovery contract](../reference/fieldwork-business-discovery.md)

## Real model and case outcomes

The preview evaluation used official DeepSeek Flash, an output limit of 16,384
per reply, and separately authorized synthetic records or summaries of public
sources. The holdout was frozen before first use. One refinement narrowed the
investigation after the initial supplement exceeded the output limit. Both
attempts were retained in the preview summary.

| Exercise | Observed result |
| --- | --- |
| New York 311 pothole intake, public sources | The final candidate identified the next sampling decision and competing causes of delay. Independent score 7/8. It needed separate timestamps for the first correct routing and completion of site work. |
| UK grid connection reform follow-up, public sources | The final candidate again exhausted the per-reply output limit. The run delivered no new candidate. |
| UK invoice reconciliation, synthetic holdout | Cold intake, reviewed discovery, supplement, diagnosis and a saved human draft ran through Chromium. Independent scores were 5/10 for the initial candidate and 7/10 for the follow-up. The follow-up identified the misapplied payment and exceeded the evidence in two places, the count of missing documents and whether the invoice had actually been blocked. |

The final holdout made 11 model requests and used 127,992 tokens. An operator
accepted the discovery revisions, opened the source passage, used a hypothesis
to start diagnosis, then edited and saved the draft. A fresh browser context
reopened the project and copied the identical 6,353 bytes. The saved draft
still needed an unsupported sample time removed, the replay conclusion
limited to A-17, and the acceptance threshold confirmed by the authorized
owner. The case supports supervised investigation and preparation for a
handoff.

[Initial synthetic record](../../examples/fieldwork/vision-desk-tour/initial.txt) ·
[Follow-up record](../../examples/fieldwork/vision-desk-tour/followup.txt) ·
[Source readback](../../examples/fieldwork/vision-desk-tour/assets/evidence.png) ·
[Saved working draft](../../examples/fieldwork/vision-desk-tour/assets/draft.png)

## Engineering verification

Preview evidence includes independent code review, 4,422 non-Docker backend
tests, four Docker tests, 505 frontend tests, TypeScript, a production build,
and verification of the GitHub source archive. An isolated compatibility
walkthrough reopened materials and human drafts after upgrading from v0.2.1
and rolling back. Reopening with a preview build recovered the confirmed
discovery revision.

The runtime tests cover version grants, project isolation, run receipt
recovery, and the structured-output retry. Browser tests cover retained
interview edits and conflicts in saved work. Model quality observations were
recorded separately from these checks. The exercises were operated by agents.
Team adoption and time savings remain evaluation questions.

[Project authority tests](../../tests/test_fieldwork_diagnosis.py) ·
[Runtime tests](../../tests/test_fieldwork_diagnosis_runtime.py) ·
[Hosted workflow](../../.github/workflows/ci.yml)
