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


@pytest.mark.parametrize("change", ["revoked", "expired", "another_order"])
def test_legacy_grant_keeps_the_same_basic_preview_boundaries(change):
    _, rows, raw = representative()
    if change == "another_order":
        rows[1]["text"] = rows[1]["text"].replace("AS-26-041", "XX-34")
    else:
        rows[0]["text"] += "\n" + {
            "revoked": "本许可撤销。", "expired": "本许可有效至 12 月 1 日。",
        }[change]
    assert validate_case_review(raw["case_review"], rows, "letter", "order")["demo_use"] == "pending"


OLD_SCOPE = "准许在 KL-73Q 工单 11 月 26 日上午走查向客户展示脱敏样本 SL-807 与 SL-812。"
NEW_SCOPE = "限 KL-73Q 工单 11 月 27 日 14:00 售后走查，准许向客户展示脱敏样本 SL-807 与 SL-812。"
SIGNED = "2026 年 11 月 19 日 11:40，客户对外资料保管人梅荻依 RD-22 签发新许可 LM-19。"
REPLACES = "LM-19 仅替代 NL-16 对 KL-73Q 工单这一次指定走查的对客展示限制。"
CANCELLED = "11 月 26 日原场次已取消，其余用途和材料仍受 NL-16 的限制。"
INTERNAL = "备查样本 SL-830 仍只供内部排练，未纳入本次对客范围。"
LIVE = "实时接口仍待客户工控安全值班长书面批准，许可不涉及接口读取。"
REGISTER = "客户许可登记岗负责核验 RD-22 的有效状态和签发人身份。"
DELEGATION = "RD-22 指定客户对外资料保管人梅荻签发本单脱敏样本的对客用途许可。"
AUTHORITY = "2026 年 11 月 13 日 16:20，客户经营负责人签发授权册 RD-22。"
OLD_SIGNED = "2026 年 11 月 14 日 09:05，客户对外资料保管人梅荻签发许可 FP-14。"
RESTRICTION = [
    "2026 年 11 月 16 日 17:30，客户对外资料保管人梅荻签发补充决定 NL-16。",
    "NL-16 取代 FP-14 在 KL-73Q 工单的对外走查许可。",
    "取消 11 月 26 日上午的客户场次；这两份脱敏样本仅限团队内部排演。",
    "任何对客展示须由客户对外资料保管人重新签发许可。",
]


def scoped_permission():
    _, rows, draft = representative()
    rows[0]["text"] = "\n".join([
        "鹤汀冷链运营部现汇总 KL-73Q 工单样本外示申请的签批记录。",
        *RESTRICTION, AUTHORITY, DELEGATION, REGISTER, CANCELLED, SIGNED, REPLACES, NEW_SCOPE, INTERNAL,
        OLD_SIGNED, OLD_SCOPE, LIVE, "换班记录访谈按原安排继续，访谈不依赖样本或接口许可。",
    ])
    rows[1]["text"] = "\n".join([
        "KL-73Q 工单对应冷却泵回流总成。", "夜班温度下行时仍有回流量异常，属于未解决的关键遗留。",
        "样本 SL-807 的脱敏前核验记录为 PV-71。", "样本 SL-812 的脱敏前核验记录为 PV-75。",
        "样本 SL-830 的脱敏前核验记录为 PV-83，仅留内部备查。",
    ])
    review = draft["case_review"]
    review["signoff"].update(kind="none", order_ref="KL-73Q", authority_owner="客户许可登记岗")
    review["work_order"].update(
        order_ref="KL-73Q", scope="冷却泵回流总成", critical_open="yes", critical_owner="换班复验领班顾葵",
        handling_state="pending", verification_state="pending", closure_state="unrecorded",
    )
    review.update(
        determination="blocked", demo_use="customer", demo_scope=NEW_SCOPE,
        demo_authority="客户对外资料保管人梅荻", demo_approved_at="2026-11-19T11:40:00+08:00",
        demo_sample_ids=["SL-807", "SL-812"],
        samples=[{"sample_id": "SL-807", "evidence_code": "PV-71"}, {"sample_id": "SL-812", "evidence_code": "PV-75"}],
    )
    return rows, review


def test_scoped_reissue_explains_permission_from_same_run_exact_clauses():
    from fieldwork.analysis import paired_actions

    rows, raw = scoped_permission()
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["demo_use"] == "customer"
    assert result["determination"] == "blocked"
    assert result["demo_scope"] == NEW_SCOPE
    authorization = result["demo_authorization"]
    assert authorization["gaps"] == [] and authorization["owner"] == "客户许可登记岗"
    groups = {finding["kind"]: finding for finding in authorization["findings"]}
    assert set(groups) == {"signer", "time", "scope", "samples", "restrictions", "live_access", "review_owner"}
    assert SIGNED in {row["quote"] for row in groups["signer"]["citations"]}
    assert NEW_SCOPE in {row["quote"] for row in groups["scope"]["citations"]}
    assert {REPLACES, CANCELLED, INTERNAL} <= {row["quote"] for row in groups["restrictions"]["citations"]}
    assert groups["review_owner"]["citations"] == [{"evidence_id": rows[0]["id"], "quote": REGISTER}]
    sources = {row["id"]: row["text"] for row in rows}
    assert all(c["quote"] in sources[c["evidence_id"]] for value in groups.values() for c in value["citations"])
    items = {item["area"]: item for item in paired_actions({}, rows, result)["items"]}
    assert items["interview"]["state"] == "proceed"
    assert items["live_access"]["state"] == "waiting"
    assert items["live_access"]["owner"] == "客户工控安全值班长"
    assert items["live_access"]["evidence_ids"] == [rows[0]["id"]]


def test_first_scoped_permission_can_be_used_before_the_restriction():
    rows, raw = scoped_permission()
    rows[0]["text"] = "\n".join([AUTHORITY, DELEGATION, REGISTER, OLD_SIGNED, OLD_SCOPE, LIVE])
    raw.update(demo_approved_at="2026-11-14T09:05:00+08:00", demo_scope=OLD_SCOPE)
    assert validate_case_review(raw, rows, "letter", "order")["demo_use"] == "customer"


@pytest.mark.parametrize("amendment", [
    "本许可自即日起暂停执行。",
    "本许可暂停。",
    "LM-19 停止执行。",
    "上述 11 月 27 日 14:00 的对客走查改期，具体时间待定。",
    "原定 11 月 27 日 14:00 的对客走查改为 11 月 28 日 16:00。",
])
def test_current_permission_pause_or_same_session_move_blocks_preview(amendment):
    rows, raw = scoped_permission()
    rows[0]["text"] += "\n" + amendment
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["demo_use"] == "pending" and not result["prose_basis"]
    authority = result["demo_authorization"]
    assert authority["owner"] == "客户许可登记岗" and authority["gaps"]
    assert any(citation["quote"] == amendment for row in authority["findings"]
               for citation in row["citations"])


@pytest.mark.parametrize("amendment", [
    "本次许可暂停执行。",
    "本次对客走查改期，具体时间待定。",
])
def test_amendment_can_reference_the_current_grant_in_its_issuing_record(amendment):
    rows, raw = scoped_permission()
    rows[0]["text"] = rows[0]["text"].replace(NEW_SCOPE, f"{NEW_SCOPE}\n{amendment}")
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["demo_use"] == "pending" and not result["prose_basis"]
    assert any(citation["quote"] == amendment for row in result["demo_authorization"]["findings"]
               for citation in row["citations"])


@pytest.mark.parametrize("amendment", [
    "其他工单 XX-01 的 11 月 27 日 14:00 对客走查改期，具体时间待定。",
    "此前 11 月 25 日 10:00 的访谈改为 11 月 27 日 14:00。",
    "11 月 27 日 14:00 的访谈改为 11 月 28 日 16:00。",
    "11 月 27 日 14:00 的对客走查无需改期，按原安排继续。",
    "11 月 27 日 14:00 的对客走查如需改期，应重新申请许可。",
    "11 月 27 日 14:00 的内部复核改期，客户走查按原安排继续。",
    "11 月 27 日 14:00 的内部走查改期，客户走查按原安排继续。",
])
def test_nonoperative_schedule_language_keeps_the_approved_session(amendment):
    rows, raw = scoped_permission()
    rows[0]["text"] += "\n" + amendment
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["demo_use"] == "customer" and result["demo_scope"] == NEW_SCOPE


@pytest.mark.parametrize("amendment", [
    "本许可已暂缓执行。",
    "12 月 2 日周三走查改期，时间待定。",
])
def test_legacy_grant_cannot_preview_a_paused_or_rescheduled_session(amendment):
    _, rows, raw = representative()
    rows[0]["text"] += "\n" + amendment
    result = validate_case_review(raw["case_review"], rows, "letter", "order")
    assert result["demo_use"] == "pending" and not result["prose_basis"]


def test_documented_sample_permission_does_not_require_closure_signoff():
    rows, raw = scoped_permission()
    raw["signoff"]["order_ref"] = ""
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["determination"] == "blocked" and result["demo_use"] == "customer"


@pytest.mark.parametrize(("change", "gap"), [
    ("extra", "样本"), ("missing_scope", "场次"), ("missing_delegation", "签发"),
    ("wrong_order", "工单"), ("stale", "限制"), ("conflict", "限制"), ("unnamed_owner", "场次"),
    ("revoked_duty", "签发"), ("conflicting_grant", "限制"), ("expired_window", "场次"),
    ("revoked_document", "限制"), ("late_conflict", "限制"), ("other_replacement", "限制"),
    ("other_order", "工单"), ("other_order_samples", "工单"), ("denied_signer", "签发"),
    ("not_effective", "签发"), ("after_expiry", "场次"), ("same_day_expiry", "场次"), ("before_effective", "场次"),
    ("excluded_window", "场次"), ("referenced_window", "场次"),
])
def test_unproved_walkthrough_routes_the_specific_gap(change, gap):
    rows, raw = scoped_permission()
    if change == "extra":
        raw["demo_sample_ids"][1] = "SL-830"
        raw["samples"][1] = {"sample_id": "SL-830", "evidence_code": "PV-83"}
        raw["demo_scope"] = NEW_SCOPE.replace("SL-812", "SL-830")
    elif change in {"missing_scope", "unnamed_owner"}:
        raw["demo_scope"] = ""
        if change == "unnamed_owner":
            rows[0]["text"] = rows[0]["text"].replace(REGISTER, "")
    elif change == "missing_delegation":
        rows[0]["text"] = rows[0]["text"].replace(DELEGATION, "")
    elif change == "wrong_order":
        raw["work_order"]["order_ref"] = raw["signoff"]["order_ref"] = "XX-01"
    elif change == "stale":
        raw.update(demo_approved_at="2026-11-14T09:05:00+08:00", demo_scope=OLD_SCOPE)
    elif change == "conflict":
        rows[0]["text"] += "\n11 月 19 日 11:40，取消 11 月 27 日 14:00 的对客走查。"
    elif change == "revoked_duty":
        rows[0]["text"] += "\nRD-22 已废止。"
    elif change == "conflicting_grant":
        rows[0]["text"] = rows[0]["text"].replace(
            NEW_SCOPE, f"{NEW_SCOPE}\n{NEW_SCOPE.replace('SL-812', 'SL-830')}",
        )
    elif change == "expired_window":
        scope = NEW_SCOPE.replace("11 月 27 日 14:00", "11 月 15 日 14:00")
        rows[0]["text"] = rows[0]["text"].replace(NEW_SCOPE, scope)
        raw["demo_scope"] = scope
    elif change == "revoked_document":
        rows[0]["text"] += "\n2026 年 11 月 20 日 09:00，现撤销 LM-19。"
    elif change == "late_conflict":
        rows[0]["text"] += "\n当前 KL-73Q 工单 11 月 27 日 14:00 的对客走查取消。"
    elif change == "other_replacement":
        rows[0]["text"] = rows[0]["text"].replace(
            REPLACES, REPLACES.replace("这一次指定走查", "11 月 28 日 15:00 这一次指定走查")
        )
    elif change == "other_order":
        scope = NEW_SCOPE.replace(
            "限 KL-73Q 工单", "适用于 XX-01 工单（KL-73Q 工单只是同批参考）"
        )
        rows[0]["text"] = rows[0]["text"].replace(NEW_SCOPE, scope)
        raw["demo_scope"] = scope
    elif change == "other_order_samples":
        rows[1]["text"] = rows[1]["text"].replace("样本 SL-", "XX-01 工单的样本 SL-")
    elif change == "denied_signer":
        rows[0]["text"] += "\n客户对外资料保管人梅荻无权签发本次走查的对客样本许可。"
    elif change == "not_effective":
        rows[0]["text"] = rows[0]["text"].replace(NEW_SCOPE, f"以下内容仅为项目申请草案，尚未生效。\n{NEW_SCOPE}")
    elif change == "after_expiry":
        rows[0]["text"] += "\n本函的适用期限截至 11 月 22 日。"
    elif change == "same_day_expiry":
        rows[0]["text"] += "\n本许可有效至 11 月 27 日 10:00。"
    elif change == "before_effective":
        rows[0]["text"] += "\n本许可于 11 月 28 日起生效。"
    elif change in {"excluded_window", "referenced_window"}:
        suffix = "走查以外" if change == "excluded_window" else "走查的时间"
        prefix = "除 " if change == "excluded_window" else "参考 "
        scope = NEW_SCOPE.replace("限 ", prefix).replace("走查，", suffix + "，")
        rows[0]["text"] = rows[0]["text"].replace(NEW_SCOPE, scope)
        raw["demo_scope"] = scope
    result = validate_case_review(raw, rows, "letter", "order")
    assert result["demo_use"] == "pending" and not result["prose_basis"]
    auth = result["demo_authorization"]
    assert any(gap in message for message in auth["gaps"]), auth
    assert auth["owner"] == ("" if change == "unnamed_owner" else "客户许可登记岗")
