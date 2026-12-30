"""Operator-only, offline comparisons against synthetic CSV evidence."""

import json
from pathlib import Path
import sqlite3

import pytest

from test_field_visits import CSV, grant, intake, ok, open_client, payload, project, ScriptedRunner, visit


def test_operator_text_contrast_and_selection_survive_follow_up_and_restart(tmp_path):
    table = (Path(__file__).parents[1] / "examples/fieldwork/next-question/labels.csv").read_text()
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "核对记录", "csv", table)["id"]
        chosen = dict(material=mid, left="2", right="3", mode="text")
        page = visit(c, url, **chosen)
        q = page["suggestion"]
        assert q["origin"] == "local" and q["case"]["anchor"] == "row-7"
        assert q["comparison"]["anchor"] == "row-5"
        assert all(x in q["opening"] for x in ("K3", "标签", "A17", "扫描号", "A26", "做决定"))
        assert "操作人" in page["why"] and "8 / 8" in page["why"] and "1 行" in page["why"]
        assert page["pair"]["different"] == ["row-7"] and page["pair"]["excluded"] == []
        assert page["pair"]["comparable"] == q["coverage"][0]["inspected"]
        assert page["selection"] == dict(chosen, anchor="row-7")
        other = visit(c, url, **chosen, anchor="row-5")
        assert other["suggestion"]["comparison"] == q["case"]
        assert "A16" in other["suggestion"]["opening"] and "相同" in other["suggestion"]["opening"]
        extra = intake(c, url, "补件", "text", "只有副本可以核对。")
        follow = visit(c, url, **page["selection"], supplement=extra["id"], passage="p-1")
        assert follow["pair"] == page["pair"] and follow["suggestion"]["comparison"] == q["comparison"]
        assert "8 / 8" in follow["why"]
        body = payload(follow, scope="只看副本")
        body["words"]["opening"] = "手写问题"
        ok(c.put(url + "/visit", json=body))
    with open_client(tmp_path) as c:
        result = visit(c, url)
        assert result["selection"] == follow["selection"] and result["pair"] == page["pair"]
        assert result["current"]["opening"] == "手写问题"
        assert result["current"]["scope"] == "只看副本" and result["incoming"] == []


def test_numeric_looking_identifiers_are_distinct_until_quantity_is_selected(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "抄录", "csv", "x,y\n000,0\n003,3\n 0 ,0\n ,0\n3,\n4,4")["id"]
        assert "left" not in visit(c, url)["selection"]
        pair = dict(material=mid, left="0", right="1")
        text = visit(c, url, **pair, mode="text")
        assert text["pair"]["different"] == ["row-2", "row-3"]
        assert text["pair"]["comparable"] == ["row-2", "row-3", "row-4", "row-7"]
        assert text["pair"]["excluded"] == ["row-5", "row-6"]
        assert "4 / 6" in text["why"]
        pick = visit(c, url, **pair, mode="text", anchor="row-3")
        assert "「003」" in pick["suggestion"]["opening"] and "「3」" in pick["suggestion"]["opening"]
        missing = visit(c, url, **pair, mode="text", anchor="row-5")
        assert "空白" in missing["suggestion"]["opening"] and missing["suggestion"]["comparison"] is None
        quantity = visit(c, url, **pair, mode="quantity")
        assert quantity["pair"]["different"] == [] and quantity["pair"]["excluded"] == text["pair"]["excluded"]
        assert "两数相同" in quantity["suggestion"]["opening"]
        assert "差值不同的一笔" not in quantity["suggestion"]["opening"]
        assert quantity["suggestion"]["comparison"] is None
        legacy = visit(c, url, **pair)
        assert "mode" not in legacy["selection"] and "操作人选定" not in legacy["why"]
        ok(c.put(url + "/visit", json=payload(legacy)))
        assert visit(c, url)["selection"] == legacy["selection"]
        for kwargs in (dict(mode="bogus"), dict(mode="text", right="0"), dict(mode="text", left="01")):
            assert c.get(url + "/visit", params=pair | kwargs).status_code == 422
        assert c.get(url + "/visit", params={"material": mid, "mode": "text"}).status_code == 422


@pytest.mark.parametrize("data,different,excluded,phrase", [
    ("甲 , 甲\n0,0\n,0", [], ["row-4"], "相同"),
    (" ,0\n, \n1,", [], ["row-2", "row-3", "row-4"], "空白"),
    ("Ab,ab\nA 1,A1", ["row-2", "row-3"], [], "写法不同"),
])
def test_text_compare_does_not_invent_a_counterexample(tmp_path, data, different, excluded, phrase):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "双录", "csv", "甲栏,乙栏\n" + data)["id"]
        page = visit(c, url, material=mid, left="0", right="1", mode="text")
        assert page["pair"]["different"] == different and page["pair"]["excluded"] == excluded
        assert page["suggestion"]["comparison"] is None and len(page["records"]) == 1
        assert phrase in page["suggestion"]["opening"]
        if not different:
            assert "别名" not in page["suggestion"]["opening"] and "错拿" not in page["suggestion"]["opening"]


def test_long_text_shows_disagreement_and_keeps_full_cells_readable_and_savable(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        prefix = "1" * 980
        table = "一" * 80 + "," + "二" * 80 + f"\n{prefix}A,{prefix}B\nX,X"
        mid = intake(c, url, "长值", "csv", table)["id"]
        page = visit(c, url, material=mid, left="0", right="1", mode="text")
        assert all(x in page["suggestion"]["opening"] for x in ("A", "B", "…"))
        assert page["records"][0]["cells"][0]["value"] == prefix + "A"
        ok(c.put(url + "/visit", json=payload(page, reason=page["why"])))


def test_renamed_columns_reordered_rows_and_changed_values(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        rows = ["J3,I,蓝,蓝", "J2,II,乙,乙", "J1,II,甲,甲别名", "J4,II,丙,"]
        for i in range(len(rows)):
            mid = intake(c, url, f"双录{i}", "csv", "序,组,丙,丁\n" + "\n".join(rows))["id"]
            view = visit(c, url, material=mid, left="3", right="2", mode="text")
            assert [r["cells"][0]["value"] for r in view["records"]] == ["J1", "J2"]
            assert "甲别名" in view["suggestion"]["opening"]
            rows = rows[1:] + rows[:1]
        numeric = visit(c, url, material=mid, left="3", right="2", mode="quantity")
        assert numeric["pair"]["comparable"] == []
        assert numeric["suggestion"]["comparison"] is None
        assert "缺少可比数值" in numeric["suggestion"]["opening"]
        changed = visit(c, url, material=mid, left="1", right="2", mode="text")
        assert changed["pair"]["different"] == ["row-2", "row-3", "row-4", "row-5"]
        assert changed["suggestion"]["opening"] != view["suggestion"]["opening"]


@pytest.mark.parametrize("left,right", [("003", "3"), ("3.0", "3"), ("+3", "3"), ("-0", "0")])
def test_automatic_subtraction_cannot_hide_a_spelling_change(tmp_path, left, right):
    with open_client(tmp_path) as c:
        url = project(c)
        mid = intake(c, url, "记录", "csv", f"X,Y\n{left},{right}\n1,1\n5,6")["id"]
        assert "left" not in visit(c, url)["selection"]
        text = visit(c, url, material=mid, left="0", right="1", mode="text")
        assert text["pair"]["different"] == ["row-2", "row-4"]
        assert text["suggestion"]["comparison"]["anchor"] == "row-3"
        quantity = visit(c, url, material=mid, left="0", right="1", mode="quantity")
        assert quantity["pair"]["different"] == ["row-4"]


def test_old_three_revision_project_does_not_claim_existing_sources_are_new(tmp_path):
    with open_client(tmp_path, ScriptedRunner()) as c:
        url = project(c)
        intro = intake(c, url, "初访", "text", "现场约定")["id"]
        mid = intake(c, url, "清单", "csv", CSV)["id"]
        for n in range(3):
            page = visit(c, url, material=mid, anchor=f"row-{n+2}")
            ok(c.put(url + "/visit", json=payload(page, f"old{n}")))
    with sqlite3.connect(tmp_path / "diagnosis/workspace.sqlite") as db:
        for revision, raw in db.execute("SELECT revision, note FROM diagnosis_visit").fetchall():
            note = json.loads(raw)
            note.pop("inventory")
            db.execute("UPDATE diagnosis_visit SET note=? WHERE revision=?", (json.dumps(note), revision))
    with open_client(tmp_path, ScriptedRunner()) as c:
        old = visit(c, url)
        assert old["serial"] == 3 and old["incoming"] == []
        assert intro in old["available"] and old["current"]["case"]["anchor"] == "row-4"
        grant(c, url, intro)
        grant(c, url, intro, False)
        ok(c.put(url + "/visit", json=payload(visit(c, url), "baseline")))
        grant(c, url, intro)
        assert visit(c, url)["incoming"] == []
        intake(c, url, "另版", "text", "换版", intro)
        extra = intake(c, url, "补件", "text", "新观察")
        assert visit(c, url)["incoming"] == [extra["id"]]
