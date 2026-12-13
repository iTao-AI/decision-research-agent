"""Wire-independent contract examples for the v0.6.1 selected-Trace Job runner."""

import copy
import json

import pytest

from scripts import aivision_privacy_job as job


TRACE = "a" * 32
ROOT, OK, BAD, UNSET = (f"{i:016x}" for i in range(1, 5))
RECEIPT = dict(trace_id=TRACE, run_id="run_" + "b" * 32, segment_id="run_" + "b" * 32 + "_seg_000")
AGENT = "c" * 32
SPACE = "d" * 32
RULE = "dg-12345678"
JOB, TASK = "e" * 32, "f" * 32
RECORD = "r-" + "1" * 16


def detail():
    meta = {k: RECEIPT[k] for k in ("run_id", "segment_id")}
    meta.update(profile_id="generic", collection_mode="privacy")
    spans = []
    for sid, status in [(ROOT, "UNSET"), (OK, "OK"), (BAD, "ERROR"), (UNSET, "UNSET")]:
        attrs = {"langfuse.trace.metadata." + k: json.dumps(v) for k, v in meta.items()}
        attrs["langfuse.observation.type"] = "span" if sid == ROOT else "tool"
        spans.append(dict(
            trace_id=TRACE, span_id=sid, parent_span_id="" if sid == ROOT else ROOT,
            name="dra.research_segment" if sid == ROOT else "internet_search",
            resource={"aivision.agent.id": AGENT, "aivision.space.id": SPACE,
                      "agentic.collection.mode": "privacy", "service.name": "decision-research-agent",
                      "telemetry.sdk.language": "python"}, space_id=SPACE,
            status={"code": status}, duration_nano=125000000, attributes=attrs,
        ))
        span = spans[-1]
        span["resource_attributes"] = span["resource"].copy()
        payload = copy.deepcopy(span)
        payload.pop("resource")
        payload.pop("status")
        payload["status_code"] = {"ERROR": 2, "OK": 1, "UNSET": 0}[status]
        span["payload"] = payload
    return dict(traceId=TRACE, spans=spans, meta=dict(complete=True, expectedSpanCount=4),
                semantics=dict(rootObservationId=ROOT, input=None, output=None))


class Platform:
    """Exercise receipt and result validation without an installation or SDK."""

    def __init__(self, executor="total_latency"):
        self.submissions = []
        self.detail = detail()
        self.option = dict(uuid=RULE, type="builtin", mode="rule", executor=executor,
                           is_specialist=False, selectable=True, version="3.0.0")
        definition = dict(uuid=RULE, key=executor, version="3.0.0", score_role="signal",
                          digest="1" * 64)
        self.task = dict(
            uuid=TASK, job_uuid=JOB, status="succeeded",
            quick_run=dict(agent_uuid=AGENT, trace_ids=[TRACE]),
            judge_request_summary_state="available", judge_request_summary={"reserved_slots": 0},
            diagnoser_definitions={RULE: definition},
            stats=dict(source_complete=True, source=dict(total=1, invalid=0, projection_failed=0)),
        )
        latency = executor == "total_latency"
        evidence = {"total_latency_ms": 125} if latency else {
            "findings": [{"type": "tool_failure", "source_span_id": BAD,
                          "recovery": "matching_success_observed"}],
            "counts": {"success": 1, "failure": 1, "unknown": 1},
        }
        verdict = "good" if latency else "bad"
        metric = dict(name="latency_decomposition" if latency else "tool_success_rate",
                      verdict=verdict, evidence=evidence)
        self.record = dict(
            uuid=RECORD, job_uuid=JOB, task_uuid=TASK, diagnoser_uuid=RULE, target_type="trace",
            space_uuid=SPACE, definition_source="task_snapshot", diagnoser_definition=definition.copy(),
            target_id=TRACE, metrics=[metric], verdict=verdict, execution={"status": "succeeded"},
            summary="private", trace_snapshot={"input": "private"},
        )

    def api(self, path, *, params=None, body=None):
        if path == f"/spaces/{SPACE}/signoz/trace/{TRACE}/detail":
            assert params["agent_uuid"] == AGENT
            return self.detail
        base = f"/spaces/{SPACE}/diagnose/"
        if path == base + "runs/options":
            return {"can_execute": True, "diagnosers": [self.option]}
        if path == base + "runs":
            self.submissions.append(body)
            assert params == {"agent_uuid": AGENT}
            self.task["quick_run"]["request_id"] = body["request_id"]
            return dict(state="accepted", request_id=body["request_id"], job_uuid=JOB,
                        task_uuid=TASK, dataset_uuid="0" * 32)
        if path == base + "tasks/" + TASK:
            return self.task
        if path == base + "records":
            assert params["job_uuid"] == JOB and params["task_uuid"] == TASK
            return {"items": [{"uuid": RECORD}], "total": 1}
        if path == base + "records/" + RECORD:
            return self.record
        raise AssertionError(path)


def run(client, executor="total_latency"):
    return job.run(client, SPACE, AGENT, executor, [RECEIPT])


def test_exact_selection_replay_and_readback():
    client = Platform()
    result = run(client)
    assert run(client) == result
    first, replay = client.submissions
    assert first == replay
    assert first == dict(request_id=result["request_id"], trace_ids=[TRACE], diagnoser_uuid=RULE)
    assert result["job_uuid"] == JOB and result["task_uuid"] == TASK
    assert result["records"][0]["total_latency_ms"] == 125
    assert result["records"][0]["root_span_id"] == ROOT
    assert "private" not in json.dumps(result)


def test_no_retry_claim_even_when_agentlens_matches_without_arguments():
    client = Platform("tool_success")
    result = run(client, "tool_success")
    item = result["records"][0]
    assert item["counts"] == {"success": 1, "failure": 1, "unknown": 1}
    assert item["failed_span_ids"] == [BAD] and item["recovery"] == "unknown"
    assert "matching_success_observed" not in json.dumps(result)


@pytest.mark.parametrize("change", [
    {"type": "custom"}, {"mode": "llm"}, {"is_specialist": True},
    {"selectable": False}, {"executor": "stuck_loop"},
])
def test_no_submission_for_unsafe_option(change):
    client = Platform()
    client.option.update(change)
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


@pytest.mark.parametrize("executor", ["stuck_loop", "answer_grounding", "common/stuck_loop"])
def test_no_generic_rule_escape(executor):
    client = Platform(executor)
    with pytest.raises(ValueError):
        run(client, executor)
    assert not client.submissions


@pytest.mark.parametrize("change", [
    lambda d: d["meta"].update(complete=False),
    lambda d: d["spans"][1]["resource"].update({"aivision.agent.id": SPACE}),
    lambda d: d["spans"][1]["resource"].update({"aivision.space.id": AGENT}),
    lambda d: d["spans"][1].update(trace_id="0" * 32),
    lambda d: d["spans"][1].update(span_id=BAD),
    lambda d: d["spans"][1].update(parent_span_id=""),
    lambda d: d["spans"][1]["attributes"].update({"langfuse.observation.input": "private"}),
    lambda d: d["spans"][1]["attributes"].update({"langfuse.trace.metadata.collection_mode": '"io"'}),
    lambda d: d["spans"][0]["attributes"].update({"langfuse.trace.metadata.run_id": '"wrong"'}),
])
def test_native_identity_and_privacy_precede_submission(change):
    client = Platform()
    change(client.detail)
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


@pytest.mark.parametrize("change", [
    lambda c: c.task.update(job_uuid=TASK),
    lambda c: c.task["diagnoser_definitions"][RULE].update(key="stuck_loop"),
    lambda c: c.record["diagnoser_definition"].update(digest="2" * 64),
    lambda c: c.record.update(space_uuid="0" * 32),
    lambda c: c.task["quick_run"].update(trace_ids=[TRACE, "0" * 32]),
    lambda c: c.task["judge_request_summary"].update(reserved_slots=1),
    lambda c: c.record.update(target_id="0" * 32),
    lambda c: c.record.update(task_uuid=JOB),
    lambda c: c.record.update(diagnoser_uuid="other"),
    lambda c: c.record["execution"].update(status="failed"),
    lambda c: c.record["metrics"][0]["evidence"]["counts"].update(success=True),
    lambda c: c.record["metrics"][0]["evidence"]["counts"].update(failure=0),
    lambda c: c.record["metrics"][0]["evidence"]["findings"][0].update(source_span_id=OK),
])
def test_reject_cross_job_or_misleading_readback(change):
    client = Platform("tool_success")
    change(client)
    with pytest.raises(ValueError):
        run(client, "tool_success")


def test_succeeded_task_can_precede_record_visibility(monkeypatch):
    client = Platform()
    api = client.api
    waited = []

    def eventually_visible(path, **kw):
        if path.endswith("/records") and not waited:
            return {"items": [], "total": 0}
        return api(path, **kw)

    monkeypatch.setattr(job.time, "sleep", waited.append)
    client.api = eventually_visible
    assert run(client)["records"][0]["record_uuid"] == RECORD
    assert len(client.submissions) == len(waited) == 1


def test_no_empty_selection_or_unbounded_wait(monkeypatch):
    client = Platform()
    api = client.api

    def missing(path, **kw):
        return {"items": [], "total": 0} if path.endswith("/records") else api(path, **kw)

    client.api = missing
    ticks = iter((0, 200, 400, 600))
    monkeypatch.setattr(job.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(job.time, "sleep", lambda _: None)
    with pytest.raises(ValueError):
        run(client)
    assert len(client.submissions) == 1


@pytest.mark.parametrize("change", [
    lambda c: c.task["stats"].update(source_complete=False),
    lambda c: c.task["stats"]["source"].update(total=2),
    lambda c: c.record["metrics"][0]["evidence"].update(total_latency_ms=42),
    lambda c: c.record["metrics"][0]["evidence"].update(total_latency_ms=float("nan")),
])
def test_reject_incomplete_source_or_bad_timing(change):
    client = Platform()
    change(client)
    with pytest.raises(ValueError):
        run(client)


@pytest.mark.parametrize("selection", [[], [RECEIPT] * 2, [RECEIPT] * 11,
                                        [{**RECEIPT, "trace_id": "../not-a-trace"}]])
def test_invalid_selection_fails_before_any_job(selection):
    client = Platform()
    with pytest.raises(ValueError):
        job.run(client, SPACE, AGENT, "total_latency", selection)
    assert not client.submissions


def test_local_account_file_requires_private_regular_file(tmp_path):
    config = tmp_path / "local.json"
    config.write_text('{"test":true}')
    config.chmod(0o600)
    assert job._read_config(config) == {"test": True}
    link = tmp_path / "symlink.json"
    link.symlink_to(config)
    for target in (link, tmp_path):
        with pytest.raises((ValueError, OSError)):
            job._read_config(target)
    for mode in (0o640, 0o604, 0o666):
        config.chmod(mode)
        with pytest.raises(ValueError):
            job._read_config(config)


def test_only_unknown_outcomes_do_not_create_fake_records():
    client = Platform("tool_success")
    for span in client.detail["spans"]:
        span["status"]["code"] = "UNSET"
        span["payload"]["status_code"] = 0
    with pytest.raises(ValueError, match="no applicable"):
        run(client, "tool_success")
    assert not client.submissions


@pytest.mark.parametrize("copy_name", ["resource", "resource_attributes", "payload"])
@pytest.mark.parametrize("key,value", [
    ("agentic.collection.mode", "targeted-tool-io"), ("aivision.agent.id", SPACE),
    ("aivision.space.id", AGENT), ("aivision.request.output", "private"),
])
def test_reject_foreign_or_io_resources(copy_name, key, value):
    client = Platform()
    resource = client.detail["spans"][1][copy_name]
    if copy_name == "payload":
        resource = resource["resource_attributes"]
    resource[key] = value
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


@pytest.mark.parametrize("raw", [True, False])
@pytest.mark.parametrize("key", ["aivision.request.output", "aivision.request.input",
                                 "gen_ai.tool.call.arguments", "langfuse.observation.output"])
def test_reject_any_native_or_stored_io(raw, key):
    client = Platform()
    span = client.detail["spans"][1]
    row = span["payload"] if raw else span
    row["attributes"][key] = "private"
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


@pytest.mark.parametrize("parents", [(OK, ROOT), (BAD, OK), ("0" * 15 + "9", ROOT)])
def test_reject_disconnected_tree_before_submission(parents):
    client = Platform()
    for span, parent in zip(client.detail["spans"][1:3], parents):
        span["parent_span_id"] = span["payload"]["parent_span_id"] = parent
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


@pytest.mark.parametrize("duration", [-1, False, 0.1])
def test_bad_root_duration_never_reaches_job(duration):
    client = Platform()
    client.detail["spans"][0]["duration_nano"] = duration
    client.record["metrics"][0]["evidence"]["total_latency_ms"] = 0
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions


def test_verify_task_reads_same_scope_without_submission():
    client = Platform()
    existing = run(client)
    client.submissions.clear()
    result = job.run(client, SPACE, AGENT, "total_latency", [RECEIPT], verify_task=TASK)
    assert existing == result and not client.submissions
    client.task["quick_run"]["request_id"] = "other"
    with pytest.raises(ValueError):
        job.run(client, SPACE, AGENT, "total_latency", [RECEIPT], verify_task=TASK)
    assert not client.submissions


@pytest.mark.parametrize("change", [
    lambda s: s["payload"]["attributes"].update({"langfuse.trace.tags": ["payload"]}),
    lambda s: s["payload"].update(status_message="free form"),
    lambda s: s["status"].update(message="free form"),
    lambda s: s["payload"].update(status_code=True),
    lambda s: s["payload"].update({"aivision.request.output": "private"}),
])
def test_reject_untrusted_status_and_misplaced_content(change):
    client = Platform()
    change(client.detail["spans"][1])
    with pytest.raises(ValueError):
        run(client)
    assert not client.submissions
