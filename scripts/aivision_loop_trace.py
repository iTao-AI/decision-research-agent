"""In-memory projection and readback for one authorized, fixed synthetic graph."""
from __future__ import annotations

import atexit
import json
import os
from uuid import uuid4

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from agent import aivision_sanitizer as privacy
from scripts.aivision_loop_fixture import _CASES, run_case
from scripts.aivision_privacy_job import require
from scripts.aivision_probe_readback import _PLATFORM_RESOURCE_KEYS

_OBS = "langfuse.observation."
_MODE = "langfuse.trace.metadata.collection_mode"
_INPUT, _OUTPUT = _OBS + "input", _OBS + "output"
_ARGS, _RESULT = "gen_ai.tool.call.arguments", "gen_ai.tool.call.result"


def _search(raw, query, index):
    # Reconstruct the only permitted values, never truncate or forward a
    # provider response. A changed SDK envelope invalidates the entire run.
    inp, out = raw.get(_INPUT), raw.get(_OUTPUT)
    require(type(inp) is str and len(inp) < 128 and type(out) is str and len(out) < 512,
            "unexpected search size")
    expected = {"query": query}
    require(json.loads(inp, object_pairs_hook=privacy._unique_object) == expected
            and json.loads(out, object_pairs_hook=privacy._unique_object) == {
                "content": "one match", "additional_kwargs": {}, "response_metadata": {},
                "type": "tool", "name": "internet_search", "id": None,
                "tool_call_id": f"search-{index}", "artifact": None, "status": "success",
            }, "unexpected search content")
    return {_INPUT: json.dumps(expected, separators=(",", ":")), _OUTPUT: "one match"}


def project(request, run_id, items):
    """Seal a complete trace before any span goes to the transport."""
    case, mode = request["case"], request["collection_mode"]
    require(case in _CASES and mode in ("privacy", "targeted-tool-io")
            and 5 <= len(items) <= 128, "invalid graph")
    ordered = sorted((s for s in items if s.name == "internet_search"), key=lambda s: s.start_time)
    require(len(ordered) == 3 and all(a.end_time <= b.start_time and a.start_time < b.start_time
                                      for a, b in zip(ordered, ordered[1:])), "invalid search order")
    searches = {s.context.span_id: i for i, s in enumerate(ordered)}
    trace = ordered[0].context.trace_id
    parents, batch, tools = {}, [], []
    for source in items:
        raw = source.attributes
        require(privacy._safe_run_id(raw) == run_id and source.context.trace_id == trace
                and raw.get("langfuse.trace.metadata.profile_id") == '"generic"', "foreign span")
        span = privacy._project(source, raw, run_id)
        sid = span.context.span_id
        require(sid not in parents and span.status.status_code != StatusCode.ERROR, "invalid span")
        parents[sid] = span.parent.span_id if span.parent else None
        attrs = dict(span.attributes)
        if attrs.get(_OBS + "type") == "tool":
            tools.append(span.name)
        resource = span.resource
        if mode == "targeted-tool-io":
            resource = Resource({**resource.attributes, "agentic.collection.mode": mode})
            attrs[_MODE] = json.dumps(mode)
            if sid in searches:
                index = searches[sid]
                attrs.update(_search(raw, _CASES[case][index], index))
        batch.append(ReadableSpan(
            span.name, context=span.context, parent=span.parent, resource=resource,
            instrumentation_scope=span.instrumentation_scope, start_time=span.start_time,
            end_time=span.end_time, status=span.status, attributes=attrs,
        ))
    require(sorted(tools) == ["internet_search"] * 3 + ["task"]
            and list(parents.values()).count(None) == 1, "invalid graph shape")
    for sid in parents:
        visited = set()
        while sid is not None:
            require(sid in parents and sid not in visited, "disconnected trace")
            visited.add(sid)
            sid = parents[sid]
    return batch, dict(run_id=run_id, segment_id=run_id + "_seg_000", trace_id=f"{trace:032x}",
                       case=case, collection_mode=mode,
                       search_span_ids=[f"{sid:016x}" for sid in searches])


async def collect(request, workspace, agent, key, origin):
    """No SDK transport. A single short-lived process owns this provider."""
    from langfuse import Langfuse
    from langfuse._client.resource_manager import LangfuseResourceManager
    from opentelemetry import context
    from agent.aivision_tracing import research_segment
    from types import SimpleNamespace

    require(not LangfuseResourceManager._instances, "existing SDK client")
    os.environ["LANGFUSE_MEDIA_UPLOAD_ENABLED"] = "false"
    provider = TracerProvider(shutdown_on_exit=False, resource=Resource({}))
    memory = InMemorySpanExporter()
    client = Langfuse(public_key=agent, secret_key=key, base_url=origin,
                      tracer_provider=provider, span_exporter=memory,
                      should_export_span=lambda s: True, sample_rate=1.0, timeout=5)
    atexit.unregister(client._resources.shutdown)
    runtime = SimpleNamespace(client=client, config=SimpleNamespace(public_key=agent), accepting=True)
    run = "run_" + uuid4().hex
    ids = dict(run_id=run, segment_id=run + "_seg_000")
    token = context.attach(context.Context())
    try:
        with research_segment(runtime=runtime, **ids, profile_id="generic") as segment:
            require(segment is not None, "missing tracing session")
            await run_case(request["case"], segment.callback, workspace, **ids)
        require(provider.force_flush(timeout_millis=5000), "incomplete synthetic trace")
        return project(request, run, memory.get_finished_spans())
    finally:
        context.detach(token)
        client.shutdown()
        provider.shutdown()
        memory.clear()


def verify(detail, space, agent, batch, receipt):
    """Match every emitted ID and both copies of the stored tool arguments."""
    tid = receipt["trace_id"]
    expected = {f"{s.context.span_id:016x}": s for s in batch}
    root = next(sid for sid, s in expected.items() if not s.parent)
    sem = detail["semantics"]
    require(detail["traceId"] == tid and detail["meta"]["complete"] is True
            and detail.get("input") is None and detail.get("output") is None
            and detail["meta"]["expectedSpanCount"] == len(detail["spans"]) == len(expected)
            and sem["rootObservationId"] == root and sem["input"] is sem["output"] is None,
            "unexpected trace summary")
    for row in detail["spans"]:
        sid = row["span_id"]
        require(sid in expected, "foreign or duplicate span")
        sent = expected.pop(sid)
        code = sent.status.status_code
        parent = f"{sent.parent.span_id:016x}" if sent.parent else ""
        payload = row["payload"]
        stored_parent = row["parent_span_id"]
        require(stored_parent == payload["parent_span_id"]
                and (stored_parent == parent if sent.parent else stored_parent in ("", None, "0"*16)),
                "unexpected parent")
        resource = row["resource"]
        require(row["space_id"] == space and resource["aivision.agent.id"] == agent
                and resource["aivision.space.id"] == space
                and resource == row["resource_attributes"] == payload["resource_attributes"]
                and sent.resource.attributes.items() <= resource.items()
                and resource.keys() <= sent.resource.attributes.keys() | _PLATFORM_RESOURCE_KEYS
                and row["status"]["code"] == code.name and type(payload["status_code"]) is int
                and payload["status_code"] == code.value
                and not row["status"].get("message") and not payload.get("status_message"),
                "unexpected resource or status")
        attrs = dict(sent.attributes)
        sources = {}
        if _INPUT in attrs:
            attrs.update({_ARGS: attrs[_INPUT], _RESULT: attrs[_OUTPUT]})
            sources.update({_ARGS: _INPUT, _RESULT: _OUTPUT})
        if attrs.get(_OBS+"type") == "tool":
            attrs.update({"gen_ai.tool.name": sent.name, "gen_ai.tool.call.name": sent.name})
            sources.update({"gen_ai.tool.name": "span.name", "gen_ai.tool.call.name": "span.name"})
        for stored in (row, payload):
            require(stored["trace_id"] == tid and stored["span_id"] == sid
                    and stored["name"] == sent.name
                    and not stored.get("events") and not stored.get("links")
                    and stored.get("input") is None and stored.get("output") is None
                    and not any(k.startswith(("aivision.", "gen_ai.", "langfuse.", "attributes.",
                                              "resource.attributes.")) for k in stored),
                    "unexpected native identity or content")
            values = stored["attributes"].copy()
            require(values.pop("langfuse.trace.tags", []) == [], "unexpected tags")
            for key, value in (("aivision.otlp.scope.name", "langfuse-sdk"),
                               ("aivision.otlp.scope.version", "5.3.0"),
                               ("aivision.otlp.sdk.language", "python")):
                require(values.pop(key, None) == value, "unexpected SDK origin")
            require(not sources or "aivision.normalization.sources" in values, "missing provenance")
            if "aivision.normalization.sources" in values:
                origin = json.loads(values.pop("aivision.normalization.sources"),
                                    object_pairs_hook=privacy._unique_object)
                require(origin == sources, "unexpected normalization")
            require(values == attrs, "unexpected native attributes")
