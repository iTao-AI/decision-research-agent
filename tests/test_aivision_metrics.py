"""Synthetic, provider-free checks for the privacy Native Query reader."""

from copy import deepcopy
import json
import subprocess

import pytest

from scripts import aivision_metrics as reader

TRACE = "ab" * 16
PROJECT = "test-project"


def pair(tokens=0, tools=()):
    known = int(tokens is not None)
    amount = None if not known else "0.001" if tokens else "0"
    costs = dict(billableCalls=1, knownCostCalls=known, knownSubtotal=amount,
                 manualCalls=known, reportedCalls=0, catalogCalls=0, aliasCalls=0,
                 referenceCalls=0, unknownCalls=1-known, currency="USD", additive=True)
    semantics = dict(
        coverage=dict(billableCalls=1, knownUsageCalls=known, knownTokens=tokens or 0,
                      knownCostCalls=known),
        costCoverage=costs,
        reportedUsage={k: dict(value=v, reportedCalls=known) for k, v in
                       (("input", tokens), ("output", 0 if known else None), ("total", tokens))},
        usage=dict(input=tokens, output=0 if known else None, total=tokens,
                   unknownReason=None if known else "usage_missing",
                   cost=dict(source="aggregate_unique_calls", currency="USD", total=amount),
                   costCoverage=costs),
    )
    spans = [
        dict(trace_id=TRACE, span_id=f"{i+1:016x}",
             start_time_unix_nano="2026-12-12T19:47:34.485003Z",
             resource_attributes={"agentic.collection.mode": "privacy",
                                  "aivision.agent.id": PROJECT},
             attributes={"langfuse.observation.type": "tool" if i else "generation",
                         "langfuse.trace.metadata.collection_mode": '"privacy"'},
             status={"code": code, "message": "SECRET"})
        for i, code in enumerate(["UNSET", *tools])
    ]
    for span in spans:
        span["space_id"] = "local"
        span["resource_attributes"]["aivision.space.id"] = "local"
        span["payload"] = deepcopy(span)
    detail = dict(traceId=TRACE, meta=dict(complete=True, expectedSpanCount=len(spans)),
                  semantics=semantics, spans=spans)
    metrics = dict(**deepcopy(semantics), traceCount=1, spanCount=len(spans),
                   toolCount=len(tools), generationCount=1,
                   meta=dict(complete=True, agent_uuid=PROJECT, agent_product="langfuse",
                             filters=[dict(field="trace_id", op="in", value=[TRACE])]))
    return detail, metrics


@pytest.mark.parametrize("tokens,cost", [(None, None), (0, "0"), (7, "0.001")])
def test_usage_and_cost(tokens, cost):
    row = reader.summarize(TRACE, PROJECT, *pair(tokens))
    assert row["coverage"]["knownTokens"] == (tokens or 0)
    assert row["coverage"]["knownUsageCalls"] == int(tokens is not None)
    assert row["usage"]["total"] == tokens
    assert row["cost"]["total"] == cost
    assert row["costCoverage"]["manualCalls"] == int(tokens is not None)
    assert row["tavilyCost"] == "not_observed"
    assert row["recovery"] == "unknown"


@pytest.mark.parametrize("code", [0, 2, True, "1", 3])
def test_reject_contradictory_stored_tool_status(code):
    detail, metrics = pair(7, ["OK"])
    detail["spans"][-1]["payload"]["status_code"] = code
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_native_no_io_outcomes_and_no_raw_fields():
    detail, metrics = pair(7, [1, "ok", "STATUS_CODE_OK", 2, "ERROR", "STATUS_CODE_ERROR",
                               "UNSET", 0, "OK"])
    detail["spans"][-1]["attributes"]["langfuse.observation.level"] = "ERROR"
    detail["spans"][-1]["payload"]["attributes"]["langfuse.observation.level"] = "ERROR"
    row = reader.summarize(TRACE, PROJECT, detail, metrics)
    assert row["tools"] == dict(success=3, failure=4, unknown=2)
    assert "SECRET" not in json.dumps(row)


@pytest.mark.parametrize("mutate", [
    lambda d, m: d.update(traceId="cd"*16),
    lambda d, m: d["meta"].update(complete=False),
    lambda d, m: m["meta"].update(complete=False),
    lambda d, m: m["meta"].update(agent_uuid="other"),
    lambda d, m: m["meta"].update(filters=[]),
    lambda d, m: m.update(traceCount=2),
    lambda d, m: m.update(spanCount=1),
    lambda d, m: m.update(toolCount=0),
    lambda d, m: m["coverage"].update(knownTokens=1),
    lambda d, m: m["coverage"].update(knownUsageCalls=True),
    lambda d, m: m["usage"]["cost"].update(total=None),
    lambda d, m: m["costCoverage"].update(manualCalls=0),
    lambda d, m: d["spans"][1].update(span_id=d["spans"][0]["span_id"]),
    lambda d, m: d["spans"][0].update(trace_id="ff"*16),
    lambda d, m: d["spans"][0]["resource_attributes"].update({"agentic.collection.mode": "io"}),
    lambda d, m: d["spans"][1]["attributes"].update({"langfuse.observation.output": "SECRET"}),
])
def test_fail_closed(mutate):
    detail, metrics = pair(0, ["OK"])
    mutate(detail, metrics)
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_closed_output_even_if_both_responses_agree():
    detail, metrics = pair()
    for data in (detail["semantics"], metrics):
        data["usage"]["cost"]["total"] = "SECRET"
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_cli_scoped_to_one_trace(monkeypatch, tmp_path):
    detail, metrics = pair()
    calls = []

    def run(args, *, env, **kwargs):
        assert env["AIVISION_ENDPOINT"] == "http://127.0.0.1:15174"
        assert env["AIVISION_SPACE_KEY"] == "SECRET"
        assert "SECRET" not in str(args)
        assert "HTTPS_PROXY" not in env
        calls.append(args[3])
        if args[3] == "metrics":
            assert json.loads(args[args.index("--filter")+1]) == metrics["meta"]["filters"]
        return subprocess.CompletedProcess(args, 0, json.dumps(
            detail if args[3] == "get" else metrics))
    monkeypatch.setenv("HTTPS_PROXY", "SECRET")
    monkeypatch.setattr(subprocess, "run", run)
    config = dict(space="local", project=PROJECT, key="SECRET")
    result = reader.query(TRACE, config, tmp_path, "aiv", 15174)
    assert calls == ["get", "metrics"]
    assert result["trace_id"] == TRACE
    with pytest.raises(ValueError):
        reader.query("--endpoint", config, tmp_path, "aiv", 15174)
    assert len(calls) == 2


def test_cli_failure_never_echoes_input_or_partial_rows(capsys):
    assert reader.main(["--aiv", "aiv", "--port", "15174", "SECRET"]) != 0
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err and "SECRET" not in output.err


@pytest.mark.parametrize("nested", [False, True])
def test_reported_subtotal_is_not_a_canonical_total(nested):
    detail, metrics = pair(7)
    second = deepcopy(detail["spans"][0])
    second["span_id"] = "ba" * 8
    second["payload"]["span_id"] = second["span_id"]
    detail["spans"].append(second)
    detail["meta"]["expectedSpanCount"] = 2
    metrics.update(generationCount=2, spanCount=2)
    known = 2 if nested else 1
    for data in (detail["semantics"], metrics):
        data["coverage"].update(billableCalls=2, knownUsageCalls=known, knownCostCalls=known)
        for report in data["reportedUsage"].values():
            report.update(reportedCalls=known)
        data["costCoverage"].update(billableCalls=2, knownCostCalls=known,
                                    manualCalls=known, unknownCalls=2-known,
                                    additive=not nested,
                                    knownSubtotal=None if nested else "0.001")
        data["usage"].update(input=None, output=None, total=None, unknownReason=(
            "ambiguous_nested_generations" if nested else "usage_missing"))
        data["usage"]["cost"]["total"] = None
    row = reader.summarize(TRACE, PROJECT, detail, metrics)
    assert row["coverage"]["knownTokens"] == 7
    assert row["usage"]["total"] is None
    assert row["cost"]["total"] is None


@pytest.mark.parametrize("field,value", [
    ("manualCalls", 0), ("reportedCalls", 1), ("knownSubtotal", None),
])
def test_inconsistent_rate_evidence(field, value):
    detail, metrics = pair(7)
    for data in (detail["semantics"], metrics):
        data["costCoverage"][field] = value
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_query_failure_hides_cli_stderr(monkeypatch, capsys):
    monkeypatch.setenv("AIVISION_SPACE_ID", "local")
    monkeypatch.setenv("AIVISION_AGENT_UUID", PROJECT)
    monkeypatch.setenv("AIVISION_SPACE_KEY", "SECRET")

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("SECRET", 1, stderr="SECRET")

    monkeypatch.setattr(subprocess, "run", fail)
    assert reader.main(["--aiv", reader.sys.executable, "--port", "15174", TRACE]) == 1
    output = capsys.readouterr()
    assert not output.out and output.err and "SECRET" not in output.err


def test_invalid_arguments_never_echo_credentials(capsys):
    assert reader.main(["--aiv", "aiv", "--port", "SECRET", TRACE]) == 1
    output = capsys.readouterr()
    assert not output.out and "SECRET" not in output.err


@pytest.mark.parametrize("priced", [False, True])
def test_missing_usage_never_gains_zero_cost(priced):
    detail, metrics = pair(None)
    for data in (detail["semantics"], metrics):
        data["costCoverage"]["knownSubtotal"] = "0"
        if priced:
            data["coverage"]["knownCostCalls"] = 1
            data["costCoverage"].update(knownCostCalls=1, manualCalls=1, unknownCalls=0)
            data["usage"]["cost"]["total"] = "0"
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


@pytest.mark.parametrize("mutate", [
    lambda data: data["usage"].update(input=900),
    lambda data: data["usage"].update(output=False),
    lambda data: data["reportedUsage"]["input"].update(reportedCalls=0),
    lambda data: data["reportedUsage"]["output"].update(value=None),
    lambda data: data["reportedUsage"]["output"].update(value=42),
    lambda data: (data["reportedUsage"]["input"].update(value=900),
                  data["usage"].update(input=900)),
    lambda data: data["costCoverage"].update(reportedCalls=1, manualCalls=0),
])
def test_consistent_but_invalid_metrics(mutate):
    detail, metrics = pair(7)
    for data in (detail["semantics"], metrics):
        mutate(data)
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


@pytest.mark.parametrize("layer", ["top", "payload"])
@pytest.mark.parametrize("field,key", [
    ("attributes", "aivision.request.output"),
    ("attributes", "langfuse.observation.input"),
    ("attributes", "gen_ai.tool.call.arguments"),
    ("attributes", "langfuse.trace.metadata.collection_mode"),
    ("resource_attributes", "agentic.collection.mode"),
    ("resource_attributes", "aivision.agent.id"),
    ("resource_attributes", "aivision.space.id"),
])
def test_scope_and_privacy_in_both_layers(layer, field, key):
    detail, metrics = pair(7)
    span = detail["spans"][0]
    (span if layer == "top" else span["payload"])[field][key] = "other"
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_configured_space_must_match():
    detail, metrics = pair(7)
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics, space="other")


@pytest.mark.parametrize("record,key", [
    ("detail", "agent_uuid"), ("detail", "space_id"),
    ("meta", "agent_uuid"), ("meta", "space_id"), ("metrics", "space_id"),
])
def test_optional_scope_markers(record, key):
    detail, metrics = pair(7)
    {"detail": detail, "meta": detail["meta"], "metrics": metrics["meta"]}[record][key] = "other"
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)


def test_io_in_both_resource_copies():
    detail, metrics = pair(7)
    span = detail["spans"][0]
    for layer in (span, span["payload"]):
        layer["resource_attributes"]["aivision.request.output"] = "SECRET"
    with pytest.raises(ValueError):
        reader.summarize(TRACE, PROJECT, detail, metrics)
