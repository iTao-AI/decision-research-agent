# Fieldwork walkthrough authorization review implementation

**Spec** [Fieldwork walkthrough authorization review](../specs/2026-11-30-fieldwork-authorization-review.md)

1. Seal and score the held-out documents independently. Use real local MKE and an isolated loopback server with model and external transport substitutes. Keep the frozen original receipt.
2. Add regression coverage for the direct and restored permission, work-order binding, precise evidence, excluded samples, missing scope, later restriction, and unsupported authority. Derive optional `case_review.demo_authorization` from verified current text in the live decision path. Preserve confirmed snapshots and closure semantics.
3. Add read-only `local_preview` alongside the existing external preview in the walkthrough response. Drive both from the same current accepted basis. Verify missing adapter, pending intake, later scope changes and old review history.
4. Render the optional findings on the existing review page. Link each verbatim quote to its proposal's Evidence drawer and keep the preparation controls distinct. Add component regressions for supported, pending and unavailable optional data.
5. Build and exercise the ordinary browser paths, collect screenshots and MKE reread receipts, run change-near tests, have an independent reviewer challenge the material and authorization boundaries, and verify fixes at the final local commit.
