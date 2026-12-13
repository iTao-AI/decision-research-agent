"""Verify one isolated v0.6.1 AgentLens stuck-loop contrast Job.

The diagnostic runner owns authorization, native span/IO verification and
cleanup. There is deliberately no CLI or ordinary server entry point here.
Only projected identifiers, counters and closed labels leave this module.
"""

from uuid import UUID

if __package__:
    from . import aivision_privacy_job as jobs
else:
    import aivision_privacy_job as jobs


def _selection(receipt):
    trace = jobs._id(receipt.get("trace_id"))
    run = jobs._id(receipt.get("run_id"), r"run_[0-9a-f]{32}")
    segment = run + "_seg_000"
    case, mode = receipt.get("case"), receipt.get("collection_mode")
    jobs.require(trace != "0" * 32 and receipt.get("segment_id") == segment
                 and case in ("duplicate", "progressing")
                 and mode in ("privacy", "targeted-tool-io"), "invalid experiment selection")
    spans = receipt.get("search_span_ids")
    jobs.require(isinstance(spans, list) and len(spans) == 3, "expected three searches")
    ids = [jobs._id(sid, r"[0-9a-f]{16}") for sid in spans]
    jobs.require(len(set(ids)) == 3 and "0" * 16 not in ids, "invalid search span IDs")
    return dict(trace_id=trace, run_id=run, segment_id=segment, case=case,
                collection_mode=mode, search_span_ids=ids)


def _result(row, searches):
    jobs.require(row["execution"]["status"] == "succeeded" and row["target_type"] == "trace"
                 and len(row["metrics"]) == 1, "invalid diagnosis execution")
    metric = row["metrics"][0]
    verdict = row["verdict"]
    jobs.require(metric["name"] == "stuck_loop_health"
                 and metric["verdict"] == verdict in ("good", "bad"), "unexpected loop metric")
    # v0.6.1 common/stuck_loop measures one window of three or no hit.
    # The observed verdict chooses this shape, never the case or collection mode.
    located = searches if verdict == "bad" else []
    evidence = metric["evidence"]
    count = evidence.get("repeat_count")
    jobs.require(type(count) is int and count == len(located)
                 and evidence.get("progress") == "unknown", "inconsistent loop count or progress")
    finding = dict(type="tool_loop", category="连续重复调用", channel="tool_input")
    jobs.require(evidence.get("findings") == [
        dict(finding, source_span_id=sid, location_status="available") for sid in located
    ] and evidence.get("bad_spans") == [
        dict(span_id=sid, findings=[finding]) for sid in located
    ], "loop evidence does not match the ordered search spans")
    return dict(record_uuid=row["uuid"], metric=metric["name"], verdict=verdict,
                repeat_count=count, progress=evidence["progress"],
                finding_span_ids=[f["source_span_id"] for f in evidence["findings"]],
                bad_span_ids=[s["span_id"] for s in evidence["bad_spans"]])


def run(client, space, agent, receipt):
    """Submit one preverified trace to the saved builtin and cross-check its result."""
    UUID(space)
    UUID(agent)
    selected = _selection(receipt)
    trace = selected["trace_id"]
    job, rows = jobs._selected_records(client, space, agent, "stuck_loop", [trace],
                                       namespace="dra/loop-contrast/v1")
    return {**selected, **job, **_result(rows[trace], selected["search_span_ids"])}
