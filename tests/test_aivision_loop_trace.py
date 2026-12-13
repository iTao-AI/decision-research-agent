"""Offline contracts for a closed three-search contrast. No runtime or IO targets."""
from copy import deepcopy
import json

import pytest

pytest.importorskip("langfuse")
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from test_aivision_sanitizer import META, OBS, RUN, context, span, wrapped
from scripts import aivision_loop_trace as trace


def fixture(case="progressing", mode="targeted-tool-io", change=None):
    req = dict(case=case, collection_mode=mode)
    items = [span(), span("task", span_id=2, kind="tool", parent=context(1))]
    for i, suffix in enumerate("abc" if case == "progressing" else "aaa"):
        attrs = {OBS + "input": json.dumps({"query": "sample-" + suffix}),
                 OBS + "output": wrapped("one match", tool_call_id=f"search-{i}")}
        if change and i == 1:
            attrs.update(change)
        item = span("internet_search", span_id=i+3, parent=context(2), kind="tool", attrs=attrs)
        item._start_time, item._end_time = 200 + i * 50, 225 + i * 50
        items.append(item)
    return req, items


@pytest.mark.parametrize("case", ["progressing", "duplicate"])
@pytest.mark.parametrize("mode", ["privacy", "targeted-tool-io"])
def test_closed_projection_only_uses_the_fixed_search_values(case, mode):
    req, items = fixture(case, mode)
    batch, receipt = trace.project(req, RUN, list(reversed(items)))
    assert receipt["search_span_ids"] == [f"{i:016x}" for i in (3, 4, 5)]
    wire = encode_spans(batch).SerializeToString()
    assert b"CANARY" not in wire and b"search-0" not in wire
    for token in (b"sample-a", b"one match", b"langfuse.observation.input", b"langfuse.observation.output"):
        assert (token in wire) == (mode == "targeted-tool-io")
    for s in batch:
        assert s.resource.attributes["agentic.collection.mode"] == mode
        assert s.attributes[META + "collection_mode"] == json.dumps(mode)
        if s.name != "internet_search" or mode == "privacy":
            assert OBS + "input" not in s.attributes and OBS + "output" not in s.attributes
    assert b"sample-" not in json.dumps(receipt).encode()


@pytest.mark.parametrize("change", [
    {OBS+"input": '{"query":"private"}'}, {OBS+"input": '{"query":"sample-b","x":"private"}'},
    {OBS+"input": '{"query":"private","query":"sample-b"}'}, {OBS+"input": 'x'*70000},
    {OBS+"output": wrapped("extra")}, {OBS+"output": wrapped("one match", status="error")},
    {OBS+"output": "one match"}, {META+"run_id": json.dumps("run_"+"7"*32)},
    {META+"profile_id": '"talent-hiring-signal"'},
])
def test_reject_unapproved_searches(change):
    with pytest.raises(ValueError):
        req, items = fixture(change=change)
        trace.project(req, RUN, items)


@pytest.mark.parametrize("fault", ["missing", "foreign", "cycle", "overlap", "duplicate", "extra", "bad-mode"])
def test_no_partial_batch(fault):
    req, items = fixture()
    if fault == "missing":
        items.pop()
    if fault == "foreign":
        items[-1]._context = context(5, trace_id=23)
    if fault == "cycle":
        items[1]._parent = context(5)
    if fault == "overlap":
        items[3]._start_time = items[2].start_time
    if fault == "duplicate":
        items.append(items[-1])
    if fault == "extra":
        items.append(span("write_file", span_id=9, parent=context(2), kind="tool"))
    if fault == "bad-mode":
        req["collection_mode"] = "full-local"
    with pytest.raises(ValueError):
        trace.project(req, RUN, items)


def detail(batch, receipt):
    tid = receipt["trace_id"]
    rows = []
    for s in batch:
        attrs = dict(s.attributes)
        attrs.update({"aivision.otlp.scope.name": "langfuse-sdk", "aivision.otlp.scope.version": "5.3.0",
                      "aivision.otlp.sdk.language": "python"})
        sources = {}
        if attrs[OBS+"type"] == "tool":
            attrs.update({"gen_ai.tool.call.name": s.name, "gen_ai.tool.name": s.name})
            sources.update({"gen_ai.tool.call.name": "span.name", "gen_ai.tool.name": "span.name"})
        if OBS+"input" in attrs:
            attrs.update({"gen_ai.tool.call.arguments": attrs[OBS+"input"],
                          "gen_ai.tool.call.result": attrs[OBS+"output"]})
            sources.update({"gen_ai.tool.call.arguments": OBS+"input",
                            "gen_ai.tool.call.result": OBS+"output"})
        if sources:
            attrs["aivision.normalization.sources"] = json.dumps(sources)
        resource = {**s.resource.attributes, "aivision.agent.id": "agent", "aivision.space.id": "space"}
        row = dict(trace_id=tid, span_id=f"{s.context.span_id:016x}", name=s.name,
                   parent_span_id=f"{s.parent.span_id:016x}" if s.parent else "",
                   attributes=attrs, resource_attributes=resource)
        code = s.status.status_code
        rows.append(dict(**row, status={"code": code.name}, resource=resource, space_id="space",
                         payload=deepcopy(dict(**row, status_code=code.value))))
    return dict(traceId=tid, spans=rows, meta={"expectedSpanCount": len(batch), "complete": True},
                semantics={"rootObservationId": rows[0]["span_id"], "input": None, "output": None})


@pytest.mark.parametrize("mode", ["privacy", "targeted-tool-io"])
@pytest.mark.parametrize("fault", ["other", "missing", "root", "args", "result", "body", "attr",
                                  "resource", "seal", "tool", "status", "top", "bool", "scope",
                                  "normalization", "missing-source", "missing-origin",
                                  "flat-attribute", "flat-resource", "root-disagrees", "child-root", "none"])
def test_native_storage_and_readback_must_agree(mode, fault):
    req, items = fixture(mode=mode)
    batch, receipt = trace.project(req, RUN, items)
    result = detail(batch, receipt)
    root, task, a, b, c = result["spans"]
    if fault == "other":
        c["trace_id"] = "a"*32
    if fault == "missing":
        result["spans"].pop()
    if fault == "root":
        result["semantics"]["output"] = "private"
    if fault == "args":
        b["payload"]["attributes"]["gen_ai.tool.call.arguments"] = "unexpected"
    if fault == "result":
        b["attributes"]["gen_ai.tool.call.result"] = "unexpected"
    if fault == "body":
        task["payload"]["output"] = "private"
    if fault == "attr":
        root["attributes"][OBS+"input"] = "private"
    if fault == "resource":
        task["payload"]["resource_attributes"]["aivision.agent.id"] = "wrong"
    if fault == "seal":
        a["attributes"][META+"collection_mode"] = "unknown"
    if fault == "tool":
        b["attributes"]["gen_ai.tool.name"] = "other"
    if fault == "status":
        c["status"]["code"] = "ERROR"
    if fault == "top":
        result["output"] = "private"
    if fault == "bool":
        c["payload"]["status_code"] = True
    if fault == "scope":
        a["payload"]["attributes"]["aivision.otlp.scope.name"] = "foreign"
    if fault == "normalization":
        a["attributes"]["aivision.normalization.sources"] = '{"new.field":"private"}'
    if fault == "missing-source":
        b["attributes"].pop("aivision.normalization.sources")
    if fault == "missing-origin":
        task["payload"]["attributes"].pop("aivision.otlp.sdk.language")
    if fault == "flat-attribute":
        b["attributes.langfuse.observation.input"] = "private"
    if fault == "flat-resource":
        task["payload"]["resource.attributes.aivision.space.id"] = "other"
    if fault == "root-disagrees":
        root["payload"]["parent_span_id"] = None
    if fault == "child-root":
        task["parent_span_id"] = task["payload"]["parent_span_id"] = "0"*16
    if fault == "none":
        trace.verify(result, "space", "agent", batch, receipt)
    else:
        with pytest.raises(ValueError):
            trace.verify(result, "space", "agent", batch, receipt)


@pytest.mark.parametrize("parent", ["", None, "0"*16])
def test_native_root_encoding_must_agree_in_both_copies(parent):
    req, items = fixture()
    batch, receipt = trace.project(req, RUN, items)
    result = detail(batch, receipt)
    root = result["spans"][0]
    root["parent_span_id"] = root["payload"]["parent_span_id"] = parent
    trace.verify(result, "space", "agent", batch, receipt)
