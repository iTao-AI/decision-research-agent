# AI Vision ordinary Research verification

## Scope

This evidence covers local, opt-in `privacy` on Python 3.11 with Langfuse
5.3.0 and OTel SDK 1.46.1. It does not certify a deployment or hosted CI.
The [setup](../observability.md#ai-vision) uses an optional lock with
Langfuse and 12 additional runtime packages over the 97 release pins.
The installer itself is excluded. The default install is unchanged.

## Reproduce the local checks

Use two separate environments with dotenv disabled and no provider settings.
In the default environment install the release lock and run
`python -m pytest -q -m "not docker"`. In the optional environment run the
following at the repository root.

```sh
python -m pip install --no-deps -r constraints.txt -r requirements-observability.txt
python scripts/check_dependency_compatibility.py
python -m pytest -q tests/test_aivision_*.py
```

- [Configuration](../../tests/test_aivision_config.py) checks standalone
  preflight without a running server, missing or mismatched SDKs, endpoint
  validation, legacy LangChain switches and the dedicated deployment.
- [Transport](../../tests/test_aivision_sanitizer.py) checks two independent
  listeners, proxy and NETRC traps, redirects, fixed Basic authentication,
  decompressed protobuf, bounded admission and unconfirmed sends.
- [Execution](../../tests/test_aivision_runtime.py) runs an offline streaming
  model through the real entry point and a nested Research graph. It checks
  concurrent runs with the same thread, foreign callbacks and metadata,
  cancellation at model callback boundaries and preservation of SQLite run
  state, evidence and failure cause on HTTP 503, refusal and timeout.
- [Isolation](../../tests/test_aivision_isolation.py) records ordinary
  Research as a positive control. Neither the actual strict finalizer nor
  Fieldwork diagnosis adds provider spans or HTTP requests. A fresh Public
  Research process rejects tracing before SDK initialization and executes
  the disabled control without loading Langfuse.
- [Shutdown](../../tests/test_aivision_shutdown.py) exercises the actual
  FastAPI lifespan, tracked work, writer and interpreter exit. The healthy
  receiver observed a single root and six descendants including a cancelled
  generation. With a 300 ms drain budget, a blocked run returned from
  application cleanup in about 305 ms and exited in about 545 ms including
  interpreter teardown. Releasing a stalled receiver after expiry produced
  no second request. The deadline bounds the telemetry drain only. Pending
  sends count as unconfirmed even if the receiver eventually accepts them.

### Host metric isolation

Run the [preflight](../../tests/test_aivision_config.py) and
[transport](../../tests/test_aivision_sanitizer.py) regression in the optional environment.

```sh
PYTHON_DOTENV_DISABLED=1 python -m pytest -q tests/test_aivision_config.py tests/test_aivision_sanitizer.py -k 'host_metrics or internal_metrics or preflight_without'
```

Each [host control](../../tests/fixtures/aivision_host_metrics.py) installs a
global OTel provider with an in-memory reader. A host counter records one
operation before the exercise and two afterwards. The only HTTP receiver
is on loopback. These measurements establish what reached the global
reader. They do not establish external delivery in any deployment.

With `OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED=true` the original exporter
added three SDK metrics and a full Research session added eight. Explicit
no-op meter providers on the exporter and tracer reduced the session count
to three. Langfuse 5.3.0 constructs a batch processor without forwarding
the tracer's meter provider, so the processor still reported processed
spans, queue size and capacity.

Preflight and runtime construction now reject enabled and malformed
settings. On the pinned SDK, an invalid boolean fell back to disabled
but appeared verbatim in warnings. Separate DRA-only processes check
both output streams for the synthetic value. Initializing a host reader
independently can produce its own warnings before DRA starts.

With internal metrics enabled, the rejected session and runtime sent no
traces. With the switch off, the session drained one root in a single
trace request. The direct exporter delivered one root with either setting.
In every host control the original provider remained installed and its
counter was the sole metric, with value three.

## Local platform readback on 2026-12-13

The [isolated v0.6.1 AIO and native CLI](ai-vision-phase0.md) were reused.
This check used the ordinary FastAPI lifespan and `run_deep_agent` with
the [offline graph fixture](../../tests/test_aivision_runtime.py). Its
`deepseek-flash` label and token values are synthetic. No external model or
search request was made. The network researcher had a local search override.
The four controls used the [streaming fixture](../../scripts/aivision_probe_harness.py)
with a normal response, an 800 ms search delay, cancellation after the first
token and a reported zero.

| Control | Spans / roots | Generation / tool | Search (ms) | Native tokens | Segment (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal | 47 / 1 | 5 / 3 | 0.226 | 25 | 173.654 |
| Delayed | 47 / 1 | 5 / 3 | 805.558 | 25 | 980.448 |
| Cancelled | 7 / 1 | 1 / 0 | — | null | 35.538 |
| Reported zero | 47 / 1 | 5 / 3 | 0.214 | 0 | 174.307 |

For each logged trace ID, Native Query returned a complete tree whose IDs
matched the Langfuse trace detail. All four roots carried the expected
`run_id`, `segment_id`, `profile_id=generic` and `collection_mode=privacy`.
The delayed child was `internet_search` beneath `task`. The interrupted
generation showed `ERROR`, `stream_cancelled=true`, `stream_complete=false`
and missing cost. The body canaries and SDK cost/error placeholders were
absent. Phase 1 left non-exception tool outcomes unset pending calibration.
Raw receipts stay in ignored local storage.

## Privacy calibration

The [six-rule snapshot](ai-vision-local-rates.json) applies only to the
isolated weekend experiment from 2026-12-12 00:00 UTC up to 2026-12-14
00:00 UTC. v0.6.1 stores the start timestamp on each Space rule.
`validBefore` is the evidence boundary, not an automatic platform expiry.
Keep this Space isolated. Never reuse these rates for a different time,
region or billing route without checking the provider.

1. Verify the model, region, schedule and currency against
   [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/)
   and [Qwen Max pricing](https://www.alibabacloud.com/help/en/model-studio/qwen-max).
   The snapshot uses off-peak DeepSeek rates and the Beijing Qwen example
   with the OpenAI-compatible transport label. Prices are USD per million
   tokens. Exclude free credits, discounts and search charges.
2. In the dedicated Space's model pricing settings, create the six rules
   with the common `effectiveFrom`. Check that the catalog Flash candidate
   agrees with the manual input, cached input, output and reasoning prices
   before selecting it for alias and reference rows. Verify the saved rule
   version, effective timestamp, kind and rates. Only the Flash manual row
   was exercised by the measured model calls. The [retired chat and reasoner
   names](https://api-docs.deepseek.com/news/news260424/) are illustrative
   references. No Pro or Qwen inference was run. The application
   [route](../../agent/model_routing.py) remains unchanged.
3. Use the [read-only CLI check](../../scripts/aivision_metrics.py) for
   individual trace IDs. Require a complete, one-trace result. For
   historical revaluation, check each generation's `pricingVersion`,
   `pricingSource` and `pricingEffectiveFrom` as well as the aggregate.
   `aggregate_unique_calls` identifies aggregation, not the rate source.

The two [earlier public trials](ai-vision-phase0.md) were queried again,
without any new model calls. The source changed from the bundled catalog
to the timestamped manual rule. Both estimates stayed the same. Recomputing
every generation with exact decimal values gave the following results.
The input total already includes cached tokens. Charge the cache-hit rate
only on that subset and the regular input rate on the remainder.

| Saved trial | Known usage / billable | Total tokens | Cached input | Estimated USD |
| --- | ---: | ---: | ---: | ---: |
| SQLite | 9 / 9 | 65,197 | 50,176 | 0.003852678 |
| asyncio | 6 / 6 | 39,334 | 31,744 | 0.002559882 |

These are diagnostic estimates. No invoice reconciliation was attempted.
Tavily cost remains `not_observed`. Earlier unset tool statuses remain
unknown because historical traces omit the original output.

### Synthetic tool controls

The new cohort used the same offline graph. The known search response
quoted the tool error marker inside an ordinary result. The failure case
returned a leading error marker inside a successful ToolMessage. An
unrecognized object tested the unknown case. The collector observed no
tool content. For each case `aiv query trace metrics` agreed with the
native trace detail.

| Control | Known usage / billable | Tokens | Estimated USD | Successful / failed / unknown tools |
| --- | ---: | ---: | ---: | ---: |
| Normal and delayed, each | 5 / 5 | 25 | 0.00000825 | 2 / 0 / 1 |
| Leading tool error | 5 / 5 | 25 | 0.00000825 | 1 / 1 / 1 |
| Unrecognized result | 5 / 5 | 25 | 0.00000825 | 1 / 0 / 2 |
| Cancelled | 0 / 1 | null | null | 0 / 0 / 0 |
| Reported zero | 5 / 5 | 0 | 0 | 2 / 0 / 1 |

The delegation wrapper `task` had an unrecognized result. Inspect the
child `internet_search` status to distinguish a failed search from a
missing outcome. In the cancellation and zero controls, the native known
token subtotal was zero in both cases. Only the latter reported usage.

### AgentLens Jobs

Use only an isolated v0.6.1 instance with an operator-approved selection
of synthetic privacy traces. For each trace, make an ignored JSON receipt
with its logged `trace_id`, `run_id` and `segment_id`. Use the trusted
[v0.6.1 AIO helper](https://github.com/antgroup/ai-vision/blob/faf1080e3780296879a42aba827121f3ce2c717d/deploy/all-in-one/sample_trace.py)
from the verified source checkout. Point `AIO_HELPERS` at its directory.
Supply `LOCAL_CONFIG` as the path to a private, mode-0600 temporary JSON
file containing the isolated test account's `email`, `password`, `space`
and `project`. Remove temporary credentials after the experiment.

```sh
PYTHONPATH="$AIO_HELPERS" python scripts/aivision_privacy_job.py \
  --port 15174 --config "$LOCAL_CONFIG" --rule total_latency "$NORMAL" "$SLOW"
PYTHONPATH="$AIO_HELPERS" python scripts/aivision_privacy_job.py \
  --port 15174 --config "$LOCAL_CONFIG" --rule tool_success "$NORMAL" "$ERROR_CASE"
```

The [runner](../../scripts/aivision_privacy_job.py) selects a built-in rule
and exact trace IDs. It uses a stable request ID to reconcile repeat
submissions. Add `--verify-task "$TASK_UUID"` with the same selection to
read back an existing task without submitting a Job. The runner checks
the Job, task and persisted records separately.
Record visibility can lag task completion. Keep receipts and CLI output
in ignored storage. The two allowed rules do not require a model connection.

On v0.6.1, both Jobs succeeded with zero reserved Judge slots.
`common/total_latency` produced six records. The normal and delayed roots
measured 182 and 1,003 ms respectively. All six received a good latency
verdict, including the cancelled trace. Check execution status separately.
`common/tool_success` returned five records with **8 successes, 1 failure
and 6 unknown outcomes** across 15 calls. The failure finding pointed to
the exact failing search span. The tool-free cancellation stayed in the
native summary only. Recovery remains unknown because omitted arguments
cannot establish whether a later success corresponds to the same call.
`common/stuck_loop` is excluded from this privacy profile.

## Isolated search contrast

The [one-shot runner](../../scripts/aivision_loop.py) implements the
[operator procedure](../observability.md#一次性重复搜索对照) outside the
Research server. The verified local ARM64 Docker Desktop image descriptor
is bound to the release config by v0.6.1's `verified_image` helper.
The original privacy instance and its volume are excluded.

Run `python -m pytest -q tests/test_aivision_loop*.py` in the optional
environment. Offline tests cover the real public graph with a local model,
the approval and replay checks, closed search values in encoded protobuf,
both native attribute layers, exact diagnostic findings and cleanup
failures. Simulated lifecycle transcripts and rule records provide no
evidence of a platform verdict or successful live cleanup.

### Live rule results and decision

On 2026-12-13 four separately authorized runs of the version 3 runner
at `2388954` each used a new local AI Vision v0.6.1 AIO with seekdb.
Each ran one `public_only=True` graph with a scripted model and three
serial local searches. All searches returned the same fixed summary.
The duplicate pair used one query three times. The varied pair used
three different queries. The two targeted runs admitted only the query
and the fixed summary on the three selected search spans. No prompt,
complete tool message or final answer was sent.

| Case | Queries | Collection | Job verdict | Ordered findings | Protobuf bytes | Free KiB before | Data KiB after |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| A | Repeated | `privacy` | `bad` | 3 | 24,131 | 10,218,336 | 388,444 |
| B | Repeated | `targeted-tool-io` | `bad` | 3 | 24,974 | 10,217,384 | 389,388 |
| C | Varied | `privacy` | `bad` | 3 | 24,131 | 10,217,520 | 389,288 |
| D | Varied | `targeted-tool-io` | `good` | 0 | 24,974 | 10,217,816 | 389,076 |

Native Query returned 60 spans per run. The [verifier](../../scripts/aivision_loop_trace.py)
matched each emitted span to the native row and stored payload before
submitting the exact trace ID. Four distinct Jobs, tasks and persisted
records passed the [single-rule checks](../../scripts/aivision_loop_job.py)
for `common/stuck_loop` v3.0.0. All four reported zero reserved Judge
slots. Across 12 distinct search spans, A, B and C each returned the
three exact search IDs in execution order in both `findings` and
`bad_spans`. D had three verified searches and both lists were empty.
The local receipts retain the IDs. No raw platform record is published.

**Triage.** C is a false positive for repeated arguments. With both IO
fields absent the [rule](https://github.com/antgroup/ai-vision/blob/faf1080e3780296879a42aba827121f3ce2c717d/agentlens/src/agentlens/diagnoser/executors/rule/builtin/common/stuck_loop.py#L54-L104)
cannot distinguish those calls. For B, inspect the reason for retrying
the same search before increasing a retry limit or timeout. For D, skip
that duplicate-query investigation. If the research still appears stalled,
check whether the different searches add useful evidence. All four records
reported `progress=unknown`. A changed query does not establish business
progress. This small control does not estimate field error rates or the
independent contribution of the result summary.

**Decision.** Keep the isolated, separately authorized two-field control
for reproducing suspected duplicate searches. Keep `common/stuck_loop`
out of the ordinary privacy profile. Stop at Track 2B-1. The contrast
answered this question without a Judge, further collection or changes
to the ordinary server. No Track 2B-2 experiment was run. Any persistent
IO mode still requires a separate approved ADR.

**Capacity and removal.** Each targeted batch added 843 uncompressed
protobuf bytes in this fixture. Free space is from `df -Pk /data` before
the trial. Data size is from `du -sk /data` after the Job and includes the
entire fresh instance. These sizes cannot establish per-trace disk costs.
The runner locked the private directory for each run, consumed its own
approval before launch and closed its loopback worker and child processes
before removing the owned container, volume (including traces and diagnosis),
network and temporary workspace. After each run a second check found no
matching resources and confirmed the port could be bound again before the
next authorization was used. Concurrent batches were excluded. The checks
establish resource removal, with no claim of physical media erasure.

### Earlier attempts and recovery

The records below describe the two earlier stops and the checks that
preceded the four completed runs. Neither stopped attempt produced a
diagnosis.

### First duplicate control on Docker Desktop

On 2026-12-13 the first authorized duplicate control with omitted IO
stopped at the isolation check. On this host (Docker Engine 29.7.2),
the pinned container was healthy and the network was internal. Inspect
returned `{"5174/tcp":[]}` despite the requested loopback publication.
The instance therefore lacked the required host binding. No account,
graph, trace or Job was created. Capacity was not measured. The runner
consumed this authorization and issued no successful receipt.

The runner reported removal. Independent checks found no matching
container, network, volume or temporary workspace. The other three
authorizations were revoked before launch. This observation only establishes
the behavior of this local network configuration. A healthy container
alone cannot certify that the approved endpoint exists. The
[offline regression](../../tests/test_aivision_loop.py) reproduces the
empty binding and checks the new isolated path and teardown order.
The second request format requires an internal network and zero Docker
port mappings. A short-lived [loopback connection](../../scripts/aivision_loop_link.py)
checks ownership against the container ID before each exchange. It sends
only approved paths to the fixed web listener inside that container.
The earlier authorizations cannot be used with this request format.

### Isolated connection check

On 2026-12-13 a separately approved health run used a fresh container,
internal network and data volume with no published Docker ports. The
host connection forwarded one unauthenticated `GET /` to the container's
web listener. HTTP 200, HTML content type, the AI Vision title and the
root element matched the [official page](https://github.com/antgroup/ai-vision/blob/faf1080e3780296879a42aba827121f3ce2c717d/ai-vision/vfe/index.html).
The image also performs its own internal readiness checks.
The runner created no account, started no research and sent no telemetry.

Before the read, `df -Pk /data` reported 10,218,828 KiB available.
After the read, `du -sk /data` reported 386,756 KiB for the whole
disposable instance, including startup data. This does not measure storage
per trace. The runner closed the connection and child process before
removing the container, volume, network and temporary workspace. A second
check found none of those resources and confirmed the host port was free.
The receipt matched the consumed request digest. No research authorization
was inferred from this health result.

### Native query contract

The next authorized duplicate control on 2026-12-13 completed the
synthetic graph and received a successful HTTP response for a single
privacy batch. The local request filter then rejected the first native
read. The pinned `wait_for_trace` helper put `agent_product` before
`agent_uuid`. The original filter required the reverse order.
Ingestion persistence could not be confirmed, no Job was submitted and
no verdict was obtained. The runner closed its connection. A separate
check confirmed release of all three Docker resources, the workspace
and port. The unused authorizations for this version were revoked.

Request version 3 binds the [filter](../../scripts/aivision_loop_link.py)
and pinned helper hashes to the comparison scope. Both reads now require
the exact product, Agent UUID and detail flag, in the helper's order.
Missing, repeated and additional parameters are rejected.
The [local protocol tests](../../tests/test_aivision_loop_link.py)
cover the account, ingest, readback and Job paths. Native verification
also rejects flattened attribute overrides, missing SDK or tool provenance
and inconsistent parent IDs.

An additional offline replay used the actual v0.6.1 `Platform` and
`wait_for_trace` on disposable loopback ports with in-memory responses.
For each of two fixtures the filter admitted four identical detail GETs
(not yet visible, incomplete, complete, final read) and six diagnostic
requests. Each simulated Job was submitted once, including when its
records list was initially empty. The local worker exited and its port
was reusable in both cases. This check does not measure the live rule.
