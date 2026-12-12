"""Run bounded, rule-only AgentLens Jobs on explicitly selected DRA privacy traces.

Use only synthetic ordinary Research receipts from the isolated local v0.6.1
installation. Put that release's trusted deploy/all-in-one directory (containing
sample_trace.py) on PYTHONPATH. Run from a clean environment, once per rule:

    python scripts/aivision_privacy_job.py --port PORT --config LOCAL_JSON \
        --rule total_latency RECEIPT_JSON [RECEIPT_JSON ...]
    python scripts/aivision_privacy_job.py --port PORT --config LOCAL_JSON \
        --rule tool_success RECEIPT_JSON [RECEIPT_JSON ...]

Use a disposable local account only. LOCAL_JSON is an owner-only regular file
(mode 0600) with email, password, space and project. Each receipt supplies
trace_id, run_id and segment_id. Redirect stdout to an ignored file. Replaying
the same selection recovers the same managed Job. Add --verify-task TASK_UUID
to read back an existing Task without submitting a Job. No project-wide Job, custom
diagnoser, Judge, model connection or IO-dependent rule is provisioned here.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time
from uuid import NAMESPACE_URL, UUID, uuid5


# Reuse only the pinned native v0.6.1 storage schema of the compatibility
# probe. Job execution, identities and tool semantics belong to this script.
if __package__:
    from . import aivision_probe_readback as schema
else:
    import aivision_probe_readback as schema


METRICS = {"total_latency": "latency_decomposition", "tool_success": "tool_success_rate"}
_METADATA = "langfuse.trace.metadata."
_RESOURCE_KEYS = schema._PLATFORM_RESOURCE_KEYS | schema._RESOURCE_CONSTANTS.keys() | {"service.version"}
_STATUS = {0: "UNSET", 1: "OK", 2: "ERROR"}


class Mismatch(ValueError):
    """Only fixed messages may leave the probe."""


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def _id(value, pattern=r"[a-f0-9]{32}"):
    require(isinstance(value, str) and re.fullmatch(pattern, value), "unexpected resource ID")
    return value


def _check_span(span, space, agent, expected):
    payload = span["payload"]
    resource = span["resource"]
    require(span["space_id"] == space and resource["aivision.agent.id"] == agent
            and resource["aivision.space.id"] == space
            and resource == span["resource_attributes"] == payload["resource_attributes"]
            and resource.keys() <= _RESOURCE_KEYS
            and schema._RESOURCE_CONSTANTS.items() <= resource.items(), "unexpected trace resource")
    require(all(span[k] == payload[k] for k in ("trace_id", "span_id", "parent_span_id", "name"))
            and type(payload["status_code"]) is int and payload["status_code"] in _STATUS
            and span["status"]["code"] == _STATUS[payload["status_code"]]
            and span["status"].get("message", "") == payload.get("status_message", "")
            in ("", "stream_cancelled", "execution_error", "tool_error"),
            "native and stored spans disagree")
    for row in (span, payload):
        attrs = row["attributes"]
        require(not any(k.startswith(("aivision.", "gen_ai.", "langfuse.")) for k in row)
                and attrs.keys() <= schema._ATTRIBUTES | expected.keys()
                and expected.items() <= attrs.items()
                and row.get("input") is None and row.get("output") is None
                and not row.get("events") and not row.get("links"), "unexpected span content")
    # The native projection adds empty trace tags not present on stored spans.
    def without_tags(row):
        values = row["attributes"].copy()
        require(values.pop("langfuse.trace.tags", []) == [], "unexpected trace tags")
        return values

    require(without_tags(span) == without_tags(payload), "native and stored attributes disagree")


def _native(detail, receipt, space, agent):
    """Use the explicit status branch of v0.6.1 labs_scan.tool_span_outcome."""
    spans, meta = detail["spans"], detail["meta"]
    tid = receipt["trace_id"]
    require(detail["traceId"] == tid and meta["complete"] is True
            and len(spans) == meta["expectedSpanCount"] > 0, "incomplete native trace")
    roots = [s for s in spans if s["parent_span_id"] in ("", None, "0" * 16)]
    require(len(roots) == 1 and roots[0]["name"] == "dra.research_segment", "invalid segment root")
    root = roots[0]
    require(type(root["duration_nano"]) is int and root["duration_nano"] >= 0,
            "invalid root duration")
    ids = {_id(s["span_id"], r"[0-9a-f]{16}") for s in spans}
    require(len(ids) == len(spans) and "0" * 16 not in ids, "duplicate or invalid span")
    semantics = detail["semantics"]
    require(semantics["rootObservationId"] == root["span_id"]
            and semantics["input"] is None and semantics["output"] is None, "invalid root semantics")
    parents = {s["span_id"]: s["parent_span_id"] for s in spans}
    connected = {root["span_id"]}
    for sid in ids:
        path = set()
        while sid not in connected:
            require(sid in parents and sid not in path, "orphan or cycle")
            path.add(sid)
            sid = parents[sid]
        connected.update(path)
    expected = {k: receipt[k] for k in ("run_id", "segment_id")}
    expected.update(profile_id="generic", collection_mode="privacy")
    expected = {_METADATA + k: json.dumps(v) for k, v in expected.items()}
    tools = {}
    for span in spans:
        attrs = span["attributes"]
        require(span["trace_id"] == tid, "unrelated span")
        _check_span(span, space, agent, expected)
        if attrs.get("langfuse.observation.type") != "tool":
            continue
        code = span["status"]["code"]
        if code == "ERROR" or attrs.get("langfuse.observation.level") == "ERROR":
            outcome = "failure"
        elif code == "OK":
            outcome = "success"
        else:
            outcome = "unknown"
        tools[span["span_id"]] = outcome
    counts = {k: list(tools.values()).count(k) for k in ("success", "failure", "unknown")}
    return dict(trace_id=tid, root_span_id=root["span_id"], native_ms=root["duration_nano"] / 1e6,
                native_counts=counts, tool_spans=tools)


def _rule(options, executor):
    matches = [item for item in options["diagnosers"] if item["executor"] == executor
               and item["type"] == "builtin" and item["mode"] == "rule"
               and item["selectable"] is True and item["is_specialist"] is False
               and item["version"] == "3.0.0"]
    require(options["can_execute"] is True and len(matches) == 1, "missing or ambiguous builtin")
    return _id(matches[0]["uuid"], r"dg-[a-z0-9]{8}")


def _record(row, executor, native):
    require(row["execution"]["status"] == "succeeded" and row["target_type"] == "trace"
            and len(row["metrics"]) == 1, "invalid diagnosis execution")
    metric = row["metrics"][0]
    require(metric["name"] == METRICS[executor]
            and metric["verdict"] == row["verdict"] in ("good", "bad"), "unexpected metric")
    result = dict(record_uuid=row["uuid"], verdict=row["verdict"], **native)
    evidence = metric["evidence"]
    if executor == "total_latency":
        ms = evidence["total_latency_ms"]
        require(type(ms) in (int, float) and ms >= 0 and math.isfinite(ms)
                and abs(ms - native["native_ms"]) <= 1, "latency disagrees with native root")
        return dict(result, total_latency_ms=ms)
    counts = evidence["counts"]
    require(counts == native["native_counts"] and all(type(n) is int for n in counts.values()),
            "tool counts disagree with native spans")
    failures = sorted(k for k, v in native["tool_spans"].items() if v == "failure")
    require(sorted(f["source_span_id"] for f in evidence["findings"]
                   if f["type"] == "tool_failure") == failures, "mislocated failure")
    # Omitted arguments cannot support an execution-identity comparison.
    return dict(result, counts=counts, failed_span_ids=failures, recovery="unknown")


def _submit(client, path, params, request_id, rule, selected, deadline):
    body = dict(request_id=request_id, diagnoser_uuid=rule, trace_ids=selected)
    while True:
        ticket = client.api(path + "runs", params=params, body=body)
        require(ticket["request_id"] == request_id, "unexpected request receipt")
        if ticket["state"] == "accepted":
            break
        require(ticket["state"] == "provisioning" and time.monotonic() < deadline,
                "job provisioning incomplete")
        time.sleep(2)
    return _id(ticket["job_uuid"]), _id(ticket["task_uuid"])


def run(client, space, agent, executor, receipts, *, verify_task=None):
    require(executor in METRICS and 1 <= len(receipts) <= 10, "invalid rule or selection")
    UUID(space)
    UUID(agent)
    params = {"agent_uuid": agent}
    base = f"/spaces/{space}"
    traces = {_id(r["trace_id"]): r for r in receipts}
    require(len(traces) == len(receipts), "duplicate trace ID")
    native = {}
    for tid, receipt in traces.items():
        detail = client.api(f"{base}/signoz/trace/{tid}/detail",
                            params=dict(params, agent_product="langfuse", detail="1"))
        native[tid] = _native(detail, receipt, space, agent)
    # The builtin skips traces without any known outcome. Retain their exact
    # native counts separately and never invent a DiagnosisRecord for a skip.
    selected = sorted(t for t, n in native.items() if executor == "total_latency"
                      or n["native_counts"]["success"] or n["native_counts"]["failure"])
    require(selected, "no applicable traces for this rule")
    job, rows = _selected_records(client, space, agent, executor, selected,
                                  namespace="dra/privacy/v1", verify_task=verify_task)
    return dict(**job, records=[_record(rows[t], executor, native[t]) for t in selected],
                native_only=[n for t, n in native.items() if t not in selected])


def _selected_records(client, space, agent, executor, selected, *, namespace, verify_task=None):
    """Match a fixed selection to its managed Job. Callers project rule-specific evidence."""
    path = f"/spaces/{space}/diagnose/"
    params = {"agent_uuid": agent}
    rule = _rule(client.api(path + "runs/options", params=params), executor)
    identity = "/".join([namespace, space, agent, executor, rule, *selected])
    request_id = str(uuid5(NAMESPACE_URL, identity))
    deadline = time.monotonic() + 120
    if verify_task is None:
        job, task = _submit(client, path, params, request_id, rule, selected, deadline)
    else:
        job, task = None, _id(verify_task)
    while True:
        state = client.api(path + "tasks/" + task, params=params)
        if job is None:
            job = _id(state["job_uuid"])
        quick = state["quick_run"]
        require(state["uuid"] == task and state["job_uuid"] == job
                and quick["request_id"] == request_id and quick["agent_uuid"] == agent
                and quick["trace_ids"] == selected, "unexpected task scope")
        if state["status"] == "succeeded":
            break
        require(state["status"] in ("pending", "dispatched", "running")
                and time.monotonic() < deadline, "task did not succeed")
        time.sleep(2)
    require(set(state["diagnoser_definitions"]) == {rule}, "unexpected task definitions")
    definition = state["diagnoser_definitions"][rule]
    require(definition["uuid"] == rule and definition["key"] == executor
            and definition["version"] == "3.0.0" and definition["score_role"] == "signal"
            and definition["digest"], "unexpected frozen rule")
    require(state["judge_request_summary_state"] == "available"
            and type(state["judge_request_summary"]["reserved_slots"]) is int
            and state["judge_request_summary"]["reserved_slots"] == 0, "unexpected Judge usage")
    source = state["stats"]["source"]
    require(state["stats"]["source_complete"] is True and source["total"] == len(selected)
            and source["invalid"] == source["projection_failed"] == 0, "incomplete source scan")
    # The v0.6.1 AIO can report success before its records are queryable.
    # Poll only the same task's index. Do not resubmit a completed Job.
    deadline = time.monotonic() + 30
    while True:
        listing = client.api(path + "records", params=dict(params, job_uuid=job, task_uuid=task))
        if listing["total"] == len(listing["items"]) == len(selected):
            break
        require(0 <= len(listing["items"]) <= listing["total"] <= len(selected)
                and time.monotonic() < deadline, "incomplete records")
        time.sleep(1)
    records = {}
    for item in listing["items"]:
        rid = _id(item["uuid"], r"r-[0-9a-f]{16}")
        row = client.api(path + "records/" + rid, params=params)
        tid = row["target_id"]
        require(row["space_uuid"] == space and row["definition_source"] == "task_snapshot"
                and row["diagnoser_definition"] == definition
                and row["uuid"] == rid and row["job_uuid"] == job and row["task_uuid"] == task
                and row["diagnoser_uuid"] == rule and tid in selected and tid not in records,
                "unexpected record scope")
        records[tid] = row
    return dict(rule="common/" + executor, request_id=request_id, diagnoser_uuid=rule,
                job_uuid=job, task_uuid=task, task_status=state["status"], judge_reserved_slots=0), records


def _read_config(path):
    def private_open(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    with open(path, encoding="utf-8", opener=private_open) as source:
        info = os.fstat(source.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not (info.st_mode & 0o077), "use an owner-only local account file")
        return json.load(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--verify-task", help="read back this Task without submitting a Job")
    parser.add_argument("--rule", choices=METRICS, required=True)
    parser.add_argument("receipts", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        # Official v0.6.1 loopback-only cookie/CSRF client, with proxies and
        # redirects disabled. No AI Vision SDK or platform import at collection.
        from sample_trace import Platform

        config = _read_config(args.config)
        receipts = [json.loads(p.read_text()) for p in args.receipts]
        require(1 <= args.port <= 65535, "invalid loopback port")
        client = Platform(args.port)
        client.login(config["email"], config["password"])
        result = run(client, config["space"], config["project"], args.rule, receipts,
                     verify_task=args.verify_task)
    except Mismatch as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit("Check local v0.6.1 client, account, synthetic receipts and Job API.")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
