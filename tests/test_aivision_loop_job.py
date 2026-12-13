"""Offline v0.6.1 selected-trace Job contract. No platform or collection."""

import json
import sys

import pytest

from scripts import aivision_loop_job as loop
from scripts import aivision_privacy_job as privacy


SPACE, AGENT, TRACE, JOB, TASK = (letter * 32 for letter in "abcde")
RUN = "run_" + "1" * 32
SPANS = ["f" * 16, "1" * 16, "7" * 16]
RULE = "dg-12345678"
RECORD = "r-" + "2" * 16


def receipt(**changes):
    data = dict(trace_id=TRACE, run_id=RUN, segment_id=RUN + "_seg_000",
                case="progressing", collection_mode="privacy", search_span_ids=SPANS.copy())
    data.update(changes)
    return data


class SelectedTrace:
    def __init__(self, verdict="bad"):
        self.calls = []
        self.option = dict(uuid=RULE, type="builtin", mode="rule", executor="stuck_loop",
                           version="3.0.0", selectable=True, is_specialist=False)
        definition = dict(uuid=RULE, key="stuck_loop", version="3.0.0",
                          score_role="signal", digest="1" * 64)
        self.task = dict(
            uuid=TASK, job_uuid=JOB, status="succeeded", diagnoser_definitions={RULE: definition},
            quick_run=dict(agent_uuid=AGENT, trace_ids=[TRACE]),
            judge_request_summary_state="available", judge_request_summary={"reserved_slots": 0},
            stats=dict(source_complete=True, source=dict(total=1, invalid=0, projection_failed=0)),
        )
        ids = SPANS if verdict == "bad" else []
        finding = dict(type="tool_loop", channel="tool_input", category="连续重复调用")
        self.evidence = dict(
            repeat_count=len(ids), progress="unknown",
            findings=[dict(finding, source_span_id=s, location_status="available") for s in ids],
            bad_spans=[dict(span_id=s, findings=[finding.copy()]) for s in ids],
        )
        self.metric = dict(name="stuck_loop_health", verdict=verdict,
                           evidence=self.evidence, reason="private")
        self.record = dict(
            uuid=RECORD, space_uuid=SPACE, job_uuid=JOB, task_uuid=TASK,
            diagnoser_uuid=RULE, diagnoser_definition=definition.copy(),
            definition_source="task_snapshot", target_type="trace", target_id=TRACE,
            execution={"status": "succeeded"}, verdict=verdict, metrics=[self.metric],
            summary="private", trace_snapshot={"input": "private"},
        )

    def api(self, path, *, params, body=None):
        prefix = f"/spaces/{SPACE}/diagnose/"
        assert path.startswith(prefix) and params["agent_uuid"] == AGENT
        endpoint = path[len(prefix):]
        self.calls.append((endpoint, body))
        assert (body is not None) == (endpoint == "runs")
        if endpoint == "runs/options":
            return dict(can_execute=True, diagnosers=[self.option])
        if endpoint == "runs":
            self.task["quick_run"]["request_id"] = body["request_id"]
            return dict(state="accepted", request_id=body["request_id"], job_uuid=JOB, task_uuid=TASK)
        if endpoint == "tasks/" + TASK:
            return self.task
        if endpoint == "records":
            assert params == dict(agent_uuid=AGENT, job_uuid=JOB, task_uuid=TASK)
            return {"items": [{"uuid": RECORD}], "total": 1}
        if endpoint == "records/" + RECORD:
            return self.record
        raise AssertionError(endpoint)


@pytest.mark.parametrize("case", ["duplicate", "progressing"])
@pytest.mark.parametrize("mode", ["privacy", "targeted-tool-io"])
@pytest.mark.parametrize("verdict", ["good", "bad"])
def test_reads_observed_verdict_regardless_of_case_or_mode(case, mode, verdict):
    client = SelectedTrace(verdict)
    source = receipt(case=case, collection_mode=mode, private_field="private")
    result = loop.run(client, SPACE, AGENT, source)
    ids = SPANS if verdict == "bad" else []
    assert result["verdict"] == verdict and result["repeat_count"] == len(ids)
    assert result["finding_span_ids"] == result["bad_span_ids"] == ids
    assert result["search_span_ids"] == SPANS
    assert result["trace_id"] == TRACE and result["record_uuid"] == RECORD
    assert result["case"] == case and result["collection_mode"] == mode
    assert result["job_uuid"] == JOB and result["task_uuid"] == TASK
    assert result["rule"] == "common/stuck_loop" and result["metric"] == "stuck_loop_health"
    assert result["judge_reserved_slots"] == 0 and "private" not in json.dumps(result)
    assert client.calls == [
        ("runs/options", None),
        ("runs", dict(request_id=result["request_id"], diagnoser_uuid=RULE, trace_ids=[TRACE])),
        ("tasks/" + TASK, None), ("records", None), ("records/" + RECORD, None),
    ]
    assert loop.run(client, SPACE, AGENT, source) == result


@pytest.mark.parametrize("change", [
    {"trace_id": "../all"}, {"trace_id": "0" * 32}, {"run_id": "run_1"},
    {"segment_id": RUN + "_seg_001"}, {"segment_id": "run_" + "a" * 32 + "_seg_000"},
    {"case": "public"}, {"collection_mode": "full-local"},
    {"search_span_ids": []}, {"search_span_ids": SPANS[:2]}, {"search_span_ids": SPANS * 2},
    {"search_span_ids": SPANS[:2] + [SPANS[0]]}, {"search_span_ids": SPANS[:2] + ["0" * 16]},
    {"search_span_ids": SPANS[:2] + ["bogus"]},
])
def test_invalid_selection_stops_before_api(change):
    client = SelectedTrace()
    with pytest.raises(ValueError):
        loop.run(client, SPACE, AGENT, receipt(**change))
    assert not client.calls


@pytest.mark.parametrize("change", [
    {"executor": "total_latency"}, {"type": "custom"}, {"mode": "llm"},
    {"version": "3.0.1"}, {"selectable": False}, {"is_specialist": True},
])
def test_only_one_builtin_is_eligible(change):
    client = SelectedTrace()
    client.option.update(change)
    with pytest.raises(ValueError):
        loop.run(client, SPACE, AGENT, receipt())
    assert client.calls == [("runs/options", None)]


@pytest.mark.parametrize("change", [
    lambda c: c.task["quick_run"].update(trace_ids=[TRACE, JOB]),
    lambda c: c.task["judge_request_summary"].update(reserved_slots=1),
    lambda c: c.task["judge_request_summary"].update(reserved_slots=False),
    lambda c: c.task["diagnoser_definitions"][RULE].update(key="other"),
    lambda c: c.record.update(target_id=TASK),
    lambda c: c.record.update(target_type="span"),
    lambda c: c.record.update(job_uuid=TASK),
    lambda c: c.record["execution"].update(status="failed"),
    lambda c: c.metric.update(name="tool_success_rate"),
    lambda c: c.metric.update(verdict="good"),
    lambda c: c.evidence.update(repeat_count=3.0),
    lambda c: c.evidence.update(repeat_count=2),
    lambda c: c.evidence.update(progress="confirmed"),
    lambda c: c.evidence["findings"].reverse(),
    lambda c: c.evidence["findings"][0].update(source_span_id=SPANS[2]),
    lambda c: c.evidence["findings"][1].update(location_status="unavailable"),
    lambda c: c.evidence["findings"][0].update(type="tool_failure"),
    lambda c: c.evidence["bad_spans"][0].update(span_id=SPANS[2]),
    lambda c: c.evidence["bad_spans"][1]["findings"][0].update(channel="tool_output"),
    lambda c: c.evidence["bad_spans"].pop(),
])
def test_requires_a_single_frozen_result_on_exact_ordered_spans(change):
    client = SelectedTrace()
    change(client)
    with pytest.raises(ValueError):
        loop.run(client, SPACE, AGENT, receipt())


@pytest.mark.parametrize("change", [
    {"repeat_count": False}, {"repeat_count": 3}, {"findings": [{}]}, {"bad_spans": [{}]},
])
def test_good_requires_zero_repeats_and_empty_locations(change):
    client = SelectedTrace("good")
    client.evidence.update(change)
    with pytest.raises(ValueError):
        loop.run(client, SPACE, AGENT, receipt())


def test_normal_privacy_job_stays_closed(monkeypatch):
    client = SelectedTrace()
    assert "stuck_loop" not in privacy.METRICS
    with pytest.raises(ValueError):
        privacy.run(client, SPACE, AGENT, "stuck_loop", [receipt()])
    monkeypatch.setattr(sys, "argv", ["probe", "--port", "1", "--config", "unused",
                                     "--rule", "stuck_loop", "unused"])
    with pytest.raises(SystemExit) as exc:
        privacy.main()
    assert exc.value.code == 2 and not client.calls
