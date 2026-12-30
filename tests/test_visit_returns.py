"""New evidence can change the basis while leaving the visit intact."""

import pytest

from test_field_visits import ScriptedRunner, grant, intake, ok, open_client, payload, project, visit


@pytest.mark.parametrize("phrase", ["只登记这张完成", "只标记这张完成", "09:12 登记", "已通知对方来取。"])
def test_ordinary_note_is_not_a_system_trace(tmp_path, phrase):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "笔记", "text", phrase)["id"]
        page = visit(c, url)
        addition = intake(c, url, "补充", "text", phrase)["id"]
        base = visit(c, url, material=mid)
        linked = visit(c, url, **base["selection"], supplement=addition, passage="p-1")
        preview = ok(c.post(url + "/visit/preview", json={
            "selection": base["selection"], "revision": base["revision"], "observation": phrase}))
        for q in (page["suggestion"], linked["suggestion"], preview):
            assert not any(word in q["opening"] + q["gap"] for word in ("日志", "接收端", "实读", "系统", "写入"))


def test_plain_checklist_does_not_establish_automation_or_late_entries(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "登记", "csv", "座号,登记\nD3,待确认\nB1,完成")
        for anchor in ("row-2", "row-3"):
            q = visit(c, url, anchor=anchor)["suggestion"]
            assert not any(w in q["opening"] + q["gap"] + q["stop_condition"]
                           for w in ("系统", "自动化", "后来补的", "实际读取"))
        assert "待确认" in visit(c, url)["suggestion"]["opening"]


def test_two_recorded_events_can_still_change_the_question(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "记录", "text", "15:45 亮灯，15:49 写入结果。")
        page = visit(c, url)
        follow = ok(c.post(url + "/visit/preview", json={
            "selection": page["selection"], "revision": page["revision"],
            "observation": "15:41 写入结果，15:45 亮灯。"}))
        assert "之前" in page["suggestion"]["opening"]
        assert all(s in follow["opening"] for s in ("15:41", "15:45", "何时可见"))
        assert "同一" in follow["opening"]


def test_two_recorded_times_distinguish_receipt_from_acknowledgement(tmp_path):
    text = "07:04 自动触发，07:26 经办人在接收系统确认。"
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "当班记录", "text", text)
        page = visit(c, url)
        follow = ok(c.post(url + "/visit/preview", json={
            "selection": page["selection"], "revision": page["revision"], "observation": text}))
        for q in [page["suggestion"], follow]:
            assert all(word in q["opening"] for word in ("07:04", "07:26", "收到", "确认"))
            assert "写入" not in q["opening"] + q["gap"]


def test_text_pair_needs_a_human_premise_to_ask_about_aliases(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "记录", "csv", "位置,交班,批注\n北,08:10,08:20\n南,08:10,08:10")["id"]
        view = visit(c, url, material=mid, left="1", right="2", mode="text")
        q = view["suggestion"]
        assert all(value in q["opening"] for value in ("08:10", "08:20", "交班", "批注"))
        for k in ("opening", "alternative", "stop_condition", "gap"):
            assert not any(w in q[k] for w in ("别名", "拿错", "对应了不同对象", "记错", "日志"))
        paired = visit(c, url, material=mid, left="1", right="2", mode="identity")
        assert "别名" in paired["suggestion"]["opening"]
        assert "同一对象" in paired["why"]
        assert view["pair"] == paired["pair"]
        assert paired["selection"]["mode"] == "identity"
        ok(c.put(url + "/visit", json=payload(paired)))
        assert visit(c, url)["selection"] == paired["selection"]


def test_attach_without_rewriting_then_replace_and_withdraw(tmp_path):
    with open_client(tmp_path, ScriptedRunner()) as c:
        url = project(c)
        mid = intake(c, url, "选择", "csv", "柜位,数量\n南,0\n西,3")["id"]
        old = payload(visit(c, url, material=mid, anchor="row-3"), scope="只看副本", decision="deferred")
        old["words"].update(opening="能看使用前的检查单吗？", stop_condition="检查通过才可用")
        ok(c.put(url + "/visit", json=old))
        extra = intake(c, url, "现场", "text", "架位已满。\n\n未检查。\n\n仅清点。\n\n第四段未选。")["id"]
        grant(c, url, extra)
        checked = visit(c, url, **old["selection"], supplement=extra, passage="p-1")
        assert checked["suggestion"]["coverage"][-1]["inspected"] == ["p-1", "p-2", "p-3"]
        keep = dict(old, revision=checked["revision"], selection=checked["selection"], key="keep")
        ok(c.put(url + "/visit", json=keep))
    with open_client(tmp_path, ScriptedRunner()) as c:
        page = visit(c, url)
        new, prior = page["history"]
        assert new["case"] == prior["case"] and prior["supplement"] is None
        assert all(prior[k] == new[k] for k in (*old["words"], "decision", "scope", "reason"))
        assert new["supplement"] == {"material_id": extra, "version": 1, "anchor": "p-1"}
        assert new["coverage"][-1]["total"] == 4
        assert len(page["records"]) == 4
        grant(c, url, extra, False)
        assert c.post(url + "/visit/check", json={
            "revision": page["revision"], "selection": page["selection"]}).status_code == 409
        assert c.put(url + "/visit", json=dict(keep, key="stale")).status_code == 409
        assert visit(c, url)["history"][0]["hidden"]
        grant(c, url, extra)
        assert visit(c, url)["history"][0]["hidden"]
        replacement = intake(c, url, "现场", "text", "重新清点。", extra)
        assert c.get(url + "/visit", params=checked["selection"]).status_code == 409
        fresh = visit(c, url, **old["selection"], supplement=replacement["id"], passage="p-1")
        assert fresh["suggestion"]["supplement"]["version"] == 2


def test_expired_supplement_keeps_manual_primary_and_comparison(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "场次", "csv", "编号,台前,台后\nI,白,白\nII,青,赤\nIII,青,青")["id"]
        extra = intake(c, url, "备注", "text", "尚未找到。")["id"]
        base = dict(material=mid, anchor="row-3", left="1", right="2", mode="text")
        previous = visit(c, url, **base, supplement=extra, passage="p-1")
        ok(c.put(url + "/visit", json=payload(previous, scope="只看第二场")))
        intake(c, url, "备注", "text", "发现一份草稿。", extra)
    with open_client(tmp_path) as c:
        page = visit(c, url)
        assert page["selection"] == base
        assert page["suggestion"]["comparison"] == previous["suggestion"]["comparison"]
        assert not page["suggestion"]["supplement"]
        assert page["current"]["supplement"]["material_id"] == extra
        assert c.get(url + "/visit", params=previous["selection"]).status_code == 409
