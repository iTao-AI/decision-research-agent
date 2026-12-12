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
