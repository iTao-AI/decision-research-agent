import json

import httpx
import pytest

from fieldwork.analysis import DeepSeekAnalysis, ReplayAnalysis, model_input


PROJECT = {
    "stage": "现场调查",
    "sample_prepared": False,
    "material": {"id": "letter", "private_path": "/local/letter.pdf"},
    "work_order": {"id": "job", "private_path": "/local/job.pdf"},
}
LETTER = {
    "order_ref": "WO-21",
    "signoff_kind": "final",
    "signoff_actor": "签署人 4",
    "signoff_role": "设备交付代表",
    "signoff_at": "2026-11-28T10:15:00+08:00",
    "signoff_scope": "冷却组件维护单",
    "authority_actor": "签署人 4",
    "authority_kind": "final",
    "authority_at": "2026-11-26T12:15:00+08:00",
    "authority_scope": "冷却组件维护单",
    "authority_basis": "客户项目负责人签发委托书 QT-18",
    "authority_owner": "客户项目负责人",
    "demo_use": "customer",
    "demo_scope": "周三对客走查脱敏样本 WL-01、WL-02",
    "demo_approved_at": "2026-11-28T11:15:00+08:00",
    "demo_authority": "客户 IT 数据责任人书面批准",
    "demo_sample_1": "WL-02",
    "demo_sample_2": "WL-01",
}
WORK = {
    "order_ref": "WO-21",
    "order_scope": "冷却组件维护单",
    "verification_scope": "冷却组件维护单",
    "handling_state": "completed",
    "verification_state": "passed",
    "critical_open": "no",
    "closure_state": "unrecorded",
    "sample_1_id": "WL-01",
    "sample_1_evidence": "GC-01",
    "sample_2_id": "WL-02",
    "sample_2_evidence": "GC-02",
}


def _passage(identity, material, values):
    text = "原件中的业务记录。\n" + "\n".join(f"[FW:{key}={value}]" for key, value in values.items())
    return {"id": identity, "material_id": material, "text": text, "producer_run_id": f"produce-{material}",
            "consumer_run_id": "run-a", "source_id": f"source-{material}", "page_start": 1}


def _evidence(letter=None, work=None):
    return [
        _passage("work-ref", "job", {**WORK, **(work or {})}),
        _passage("letter-ref", "letter", {**LETTER, **(letter or {})}),
        {"id": "seed-interview", "producer_run_id": "seed", "text": "现有访谈可独立推进。"},
    ]


@pytest.mark.parametrize(("letter", "work", "want", "owner"), [
    ({}, {}, "closable", "工单负责人"),
    ({"signoff_kind": "batch", "signoff_scope": "当班 2 台", "authority_scope": "当班 2 台",
      "authority_kind": "batch"}, {}, "batch_only", "客户项目负责人"),
    ({"signoff_kind": "batch", "signoff_scope": "当班 2 台", "authority_scope": "当班 2 台",
      "authority_kind": "batch"}, {"verification_state": "pending", "verification_owner": "复测组负责人"},
     "batch_only", "复测组负责人"),
    ({"signoff_actor": "另一签署人"}, {}, "authority_unknown", "客户项目负责人"),
    ({"authority_at": "2026-11-29T12:15:00+08:00"}, {}, "authority_unknown", "客户项目负责人"),
    ({"signoff_scope": "另一工单", "authority_scope": "另一工单"}, {}, "authority_unknown", "客户项目负责人"),
    ({"order_ref": "WO-22"}, {}, "authority_unknown", "客户项目负责人"),
    ({}, {"critical_open": "yes", "critical_detail": "跨班振动异常", "critical_owner": "换班班长"},
     "blocked", "换班班长"),
    ({}, {"verification_scope": "当班 2 台", "verification_owner": "复测代表"}, "blocked", "复测代表"),
    ({"signoff_kind": "withdrawn"}, {}, "blocked", "客户项目负责人"),
    ({"signoff_kind": "withdrawn"}, {"critical_open": "yes", "critical_detail": "反馈仍未入库",
                                    "critical_owner": "工单值班协调人"}, "blocked", "工单值班协调人"),
])
def test_replay_distinguishes_acceptance_and_closure_prerequisites(letter, work, want, owner):
    outcome = ReplayAnalysis()(PROJECT, _evidence(letter, work))
    review = outcome["case_review"]
    assert review["determination"] == want
    assert review["next_owner"] == owner
    assert review["next_check"]
    assert set(review["evidence_ids"]) == {"work-ref", "letter-ref"}


def test_replay_requires_a_separate_matching_closure_event():
    event = {"closure_state": "recorded", "closed_scope": "冷却组件维护单",
             "closed_ref": "WO-21", "closed_at": "2026-11-28T14:30:00+08:00",
             "closed_actor": "客户工单管理员", "closed_event": "EV-240"}
    with_event = ReplayAnalysis()(PROJECT, _evidence(work=event))["case_review"]
    assert with_event["determination"] == "closed"
    assert with_event["work_order"]["closed_event"] == "EV-240"
    assert with_event["next_owner"] == "客户工单管理员"
    assert "EV-240" in with_event["next_check"]
    early = ReplayAnalysis()(PROJECT, _evidence(work={**event, "closed_at": "2026-11-28T09:00:00+08:00"}))
    assert early["case_review"]["determination"] == "blocked"


def test_replay_matches_sample_scope_and_exact_verified_preparation():
    verified = [{"sample_id": "WL-01", "evidence_code": "GC-01"}, {"sample_id": "WL-02", "evidence_code": "GC-02"}]
    initial = ReplayAnalysis()(PROJECT, _evidence())
    assert initial["case_review"]["samples"] == verified
    assert initial["case_review"]["demo_approved_at"] == "2026-11-28T11:15:00+08:00"
    assert initial["case_review"]["demo_evidence_ids"] == ["letter-ref"]
    assert initial["items"][0]["action"] == "准备两份脱敏样本并标出各自证据"

    confirmed = {**PROJECT, "sample_prepared": True, "prepared_samples": list(reversed(verified))}
    prepared = ReplayAnalysis()(confirmed, _evidence())
    assert prepared["items"][0]["action"] == "与售后主管走查两份脱敏样本"
    assert prepared["items"][1]["state"] == "waiting"
    assert prepared["items"][2]["state"] == "proceed"

    other_pair = [{**verified[0], "evidence_code": "GC-OTHER"}, verified[1]]
    stale = ReplayAnalysis()({**confirmed, "prepared_samples": other_pair}, _evidence())
    assert stale["items"][0]["action"] == "准备两份脱敏样本并标出各自证据"
    narrow = ReplayAnalysis()(confirmed, _evidence(letter={"demo_sample_2": "WL-03"}))
    assert narrow["case_review"]["samples"] == []
    assert narrow["items"][0]["state"] == "waiting"
    revoked = ReplayAnalysis()(confirmed, _evidence(letter={"demo_use": "pending"}))
    assert revoked["case_review"]["samples"] == []
    assert revoked["items"][0]["state"] == "waiting"


def test_replay_uses_current_pending_live_read_contact_from_the_correspondence():
    draft = ReplayAnalysis()(PROJECT, _evidence(letter={"live_read": "pending", "live_read_owner": "客户数据审批岗"}))
    live = next(item for item in draft["items"] if item["area"] == "live_access")
    assert live["state"] == "waiting"
    assert live["owner"] == "客户数据审批岗"
    assert live["evidence_ids"] == ["letter-ref"]


def test_repair_is_first_and_later_verification_is_not_skipped_before_final_signoff():
    evidence = _evidence(letter={"signoff_kind": "withdrawn"}, work={
        "handling_state": "pending", "handling_owner": "维修协调岗", "handling_detail": "核对接头更换流水",
        "verification_state": "pending", "verification_owner": "跨班复测岗",
    })
    review = ReplayAnalysis()(PROJECT, evidence)["case_review"]
    assert review["next_owner"] == "维修协调岗"
    assert "核对接头更换流水" in review["next_check"]
    assert "跨班复测岗" in review["next_check"]
    assert review["next_check"].index("跨班复测岗") < review["next_check"].index("最终签认")


@pytest.mark.parametrize("mutate", [
    lambda rows: rows[1:],
    lambda rows: [{**rows[0], "source_id": rows[1]["source_id"]}, *rows[1:]],
    lambda rows: [rows[0], {**rows[1], "consumer_run_id": "old-run"}, rows[2]],
    lambda rows: [rows[0], {**rows[1], "text": rows[1]["text"] + "\n[FW:signoff_kind=batch]"}, rows[2]],
])
def test_replay_rejects_incomplete_or_contradictory_input(mutate):
    with pytest.raises(ValueError, match="case_review_"):
        ReplayAnalysis()(PROJECT, mutate(_evidence()))


def test_model_selects_two_current_source_roles_without_local_paths_or_stale_references():
    project = {**PROJECT, "confirmed": {"items": [{"state": "waiting", "evidence_ids": ["old-ref"]}]},
               "prepared_samples": [{"sample_id": "WL-01", "evidence_code": "GC-01"},
                                    {"sample_id": "WL-02", "evidence_code": "GC-02"}]}
    data = model_input(project, _evidence())
    assert [item["role"] for item in data["evidence"]] == ["work_order", "correspondence", "prior_project_record"]
    assert data["prepared_samples"] == project["prepared_samples"]
    assert data["sample_prepared"] is False
    assert "[FW:" not in json.dumps(data)
    assert "原件中的业务记录。" in data["evidence"][0]["text"]
    assert "old-ref" not in json.dumps(data)
    assert "/local/" not in json.dumps(data)


def test_paired_model_keeps_normal_provider_limits_and_uses_paired_prompt():
    seen = []

    def reply(request):
        payload = json.loads(request.content)
        seen.append(payload)
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": '{"headline":"测试"}'}}],
            "model": "deepseek-flash", "usage": {"prompt_tokens": 20},
        })

    model = DeepSeekAnalysis("fake-key", transport=httpx.MockTransport(reply))
    result = model(PROJECT, _evidence())
    assert result["usage"]["prompt_version"] == "fieldwork-case-review-v2"
    assert seen[0]["thinking"] == {"type": "disabled"}
    assert seen[0]["max_tokens"] == 1600
    assert "closure_state" in seen[0]["messages"][0]["content"]
    assert "实际关单" in seen[0]["messages"][0]["content"]
    assert [row["role"] for row in json.loads(seen[0]["messages"][1]["content"])["evidence"]] == [
        "work_order", "correspondence", "prior_project_record",
    ]


def test_validator_rejects_missing_and_misattributed_refs_and_unearned_status():
    from fieldwork.case_review import validate_case_review

    evidence = _evidence()
    valid = ReplayAnalysis()(PROJECT, evidence)["case_review"]
    assert validate_case_review(valid, evidence, "letter", "job", fixture=True) == valid
    bad_reviews = [
        {**valid, "determination": "closed"},
        {**valid, "demo_evidence_ids": ["work-ref"]},
        {**valid, "evidence_ids": ["letter-ref"]},
        {**valid, "evidence_ids": ["letter-ref", "previous-run-ref"]},
        {**valid, "signoff": {**valid["signoff"], "evidence_ids": ["work-ref"]}},
        {**valid, "demo_approved_at": "2026-11-30"},
        {**valid, "samples": [{"sample_id": "WL-01", "evidence_code": "GC-99"}, valid["samples"][1]]},
        {key: value for key, value in valid.items() if key != "next_check"},
    ]
    for review in bad_reviews:
        with pytest.raises(ValueError, match="case_review_"):
            validate_case_review(review, evidence, "letter", "job", fixture=True)


def test_model_cannot_swap_the_two_existing_sample_evidence_codes():
    from fieldwork.case_review import validate_case_review

    evidence = _evidence()
    review = ReplayAnalysis()(PROJECT, evidence)["case_review"]
    first, second = review["samples"]
    swapped = [{**first, "evidence_code": second["evidence_code"]}, {**second, "evidence_code": first["evidence_code"]}]
    with pytest.raises(ValueError, match="case_review_invalid_samples"):
        validate_case_review({**review, "samples": swapped}, evidence, "letter", "job", fixture=True)


def test_current_explicit_restriction_blocks_customer_permission_even_if_old_sample_codes_remain():
    from fieldwork.case_review import validate_case_review

    review = ReplayAnalysis()(PROJECT, _evidence())["case_review"]
    current = _evidence(letter={"demo_use": "internal"})
    with pytest.raises(ValueError, match="case_review_invalid_demo_authority"):
        validate_case_review(review, current, "letter", "job", fixture=True)


def test_customer_permission_cannot_substitute_a_sample_mentioned_outside_the_authorized_pair():
    from fieldwork.case_review import validate_case_review

    evidence = _evidence()
    review = ReplayAnalysis()(PROJECT, evidence)["case_review"]
    restricted = _evidence(letter={"demo_sample_2": "WL-03"})
    with pytest.raises(ValueError, match="case_review_invalid_samples"):
        validate_case_review(review, restricted, "letter", "job", fixture=True)
