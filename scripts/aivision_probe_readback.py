"""Check matching AI Vision v0.6.1 Native Query and Langfuse v1 trace details.

At antgroup/ai-vision faf1080e, trace_query/signoz/provider.py exposes native
usage and span attributes. trace_query/langfuse/native.py exposes the same
backend's decoded metadata, classification and timings, but its legacy usage
turns unknown into zero. Never use the latter for token accounting.
"""

from __future__ import annotations

import json
import math
import re


class _Mismatch(ValueError):
    """Only fixed diagnostics may leave this module."""


def _require(condition, message):
    if not condition:
        raise _Mismatch(message)


def _no_content(record):
    _require(record["input"] is None and record["output"] is None, "unexpected trace content")


# Includes fields added by AI Vision's Langfuse OTLP normalizer and native
# detail reader. Review any additional stored attribute on upstream upgrades.
_ATTRIBUTES = {
    "aivision.normalization.sources", "aivision.otlp.scope.name",
    "aivision.otlp.scope.version", "aivision.otlp.sdk.language",
    "langfuse.trace.tags", "langfuse.observation.type", "langfuse.observation.level",
    "langfuse.observation.completion_start_time", "langfuse.observation.model.name",
    "langfuse.observation.metadata.stream_cancelled", "langfuse.observation.metadata.stream_complete",
    "langfuse.observation.usage_details", "gen_ai.operation.name", "gen_ai.system",
    "gen_ai.provider.name", "gen_ai.request.model", "gen_ai.response.model",
    "gen_ai.tool.call.name", "gen_ai.tool.name", "gen_ai.usage.input_tokens",
    "gen_ai.usage.output_tokens", "gen_ai.usage.total_tokens", "gen_ai.usage.cache_read.input_tokens",
    "gen_ai.usage.cache_creation.input_tokens", "gen_ai.usage.reasoning.output_tokens",
}
_STATUS_MESSAGES = ("", None, "CancelledError", "execution_error")


_RESOURCE_CONSTANTS = {
    "service.name": "decision-research-agent",
    "telemetry.sdk.language": "python",
    "agentic.collection.mode": "privacy",
}
_PLATFORM_RESOURCE_KEYS = {
    "aivision.agent.id", "aivision.agent.product", "aivision.ingest.key_id",
    "aivision.org.id", "aivision.space.id", "aivision.user.id", "ant.agent.product",
}


def _check_resources(span, payload):
    copies = [record[key] for record, key in (
        (span, "resource"), (span, "resource_attributes"), (payload, "resource_attributes"),
    ) if key in record]
    if not copies:
        return
    resource = copies[0]
    allowed = _RESOURCE_CONSTANTS.keys() | _PLATFORM_RESOURCE_KEYS | {"service.version"}
    _require(resource.keys() <= allowed and all(copy == resource for copy in copies),
             "unexpected or inconsistent resource attributes")
    _require(all(resource.get(k) == v for k, v in _RESOURCE_CONSTANTS.items())
             and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", resource["service.version"]),
             "invalid probe resource")


def _check_raw(record, expected, cancelled, kind):
    """Inspect original attributes, including duplicates inside the storage payload."""
    attrs = record["attributes"]
    _require(attrs.keys() <= _ATTRIBUTES | expected.keys(), "unexpected raw attribute")
    if cancelled:
        _require(not any(k.startswith("gen_ai.usage.") or k == "langfuse.observation.usage_details"
                         for k in attrs), "unexpected cancelled usage attribute")
    raw_kind = attrs.get("langfuse.observation.type", "").upper()
    if raw_kind in ("TOOL", "GENERATION") or kind in ("TOOL", "GENERATION"):
        _require(raw_kind == kind, "classification mismatch")
    for key in attrs.keys() & expected.keys():
        _require(json.loads(attrs[key]) == expected[key], "raw trace metadata mismatch")
    _require(record.get("events") in (None, []) and record.get("links") in (None, []),
             "unexpected events or links")
    _require(record.get("status_message") in _STATUS_MESSAGES
             and record.get("status", {}).get("message") in _STATUS_MESSAGES,
             "unexpected status message")
    _require(record.get("input") is None and record.get("output") is None, "unexpected span content")


def _check_observation(span, item, expected, cancelled, is_root):
    kind = item["type"]
    allow_cancel = cancelled and (is_root or kind == "GENERATION")
    _check_raw(span, expected, cancelled, kind)
    payload = span.get("payload") or {}
    if payload:
        if isinstance(payload, str):
            payload = json.loads(payload)
        _check_raw(payload, expected, cancelled, kind)
    _check_resources(span, payload)
    _no_content(item)
    _require(item["statusMessage"] is None, "unexpected observation status message")
    metadata = item["metadata"]
    if metadata != {}:
        _require(allow_cancel and set(metadata) == {"stream_complete", "stream_cancelled"}
                 and metadata["stream_cancelled"] is True and metadata["stream_complete"] is False,
                 "unexpected decoded metadata")


def _index(rows, key):
    indexed = {row[key]: row for row in rows}
    _require(len(rows) == len(indexed) and indexed, "missing or duplicate span")
    return indexed


def _tree(native, decoded, trace_id):
    _require(native["traceId"] == decoded["id"] == trace_id, "trace identity mismatch")
    spans = _index(native["spans"], "span_id")
    observations = _index(decoded["observations"], "id")
    meta = native["meta"]
    _require(meta["complete"] is True and meta["expectedSpanCount"] == len(spans)
             and spans.keys() == observations.keys(), "incomplete trace detail")
    semantics = native["semantics"]
    root = semantics["rootObservationId"]
    _require(semantics["rootSelectionReason"] == "root" and semantics["missingParentIds"] == []
             and observations[root]["name"] == "dra.research_segment", "invalid segment root")
    reachable = {root}
    for sid, span in spans.items():
        item = observations[sid]
        _require(re.fullmatch("[0-9a-f]{16}", sid) and sid != "0" * 16
                 and span["trace_id"] == item["traceId"] == trace_id
                 and span["name"] == item["name"], "span identity mismatch")
        parent = span["parent_span_id"]
        if parent in ("", "0" * 16):
            parent = None
        _require(parent == item["parentObservationId"] and (parent is None) == (sid == root),
                 "invalid parent or multiple roots")
        path = set()
        current = sid
        while current not in reachable:
            _require(current in observations and current not in path, "orphaned or cyclic span")
            path.add(current)
            current = observations[current]["parentObservationId"]
        reachable.update(path)
    return spans, observations, root


def _usage(usage, cancelled):
    counts = tuple(usage[field] for field in ("input", "output", "total"))
    if cancelled:
        _require(counts == (None, None, None) and usage["unknownReason"] == "usage_missing"
                 and usage["cost"]["total"] is None, "cancelled usage or cost was fabricated")
    else:
        _require(all(type(n) is int and n >= 0 for n in counts)
                 and counts[0] + counts[1] == counts[2] and usage["unknownReason"] is None,
                 "invalid token accounting")
    return counts


def _check_synthetic_tools(observations, tools, searches, case):
    if case == "cancel":
        _require(not tools, "unexpected tool after cancellation")
        return
    _require(sorted(tools.values()) == ["internet_search", "task", "write_file"], "missing synthetic tool")
    if case == "slow":
        _require(searches[0] >= 790, "missing injected search delay")
    # _tree already proved every parent chain terminates.
    sid = next(sid for sid, tool in tools.items() if tool == "internet_search")
    while sid and tools.get(sid) != "task":
        sid = observations[sid]["parentObservationId"]
    _require(sid, "search detached from task")


def _ms(seconds):
    _require(type(seconds) in (int, float) and math.isfinite(seconds * 1000)
             and seconds >= 0, "invalid timing")
    return round(seconds * 1000, 6)


def _generation(span, item, latency, case):
    attrs = span["attributes"]
    cancelled = case == "cancel"
    provider, model = ("deepseek", "deepseek-flash") if case == "public" else ("synthetic", "dra-probe")
    _require(attrs.get("gen_ai.provider.name", attrs.get("gen_ai.system")) == provider
             and attrs["langfuse.observation.model.name"] == item["model"] == model,
             "provider or model mismatch")
    ttft = _ms(item["timeToFirstToken"])
    _require(0 < ttft <= latency, "invalid generation TTFT")
    raw_usage = span["usage"]["raw"]
    _require(raw_usage.keys() <= _ATTRIBUTES and bool(raw_usage) != cancelled,
             "unexpected raw usage")
    counts = _usage(span["usage"], cancelled)
    if cancelled:
        _require(span["status"]["code"] == item["level"] == "ERROR" and item["metadata"],
                 "missing cancellation marker")
        _require(item["costDetails"] == {} and item["calculatedTotalCost"] is None,
                 "unexpected cancellation cost")
    elif case != "public":
        _require(counts == ((0, 0, 0) if case == "zero" else (3, 2, 5)),
                 "unexpected synthetic usage")
    return counts, ttft


def _validate(native, decoded, case, trace_id, run_id, segment_id):
    _require(case in ("normal", "slow", "cancel", "zero", "public"), "invalid probe case")
    _require(run_id and segment_id and re.fullmatch("[0-9a-f]{32}", trace_id)
             and trace_id != "0" * 32, "invalid probe identity")
    if "code" in native or "data" in native:
        _require(type(native["code"]) is int and native["code"] == 0, "query failed")
        native = native["data"]
    spans, observations, root = _tree(native, decoded, trace_id)
    semantics = native["semantics"]
    _no_content(semantics)
    _no_content(decoded)
    _require(native.get("input") is None and native.get("output") is None, "unexpected native IO")
    expected = dict(run_id=run_id, segment_id=segment_id, profile_id="generic", collection_mode="privacy")
    _require(decoded["metadata"] == expected, "decoded trace metadata mismatch")
    attrs = spans[root]["attributes"]
    expected = {"langfuse.trace.metadata." + k: v for k, v in expected.items()}
    _require(expected.keys() <= attrs.keys(), "missing raw trace metadata")
    _require(attrs["aivision.otlp.scope.name"] == "langfuse-sdk"
             and attrs["aivision.otlp.scope.version"] == "5.3.0"
             and attrs["aivision.otlp.sdk.language"] == "python", "missing Python SDK provenance")
    cancelled = case == "cancel"
    if cancelled:
        _require(decoded["totalCost"] is None, "unexpected cancellation cost")
    calls, latencies, ttfts, searches = [], [], [], []
    tools = {}
    errors = 0
    for sid, item in observations.items():
        span = spans[sid]
        kind = item["type"]
        _check_observation(span, item, expected, cancelled, sid == root)
        latency = _ms(item["latency"])
        duration = span["duration_nano"]
        _require(type(duration) is int and duration >= 0
                 and abs(duration - item["latency"] * 1_000_000_000) <= 1, "duration mismatch")
        status = span["status"]["code"]
        errors += status == "ERROR" or item["level"] == "ERROR"
        if kind == "TOOL":
            tools[sid] = item["name"]
            if item["name"] == "internet_search":
                searches.append(latency)
        if kind == "GENERATION":
            counts, ttft = _generation(span, item, latency, case)
            ttfts.append(ttft)
            latencies.append(latency)
            calls.append(counts)
    _require(calls and (cancelled or searches), "missing generation or search")
    if case != "public":
        _require(len(calls) == (1 if cancelled else 5), "unexpected synthetic call count")
        _check_synthetic_tools(observations, tools, searches, case)
        _require(cancelled or not errors, "unexpected synthetic error")
    totals = _usage(semantics["usage"], cancelled)
    if not cancelled:
        _require(totals == tuple(map(sum, zip(*calls))), "aggregate usage mismatch")
    coverage = semantics["coverage"]
    _require(all(type(coverage[key]) is int for key in (
        "billableCalls", "knownUsageCalls", "knownTokens", "knownCostCalls",
    )), "invalid usage coverage")
    _require(coverage["billableCalls"] == len(calls)
             and (not cancelled or coverage["knownCostCalls"] == 0)
             and coverage["knownUsageCalls"] == (0 if cancelled else len(calls))
             and coverage["knownTokens"] == (0 if cancelled else totals[2]), "usage coverage mismatch")
    return {
        "spans": len(spans), "generations": len(calls), "tools": len(tools), "errors": errors,
        "duration_ms": _ms(observations[root]["latency"]), "internet_search_ms": max(searches, default=None),
        "max_generation_ms": max(latencies), "max_ttft_ms": max(ttfts),
        "input_tokens": totals[0], "output_tokens": totals[1], "total_tokens": totals[2],
    }


def validate_trace(payload: dict, *, case: str, trace_id: str, run_id: str, segment_id: str,
                   decoded: dict) -> dict:
    """Return numeric diagnostics only. Rejections use fixed ValueError messages.

    payload is either aiv query trace get --format json or its OpenAPI envelope.
    decoded is the matching GET /api/public/traces/{trace_id} SDK view.
    """
    try:
        return _validate(payload, decoded, case, trace_id, run_id, segment_id)
    except _Mismatch:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, RecursionError):
        raise ValueError("incomplete or malformed trace detail") from None
