"""Retest semantic changes against the same structurally valid candidate."""
import json
from pathlib import Path

import pytest

from fieldwork.analysis import ReplayAnalysis
from fieldwork.case_review import validate_case_review


def representative():
    source = Path(__file__).resolve().parents[2] / "examples/fieldwork/after-sales/development.json"
    records = json.loads(source.read_text())["round-02"]
    rows = []
    project = {"stage": "现场调查", "sample_prepared": False,
               "material": {"id": "letter"}, "work_order": {"id": "order"}}
    for identity, key in (("letter", "correspondence"), ("order", "work-order")):
        record = records[key]
        rows.append({
            "id": identity + "-evidence", "material_id": identity, "source_id": identity + "-source",
            "consumer_run_id": "same-run", "producer_run_id": identity + "-producer", "page_start": 1,
            "text": "\n".join([*record["body"], *(f"[FW:{key}={value}]" for key, value in record["fields"].items())]),
        })
    raw = ReplayAnalysis()(project, rows)
    plain = [{**row, "text": "\n".join(line for line in row["text"].splitlines() if not line.startswith("[FW:"))}
             for row in rows]
    return project, plain, raw


@pytest.mark.parametrize(("change", "determination", "demo_use"), [
    ("positive", "closable", "customer"),
    ("internal", "closable", "pending"),
    ("open_issue", "blocked", "customer"),
    ("scope_narrowed", "closable", "pending"),
])
def test_current_natural_prose_can_change_the_same_candidate(change, determination, demo_use):
    _, plain, raw = representative()
    if change == "internal":
        plain[0]["text"] = plain[0]["text"].replace(
            "允许在 12 月 2 日周三走查向客户展示脱敏样本 YB-41 与 YB-57。",
            "留存的两份脱敏样本 YB-41 与 YB-57 只给团队排练，向客户展示的请求还在审核。",
        )
    elif change == "open_issue":
        plain[1]["text"] = plain[1]["text"].replace(
            "关单检查项逐项复核，当前没有未处理的关键遗留。",
            "关单核查发现一处关键异常还未处理，需复测并重新签认。",
        )
    elif change == "scope_narrowed":
        plain[0]["text"] += "\n11 月 28 日 18:00，变更后的活动范围只保留内部排练，本次对客展示另行审定。"
    review = validate_case_review(raw["case_review"], plain, "letter", "order")
    assert review["determination"] == determination
    assert review["demo_use"] == demo_use


def test_negated_delegation_does_not_establish_final_signoff():
    _, rows, raw = representative()
    rows[0]["text"] = rows[0]["text"].replace("委托客户验收代表郑俞签认", "未授权客户验收代表郑俞签认")
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert result["determination"] == "authority_unknown"
    assert result["demo_use"] == "customer"


@pytest.mark.parametrize("retest", ["11 月 27 日 17:30，夜班复测不通过。", "工单 AS-26-041：夜班复测不通过。"])
def test_later_failed_retest_blocks_old_clearance(retest):
    _, rows, raw = representative()
    rows[1]["text"] += "\n" + retest
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert result["determination"] == "blocked"
    assert result["work_order"]["verification_state"] == "unknown"


@pytest.mark.parametrize("description", ["夜班复测不通过", "更换工位读头并核验未通过"])
def test_order_identity_cannot_hide_an_adverse_retest(description):
    _, rows, raw = representative()
    _, body = rows[1]["text"].split("\n", 1)
    rows[1]["text"] = f"工单 AS-26-041：{description}。\n{body}"
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert result["determination"] == "blocked"
    assert result["work_order"]["verification_state"] == "unknown"


@pytest.mark.parametrize(("opening", "determination"), [
    ("售后维修与复验记录", "closable"),
    ("售后维修与复验记录（夜班待复验）", "blocked"),
    ("售后维修与复验记录；夜班仍待完成", "blocked"),
    ("售后维修与复验记录\n夜班复验仍待完成", "blocked"),
])
def test_opening_retest_title_does_not_supply_or_obscure_a_result(opening, determination):
    _, rows, raw = representative()
    rows[1]["text"] = opening + "\n" + rows[1]["text"]
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert result["determination"] == determination


def test_authorship_and_scope_are_linked_even_when_date_follows_subject():
    _, rows, raw = representative()
    rows[0]["text"] = rows[0]["text"].replace(
        "11 月 27 日 09:00，客户服务经理授权登记 SQ-96 载明：",
        "客户服务经理于 11 月 27 日 09:00 登记授权记录 SQ-96。",
    ).replace(
        "11 月 27 日 16:15，客户验收代表郑俞签认“本工单全范围最终验收”。",
        "客户验收代表郑俞于 11 月 27 日 16:15 对本工单全范围作出最终签认。",
    ).replace(
        "11 月 27 日 16:40，客户 IT 审批人发布走查审批 IT-48。",
        "客户 IT 审批人于 11 月 27 日 16:40 签发走查许可 IT-48。",
    )
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert (result["determination"], result["demo_use"]) == ("closable", "customer")


def test_documented_later_retest_and_clearance_can_replace_earlier_open_issue():
    _, rows, raw = representative()
    rows[1]["text"] = rows[1]["text"].replace(
        "各班次测试均通过，相关复测记录齐备。",
        "11 月 27 日 15:30，夜班复测不通过。\n11 月 28 日 18:00，复测结果：白班和夜班均通过。"
    ).replace(
        "关单检查项逐项复核，当前没有未处理的关键遗留。",
        "11 月 28 日 18:05，关键遗留已全部处理完毕。\n本次复测取代此前记录。"
    )
    assert validate_case_review(raw["case_review"], rows, "letter", "order")["determination"] == "blocked"
    rows[0]["text"] = rows[0]["text"].replace("11 月 27 日 16:15", "11 月 29 日 09:00")
    raw["case_review"]["signoff"]["at"] = "2026-11-29T09:00:00+08:00"
    assert validate_case_review(raw["case_review"], rows, "letter", "order")["determination"] == "closable"


def test_replay_fields_are_not_sample_mapping_evidence_for_the_outbound_gate():
    from fieldwork.case_review import bind_case_prose

    _, rows, raw = representative()
    rows[1]["text"] = "\n".join(line for line in rows[1]["text"].splitlines() if "样本索引" not in line)
    assert not bind_case_prose(raw["case_review"], rows[:1], rows[1:])["prose_basis"]


def test_unobserved_pages_cannot_supply_current_authorization_or_closure():
    _, rows, raw = representative()
    result = validate_case_review(raw["case_review"], rows, "letter", "order", complete=False)
    assert result["determination"] == "authority_unknown"
    assert result["demo_use"] == "pending"
    assert not result["prose_basis"]
