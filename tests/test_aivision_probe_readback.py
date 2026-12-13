"""Contract examples for the two AI Vision v0.6.1 reads. No provider or SDK."""

import json

import pytest


TRACE = "ab" * 16
ROOT = "0000000000000001"
META = dict(run_id="run-1", segment_id="seg-1", profile_id="generic", collection_mode="privacy")


def _read(native, decoded, case):
    from scripts.aivision_probe_readback import validate_trace

    return validate_trace(
        native, case=case, trace_id=TRACE, run_id="run-1", segment_id="seg-1", decoded=decoded,
    )


def _detail(case="normal"):
    """Only relevant fields from OpenAPI detail and its native Langfuse projection."""
    cancel = case == "cancel"
    public = case == "public"
    count = 1 if cancel or public else 5
    tokens = (None, None, None) if cancel else (0, 0, 0) if case == "zero" else (3, 2, 5)
    total = None if cancel else count * tokens[2]
    model = "deepseek-flash" if public else "dra-probe"
    provider = "deepseek" if public else "synthetic"
    tools = [] if cancel else ["task", "internet_search", "write_file"]
    spans, observations = [], []
    names = ["dra.research_segment"] + ["chat." + model] * count + tools
    task_id = f"{count + 2:016x}"
    for i, name in enumerate(names):
        sid = f"{i + 1:016x}"
        parent = task_id if name == "internet_search" else ROOT if i else ""
        kind = "SPAN" if not i else "GENERATION" if i <= count else "TOOL"
        error = cancel and i == 1
        duration = 1500 if i == 0 else 900 if name == "task" else 50
        if name == "internet_search" and case == "slow":
            duration = 850
        attrs = {"langfuse.observation.type": kind.lower()}
        span = {
            "trace_id": TRACE, "span_id": sid, "parent_span_id": parent, "name": name,
            "attributes": attrs, "status": {"code": "ERROR" if error else "UNSET",
                                           "message": "CancelledError" if error else ""},
            "events": [], "links": [], "duration_nano": duration * 1_000_000,
        }
        item = {
            "traceId": TRACE, "id": sid, "parentObservationId": parent or None, "name": name,
            "type": kind, "latency": duration / 1000, "input": None, "output": None,
            "level": "ERROR" if error else "DEFAULT", "statusMessage": None, "metadata": {},
        }
        if not i:
            attrs.update({"langfuse.trace.metadata." + k: json.dumps(v) for k, v in META.items()})
            attrs.update({"aivision.otlp.scope.name": "langfuse-sdk",
                          "aivision.otlp.scope.version": "5.3.0", "aivision.otlp.sdk.language": "python"})
        if kind == "GENERATION":
            attrs.update({"gen_ai.provider.name": provider, "langfuse.observation.model.name": model})
            span["usage"] = {"input": tokens[0], "output": tokens[1], "total": tokens[2],
                             "unknownReason": "usage_missing" if cancel else None,
                             "cost": {"total": None},
                             "raw": {} if cancel else {"gen_ai.usage.total_tokens": tokens[2]}}
            # This legacy shape loses the difference between missing and zero.
            item.update(model=model, timeToFirstToken=0.025, usage={"total": tokens[2] or 0},
                        costDetails={}, calculatedTotalCost=None)
        if error:
            item["metadata"] = {"stream_cancelled": True, "stream_complete": False}
        spans.append(span)
        observations.append(item)
    native = {
        "traceId": TRACE, "spans": spans,
        "meta": {"complete": True, "expectedSpanCount": len(spans)},
        "semantics": {
            "input": None, "output": None, "rootObservationId": ROOT,
            "rootSelectionReason": "root", "missingParentIds": [],
            "usage": {"input": None if cancel else count * tokens[0],
                      "output": None if cancel else count * tokens[1], "total": total,
                      "unknownReason": "usage_missing" if cancel else None, "cost": {"total": None}},
            "coverage": {"billableCalls": count, "knownUsageCalls": 0 if cancel else count,
                         "knownTokens": total or 0, "knownCostCalls": 0},
        },
    }
    decoded = {"id": TRACE, "metadata": META.copy(), "observations": observations,
               "input": None, "output": None, "totalCost": None}
    return native, decoded


def test_summary_correlates_unordered_reads_without_echoing_identifiers():
    native, decoded = _detail()
    decoded["observations"].reverse()
    assert _read(native, decoded, "normal") == {
        "spans": 9, "generations": 5, "tools": 3, "errors": 0,
        "duration_ms": 1500, "internet_search_ms": 50, "max_generation_ms": 50, "max_ttft_ms": 25,
        "input_tokens": 15, "output_tokens": 10, "total_tokens": 25,
    }


def test_summary_finds_delayed_nested_tool_in_openapi_envelope():
    native, decoded = _detail("slow")
    assert _read({"code": 0, "data": native}, decoded, "slow")["internet_search_ms"] == 850


def test_public_calls_keep_actual_counts():
    assert _read(*_detail("public"), "public")["total_tokens"] == 5


def test_cancelled_usage_stays_missing_despite_legacy_zero():
    result = _read(*_detail("cancel"), "cancel")
    assert result["errors"] == 1
    assert result["total_tokens"] is None and result["internet_search_ms"] is None
    assert _read(*_detail("zero"), "zero")["total_tokens"] == 0


def test_native_duration_tolerates_only_one_nanosecond_of_rounding():
    native, decoded = _detail("slow")
    search = native["spans"][-2]
    search["duration_nano"] += 1
    assert _read(native, decoded, "slow")["internet_search_ms"] == 850
    search["duration_nano"] += 1
    with pytest.raises(ValueError):
        _read(native, decoded, "slow")


@pytest.mark.parametrize("field", ["gen_ai.usage.input_tokens", "langfuse.observation.usage_details"])
@pytest.mark.parametrize("payload", [True, False])
@pytest.mark.parametrize("index", [0, 1])
def test_cancel_rejects_raw_usage_even_when_zero(field, payload, index):
    native, decoded = _detail("cancel")
    span = native["spans"][index]
    attrs = span["attributes"].copy() if payload else span["attributes"]
    attrs[field] = 0
    if payload:
        span["payload"] = json.dumps({"attributes": attrs})
    with pytest.raises(ValueError):
        _read(native, decoded, "cancel")


@pytest.mark.parametrize("key,value", [
    ("private.body", "private"), ("service.version", "private"),
    ("service.name", "private"), ("telemetry.sdk.language", "private"),
    ("agentic.collection.mode", "private"),
])
@pytest.mark.parametrize("location", ["resource", "resource_attributes", "payload"])
def test_native_resource_allowlist_applies_to_each_copy(location, key, value):
    native, decoded = _detail()
    span = native["spans"][1]
    resource = {"service.name": "decision-research-agent", "service.version": "0.2.2",
                "telemetry.sdk.language": "python", "agentic.collection.mode": "privacy"}
    if location == "payload":
        span["payload"] = {"attributes": span["attributes"], "resource_attributes": resource}
    else:
        span[location] = resource
    assert _read(native, decoded, "normal")["tools"] == 3
    resource[key] = value
    with pytest.raises(ValueError) as error:
        _read(native, decoded, "normal")
    assert "private" not in str(error.value)


def test_valid_resource_copies_must_agree():
    native, decoded = _detail()
    span = native["spans"][1]
    resource = {"service.name": "decision-research-agent", "service.version": "0.2.2",
                "telemetry.sdk.language": "python", "agentic.collection.mode": "privacy"}
    span.update(resource=resource, resource_attributes=resource.copy(),
                payload={"attributes": span["attributes"], "resource_attributes": resource.copy()})
    assert _read(native, decoded, "normal")["tools"] == 3
    span["payload"]["resource_attributes"]["service.version"] = "0.2.3"
    with pytest.raises(ValueError):
        _read(native, decoded, "normal")


@pytest.mark.parametrize("case,change", [
    ("public", lambda n, d: d["observations"][-1].update(type="SPAN")),
    ("public", lambda n, d: n["spans"][-1]["attributes"].update({"langfuse.observation.type": "span"})),
    ("slow", lambda n, d: n["spans"][-2].update(duration_nano=0)),
    ("slow", lambda n, d: d["observations"][-2].update(latency=0.02)),
    ("normal", lambda n, d: n["spans"][1]["attributes"].update({"langfuse.observation.type": "tool"})),
    ("normal", lambda n, d: n["spans"][1]["attributes"].update({"langfuse.observation.model.name": "private"})),
    ("normal", lambda n, d: n["spans"][1]["attributes"].update({"langfuse.observation.metadata.key": "private"})),
    ("normal", lambda n, d: n["spans"][1]["usage"].update(raw={"langfuse.observation.cost_details": "{}"})),
    ("normal", lambda n, d: d["observations"][1].update(metadata={"text": "private"})),
    ("normal", lambda n, d: n["spans"][1]["attributes"].update({"langfuse.trace.metadata.run_id": '"private"'})),
    ("normal", lambda n, d: n["spans"][1]["attributes"].update({"private.body": "private"})),
    ("normal", lambda n, d: n["spans"][0]["attributes"].pop("aivision.otlp.sdk.language")),
    ("normal", lambda n, d: n["spans"][0]["attributes"].update({"langfuse.trace.metadata.run_id": '"private"'})),
    ("normal", lambda n, d: n["spans"][0].update(events=[{"body": "private"}])),
    ("normal", lambda n, d: n["meta"].update(complete=False)),
    ("normal", lambda n, d: n["meta"].update(expectedSpanCount=12)),
    ("normal", lambda n, d: n.update(traceId="private")),
    ("normal", lambda n, d: n["spans"][1].update(trace_id="private")),
    ("normal", lambda n, d: d["observations"].pop()),
    ("normal", lambda n, d: d["observations"][1].update(id=ROOT)),
    ("normal", lambda n, d: d["observations"][2].update(parentObservationId=None)),
    ("normal", lambda n, d: d["metadata"].update(run_id='"run-1"')),
    ("normal", lambda n, d: d["metadata"].pop("segment_id")),
    ("normal", lambda n, d: d["metadata"].update(profile_id="private")),
    ("normal", lambda n, d: d["metadata"].update(collection_mode="private")),
    ("normal", lambda n, d: d["observations"][1].update(type="SPAN")),
    ("normal", lambda n, d: d["observations"][-2].update(type="SPAN")),
    ("normal", lambda n, d: d["observations"][1].pop("timeToFirstToken")),
    ("normal", lambda n, d: d["observations"][1].update(timeToFirstToken=float("nan"))),
    ("normal", lambda n, d: d["observations"][1].update(model="private")),
    ("normal", lambda n, d: n["spans"][1]["attributes"].pop("gen_ai.provider.name")),
    ("public", lambda n, d: d["observations"][1].update(model="deepseek-pro")),
    ("normal", lambda n, d: n["spans"][-1]["attributes"].update({"gen_ai.tool.call.result": "private"})),
    ("normal", lambda n, d: n["spans"][1].update(payload='{"attributes":{"exception.message":"private"}}')),
    ("normal", lambda n, d: d["observations"][1].update(input="private")),
    ("normal", lambda n, d: n["semantics"].update(output="private")),
    ("normal", lambda n, d: n["spans"][1]["usage"].update(total=10)),
    ("normal", lambda n, d: n["semantics"]["usage"].update(total=5)),
    ("zero", lambda n, d: n["spans"][1]["usage"].update(total=False)),
    ("zero", lambda n, d: n["semantics"]["coverage"].update(knownUsageCalls=0)),
    ("cancel", lambda n, d: n["semantics"]["coverage"].update(knownCostCalls=1)),
    ("cancel", lambda n, d: n["semantics"]["coverage"].update(knownTokens=False)),
    ("cancel", lambda n, d: n["spans"][1]["usage"].update(raw={"gen_ai.usage.total_tokens": 0})),
    ("cancel", lambda n, d: n["spans"][1]["usage"].pop("total")),
    ("cancel", lambda n, d: n["spans"][1]["usage"].update(total=0)),
    ("cancel", lambda n, d: n["spans"][1]["usage"]["cost"].update(total=0)),
    ("cancel", lambda n, d: n["spans"][1]["attributes"].update({"langfuse.observation.cost_details": '{"total":0}'})),
    ("cancel", lambda n, d: n["spans"][1]["status"].update(message="private")),
    ("cancel", lambda n, d: d["observations"][1].update(statusMessage="private")),
    ("cancel", lambda n, d: d["observations"][1].update(level="DEFAULT")),
    ("cancel", lambda n, d: d["observations"][1]["metadata"].pop("stream_complete")),
    ("cancel", lambda n, d: d["observations"][1]["metadata"].update(stream_cancelled=1)),
], ids=lambda item: f"mutation-L{item.__code__.co_firstlineno}" if callable(item) else item)
def test_partial_inconsistent_or_private_data_fails_closed(case, change):
    native, decoded = _detail(case)
    change(native, decoded)
    with pytest.raises(ValueError) as error:
        _read(native, decoded, case)
    assert "private" not in str(error.value)


@pytest.mark.parametrize("parent", [None, "a" * 16, "0000000000000002"])
def test_rejects_second_root_missing_parent_and_cycle_even_when_both_reads_agree(parent):
    native, decoded = _detail()
    native["spans"][1]["parent_span_id"] = parent
    decoded["observations"][1]["parentObservationId"] = parent
    with pytest.raises(ValueError):
        _read(native, decoded, "normal")


def test_search_must_remain_a_descendant_of_the_synthetic_task():
    native, decoded = _detail()
    native["spans"][-2]["parent_span_id"] = ROOT
    decoded["observations"][-2]["parentObservationId"] = ROOT
    with pytest.raises(ValueError):
        _read(native, decoded, "normal")


def test_malformed_api_errors_never_echo_provider_detail():
    native, decoded = _detail()
    for bad in (None, [], {"code": 3035, "message": "private", "data": native}):
        with pytest.raises(ValueError) as error:
            _read(bad, decoded, "normal")
        assert "private" not in str(error.value)


def test_closed_root_can_also_record_the_cancellation_cutoff():
    native, decoded = _detail("cancel")
    native["spans"][0]["status"] = {"code": "ERROR", "message": "CancelledError"}
    decoded["observations"][0].update(
        level="ERROR", metadata={"stream_cancelled": True, "stream_complete": False}
    )
    assert _read(native, decoded, "cancel")["errors"] == 2


def test_public_tool_error_code_stays_visible_only_as_a_count():
    native, decoded = _detail("public")
    native["spans"][-2]["status"] = {"code": "ERROR", "message": "execution_error"}
    decoded["observations"][-2].update(level="ERROR")
    assert _read(native, decoded, "public")["errors"] == 1
