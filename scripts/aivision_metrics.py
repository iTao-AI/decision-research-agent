"""Read privacy-only DRA metrics from the isolated AI Vision v0.6.1 AIO.

python scripts/aivision_metrics.py --aiv PATH --port PORT TRACE_ID [TRACE_ID ...]
Set AIVISION_AGENT_UUID, AIVISION_SPACE_ID and AIVISION_SPACE_KEY. No SDK required.
Each ID has a separate complete metrics window, checked against trace get.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

# Reuse the v0.6.1 native storage allowlist, including normalizer-added keys.
if __package__:
    from .aivision_probe_readback import _ATTRIBUTES, _PLATFORM_RESOURCE_KEYS, _RESOURCE_CONSTANTS
else:
    from aivision_probe_readback import _ATTRIBUTES, _PLATFORM_RESOURCE_KEYS, _RESOURCE_CONSTANTS

ALLOWED = _ATTRIBUTES | {
    "langfuse.trace.metadata." + key
    for key in ("run_id", "segment_id", "profile_id", "collection_mode")
}


def require(condition):
    if not condition:
        raise ValueError("inconsistent native query evidence")


def check_id(trace_id):
    require(re.fullmatch("[0-9a-f]{32}", trace_id) and trace_id != "0" * 32)


def filters(trace_id):
    return [{"field": "trace_id", "op": "in", "value": [trace_id]}]


def count(value):
    require(type(value) is int and value >= 0)
    return value


def amount(value):
    if value is not None:
        require(isinstance(value, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value))
    return value


def outcome(span):
    """v0.6.1 views/labs_scan.py tool_span_outcome, with IO rejected upstream."""
    code = str(span["status"].get("code", "")).upper()
    level = span["attributes"].get("langfuse.observation.level")
    if code in {"2", "ERROR", "STATUS_CODE_ERROR"} or level == "ERROR":
        return "failure"
    return "success" if code in {"1", "OK", "STATUS_CODE_OK"} else "unknown"


def check_scope(record, project, space):
    require(record.get("agent_uuid", project) == project)
    require(record.get("space_id", space) == space)


def validate_spans(trace_id, project, detail, space=None):
    check_id(trace_id)
    require(detail["traceId"] == trace_id and detail["meta"]["complete"] is True)
    spans = detail["spans"]
    require(spans and len(spans) == count(detail["meta"]["expectedSpanCount"]))
    for field in ("input", "output"):
        require(detail["semantics"].get(field) is None)
    seen = set()
    if space is None:
        space = spans[0].get("space_id", spans[0]["resource_attributes"].get("aivision.space.id"))
    check_scope(detail, project, space)
    check_scope(detail["meta"], project, space)
    for span in spans:
        require(span["trace_id"] == trace_id and span["span_id"] not in seen)
        seen.add(span["span_id"])
        resource = span["resource_attributes"]
        require(resource.keys() <= _PLATFORM_RESOURCE_KEYS | _RESOURCE_CONSTANTS.keys() | {"service.version"})
        require(resource["aivision.agent.id"] == project)
        require(resource["agentic.collection.mode"] == "privacy")
        payload = span.get("payload", {})
        if "status_code" in payload:
            stored = payload["status_code"]
            require(type(stored) is int and stored in (0, 1, 2))
            require(span["status"]["code"] == ("UNSET", "OK", "ERROR")[stored])
        for layer in (span, payload):
            require(layer.get("trace_id", trace_id) == trace_id)
            require(layer.get("span_id", span["span_id"]) == span["span_id"])
            check_scope(layer, project, space)
            for field in ("resource", "resource_attributes"):
                require(layer.get(field, resource) == resource)
            attrs = layer.get("attributes", {})
            require(attrs.keys() <= ALLOWED)
            require(attrs.get("langfuse.trace.metadata.collection_mode") == '"privacy"')
            require(layer.get("events") in (None, []) and layer.get("links") in (None, []))
        require(resource.get("aivision.space.id", space) == space)
        require(payload.get("resource_attributes") == resource)
        require({k: v for k, v in span["attributes"].items() if k != "langfuse.trace.tags"} ==
                {k: v for k, v in payload["attributes"].items() if k != "langfuse.trace.tags"})
    return spans, space


def summarize(trace_id, project, detail, metrics, space=None):
    spans, space = validate_spans(trace_id, project, detail, space)
    meta = metrics["meta"]
    check_scope(metrics, project, space)
    check_scope(meta, project, space)
    require(meta["complete"] is True and meta["filters"] == filters(trace_id))
    require(meta["agent_uuid"] == project and meta["agent_product"] == "langfuse")
    require(count(metrics["traceCount"]) == 1 and count(metrics["spanCount"]) == len(spans))
    tools = dict(success=0, failure=0, unknown=0)
    generations = embeddings = 0
    for span in spans:
        kind = span["attributes"]["langfuse.observation.type"]
        if kind == "tool":
            tools[outcome(span)] += 1
        elif kind == "generation":
            generations += 1
        elif kind == "embedding":
            embeddings += 1
    require(sum(tools.values()) == count(metrics["toolCount"]))
    require(generations == count(metrics["generationCount"]))

    # Type-sensitive agreement: in Python False == 0, unlike JSON.
    for key in ("usage", "reportedUsage", "coverage", "costCoverage"):
        require(json.dumps(metrics[key], sort_keys=True, allow_nan=False) ==
                json.dumps(detail["semantics"][key], sort_keys=True, allow_nan=False))

    coverage = {k: count(metrics["coverage"][k]) for k in
                ("knownTokens", "knownUsageCalls", "knownCostCalls", "billableCalls")}
    calls = coverage["billableCalls"]
    known = coverage["knownUsageCalls"]
    require(calls == generations + embeddings and known <= calls)
    native = metrics["usage"]
    usage = {k: None if native[k] is None else count(native[k])
             for k in ("input", "output", "total")}
    reason = native["unknownReason"]
    require(reason in (None, "usage_missing", "ambiguous_nested_generations"))
    ambiguous = reason == "ambiguous_nested_generations"
    reports = metrics["reportedUsage"]
    for key, value in usage.items():
        report = reports[key]
        measured = count(report["reportedCalls"])
        require(measured <= calls)
        subtotal = count(report["value"]) if measured else None
        require(report["value"] == subtotal)
        require(value == (subtotal if measured == calls and not ambiguous else None))
        if key == "total":
            require(measured == known and coverage["knownTokens"] == (subtotal or 0))
    if all(reports[k]["reportedCalls"] == calls for k in usage) and calls:
        require(reports["input"]["value"] + reports["output"]["value"] == reports["total"]["value"])
    require((usage["total"] is None) == (reason is not None))
    usage["unknownReason"] = reason

    cost = native["cost"]
    sources = metrics["costCoverage"]
    require(native["costCoverage"] == sources)
    require(cost["source"] == "aggregate_unique_calls")
    require(cost["currency"] == sources["currency"] == "USD")
    costs = {k: count(sources[k]) for k in
             ("manualCalls", "aliasCalls", "catalogCalls", "reportedCalls",
              "referenceCalls", "unknownCalls")}
    priced = coverage["knownCostCalls"]
    require(count(sources["billableCalls"]) == calls and count(sources["knownCostCalls"]) == priced)
    require(priced + costs["unknownCalls"] == calls and sum(costs.values()) == calls)
    require(costs["reportedCalls"] == 0 and priced <= known)
    require(sources["additive"] is (not ambiguous))
    costs["knownSubtotal"] = amount(sources["knownSubtotal"])
    require((costs["knownSubtotal"] is not None) == (priced > 0 and not ambiguous))
    total = amount(cost["total"])
    require((total is not None) == (0 < priced == calls and not ambiguous))
    if total is not None:
        require(total == costs["knownSubtotal"])
    return {
        "trace_id": trace_id, "usage": usage, "coverage": coverage,
        "cost": dict(total=total, source="aggregate_unique_calls", currency="USD"),
        "costCoverage": costs, "tools": tools,
        "tavilyCost": "not_observed", "recovery": "unknown",
    }


def query(trace_id, config, home, aiv, port):
    require(type(port) is int and 1 <= port <= 65535)
    check_id(trace_id)
    project = config["project"]
    env = dict(HOME=str(home), AIVISION_ENDPOINT=f"http://127.0.0.1:{port}", AIVISION_SPACE_ID=config["space"],
               AIVISION_SPACE_KEY=config["key"], AIVISION_AGENT_PRODUCT="langfuse")

    def read(*args):
        result = subprocess.run(
            [str(aiv), "query", "trace", *args, "--format", "json"],
            env=env, capture_output=True, timeout=20,
        )
        require(result.returncode == 0)
        return json.loads(result.stdout)

    detail = read("get", trace_id, "--limit", "0", "--param", "sourceSystem=signoz",
                  "--param", "agent_uuid=" + project)
    spans, _ = validate_spans(trace_id, project, detail, config["space"])
    starts = [int(datetime.fromisoformat(s["start_time_unix_nano"].replace("Z", "+00:00"))
                  .timestamp() * 1000) for s in spans]
    metrics = read("metrics", "--agent-uuid", project, "--since", str(min(starts) - 1000),
                   "--until", str(max(starts) + 1000), "--filter", json.dumps(filters(trace_id)))
    return summarize(trace_id, project, detail, metrics, config["space"])


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main(argv):
    try:
        parser = Parser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--aiv", type=Path, required=True, help="verified local CLI")
        parser.add_argument("--port", type=int, required=True, help="127.0.0.1 AIO port")
        parser.add_argument("ids", nargs="+", metavar="TRACE_ID")
        args = parser.parse_args(argv)
        ids = args.ids
        require(ids and len(set(ids)) == len(ids))
        for trace_id in ids:
            check_id(trace_id)
        aiv = args.aiv.resolve(strict=True)
        require(aiv.is_file() and os.access(aiv, os.X_OK))
        config = dict(project=os.environ["AIVISION_AGENT_UUID"],
                      space=os.environ["AIVISION_SPACE_ID"], key=os.environ["AIVISION_SPACE_KEY"])
        require(all(config.values()))
        with tempfile.TemporaryDirectory() as home:
            rows = [query(trace_id, config, home, aiv, args.port) for trace_id in ids]
    except Exception:
        print("Privacy metrics unavailable or inconsistent. Supply unique trace IDs.", file=sys.stderr)
        return 1
    print(json.dumps(rows, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
