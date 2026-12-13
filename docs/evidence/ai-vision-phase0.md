# AI Vision Phase 0 compatibility probe

On 2026-12-13 a local AI Vision v0.6.1 All-in-One instance with embedded
seekdb stored all four synthetic controls and two authorized public runs.
The [probe](../../scripts/aivision_probe.py) exercises a standalone public-only
graph. The probe does not attach to the application server, dedicated Public
Research service or Fieldwork. This stage was accepted for implementation.

## Reproduce the synthetic controls

Use the [official release](https://github.com/antgroup/ai-vision/releases/tag/v0.6.1)
and [AIO deployment instructions](https://github.com/antgroup/ai-vision/blob/faf1080e3780296879a42aba827121f3ce2c717d/deploy/all-in-one/README.md).
Verify the manifest and archive for the Linux architecture and the matching
host CLI. The observed ARM64 zstd archive had SHA-256
`588317756d31523ddd9c886284b872c7f6dcb2feed2fde7db1298318e5a03d05`.
Use a separate network, empty volume, loopback-only published ports and an
isolated Personal Space. Create a Langfuse Agent project and a temporary
SpaceKey in that space. Use the AIO **web** origin for both the Langfuse
OTLP path and queries. The example assumes web port 15174.

In a dedicated CPython 3.11 environment at the repository root, use the
project lock first. Install the optional packages only in this environment.

```sh
python -m pip install --no-deps -r constraints.txt
python -m pip install -c constraints.txt langfuse==5.3.0 opentelemetry-sdk==1.46.1
python scripts/check_dependency_compatibility.py
python -m pytest -q tests/test_aivision_probe*.py
```

Start a clean shell with only basic process settings and the dedicated SDK
environment. Supply `AIVISION_SPACE_ID`, `AIVISION_AGENT_UUID` and
`AIVISION_SPACE_KEY` through local environment injection. Keep credentials
out of arguments, logs and tracked files. Omit model, search, private
connector, LangSmith, LangChain, Langfuse and OTel configuration. Set
`AIV` to the verified v0.6.1 executable.

```sh
export PYTHON_DOTENV_DISABLED=1
python -m scripts.aivision_probe --aiv "$AIV" --port 15174
```

Each invocation creates a new ignored `output/aivision-probe/` subdirectory.
A successful run prints four receipts and diagnostics and writes
`summary.json`. Keep the per-case receipts and query payloads local.
A failure may leave partial traces. Inspect the receipt and target before
repeating a run. Stop the isolated instance when finished and apply the
operator's retention policy to its private state.

The [fixture](../../scripts/aivision_probe_harness.py) uses
`build_generic_harness(public_only=True)`, a streaming synthetic model and
a controlled search tool. It needs no external inference or search.
An isolated OTel provider and Langfuse callback produce one segment root per
trace. The exporter rebuilds spans before gzip/protobuf transport. Cancellation
is injected after the first token and propagated to the probe boundary.
Langfuse 5.3.0 can leave a generation open if the graph cancellation skips
the final callback. The fixture closes just the outstanding streaming call.
The probe checks the number of successfully exported spans against storage.

## Interpret the two reads

The [validator](../../scripts/aivision_probe_readback.py) joins the two
server responses on trace and span IDs. It checks parentage, classification,
model, provider, time to first streaming callback, metadata, usage and the
absence of sensitive payloads in the checked fields.

- `aiv query trace get <trace_id> --format json --limit 0 --param sourceSystem=signoz`
  reads native spans, timings, per-call usage and coverage. Use a fresh CLI
  home so a saved profile cannot override the selected space.
- The same instance's `GET /api/public/traces/{trace_id}` supplies decoded
  Langfuse v1 metadata, types and timings. Its legacy usage view can show
  zero for missing usage. Native Query determines whether a value was reported.
- Langfuse 5 separates cached input and reasoning output. The exporter only
  reconstructs inclusive OTel counts when the breakdown balances against the
  reported total. A token count alone does not establish billed cost.

## Observed controls

The table records the cohort inspected in the browser. Durations vary.
The normal and delayed cases have the same question and five model calls.

| Case | Spans / roots | Generation / tool | Search (ms) | Native tokens | Segment (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal | 47 / 1 | 5 / 3 | 0.238 | 25 | 621.854 |
| Delayed | 47 / 1 | 5 / 3 | 802.077 | 25 | 1,020.919 |
| Cancelled | 7 / 1 | 1 / 0 | — | null | 58.950 |
| Reported zero | 47 / 1 | 5 / 3 | 0.235 | 0 | 183.310 |

All four roots carried decoded `run_id`, `segment_id`, `profile_id=generic`
and `collection_mode=privacy`. The cancelled generation showed `ERROR`,
`stream_cancelled=true` and `stream_complete=false`, with unknown usage and
cost. The SDK's zero-cost placeholder and raw error attribute were absent.
A second complete CLI run after validator changes again distinguished
missing from zero and located the search delay (0.199 to 803.607 ms).

## UI workflow and public-task trial

Select the normal and delayed rows, choose Compare and open the full trace
from each side. Inspect `internet_search` under `task`. Repeat with the
cancelled row and inspect the failed `chat.dra-probe` generation for
`CancelledError`. The comparison showed a 399 ms increase in overall
duration while the tool alone took 802 ms longer. A shorter cancelled run
also illustrates why an aggregate delta needs a status check.

With these privacy traces, v0.6.1 showed **zero enhanced nodes** on the
comparison page. Its [call selection logic](https://github.com/antgroup/ai-vision/blob/faf1080e3780296879a42aba827121f3ce2c717d/ai-vision/vfe/src/pages/traces-otel/traceCompareData.ts#L235-L390)
selects recognized conversations, decisions, memory, MCP and skills.
The complete trees opened from the two sides expose individual spans.
This drill-down and independent CLI check are the accepted engineering
workflow. The comparison page alone does not pinpoint either child.

Two separate, bounded trials used real `deepseek-flash` streaming via the
official endpoint and one Tavily search per task restricted to official
public documentation. Each ran in a fresh process and workspace with the
public-only graph. The synthetic command never starts these paid tasks.

| Question | Spans / roots | Model calls | Native input / output | Search | Slowest generation |
| --- | ---: | ---: | ---: | ---: | ---: |
| SQLite WAL automatic checkpoints | 89 / 1 | 9 | 61,977 / 3,220 | 1.891 s | 4.146 s |
| Python asyncio timeout cancellation | 59 / 1 | 6 | 36,387 / 2,947 | 2.268 s | 4.666 s |

All 15 model calls reported usage. The native input and output totals
matched the provider callback totals per task. Each slowest generation
followed search, reached the configured 1,200 output-token cap and had a
first streaming callback within 140 ms. Inspect the post-search summary's
finish reason and completeness before changing search timeouts. The cap
alone cannot prove truncation. These different tasks do not measure a
performance improvement or research quality.

Automated browser inspection found identical `dra.research_segment` names
on the list. Both tasks used the same profile, so a profile suffix would
still leave them indistinguishable. Match the trace ID and expand root
metadata to check correlation and `privacy`. The preview shows unreported
content without explaining why. The human review of the offline UI evidence
accepted the current experience and prioritized completing the plan. Keep
the stable root name. Better list disambiguation and an explanation for
blank privacy previews remain follow-up improvements. The individual
workflow checks above were automated.
