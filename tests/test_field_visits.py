from fastapi.testclient import TestClient
import pytest

from fieldwork.web import create_app
from test_fieldwork_diagnosis import ScriptedRunner, grant, intake, ok, project


CSV = """编号,归还,状态,验收,收班划掉
W1,户外,绿,通过,否
W2,户外,绿,待验,是
W3,户外,绿,待验,是
W4,户外,绿,待验,是"""


def open_client(root, runner=None):
    return TestClient(create_app(root, diagnosis_runner=runner), base_url="http://127.0.0.1")


def visit(client, url, **params):
    return ok(client.get(url + "/visit", params=params))


def payload(page, key="write1", **overrides):
    return dict(key=key, revision=page["revision"], selection=page["selection"],
                words={k: page["suggestion"][k] for k in
                       ("role", "opening", "alternative", "stop_condition", "keep", "gap")},
                decision="needed", reason="这笔可以改变决定", observation="") | overrides


def test_offline_visit_is_revisioned_and_independent(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        draft = ok(c.get(url))["draft"]
        assert visit(c, url)["suggestion"] is None
        mid = intake(c, url, "回库", "csv", CSV)["id"]
        page = visit(c, url)
        assert page["suggestion"]["case"] == {"material_id": mid, "anchor": "row-3", "version": 1}
        assert page["suggestion"]["coverage"][0]["total"] == 4
        assert page["records"][0]["cells"][0]["value"] == "W2"
        assert page["records"][1]["anchor"] == "row-2"
        other = visit(c, url, material=mid, anchor="row-5")
        assert "W4" in other["suggestion"]["opening"]
        body = payload(other)
        body["words"]["opening"] = "我想看那一刻的验收日志。"
        saved = ok(c.put(url + "/visit", json=body))
        assert ok(c.put(url + "/visit", json=body)) == saved
        assert c.put(url + "/visit", json=body | {"reason": "改动"}).status_code == 409
        assert c.put(url + "/visit", json=payload(page, "stale")).status_code == 409
        assert c.post(url + "/visit/check", json={"revision": page["revision"]}).status_code == 409
        assert ok(c.get(url))["draft"] == draft
    with open_client(tmp_path) as c:
        reopened = visit(c, url)
        assert reopened["current"]["opening"] == body["words"]["opening"]
        assert reopened["records"][0]["anchor"] == "row-5"
        correction = intake(c, url, "补记", "text", "划掉是根据验收结果事后回填的。只有销售有原始询单。")
        changed = visit(c, url)
        assert changed["changed"] and changed["current"] == reopened["current"]
        revised = visit(c, url, material=mid, anchor="row-5", supplement=correction["id"], passage="p-1")
        assert "销售" in revised["suggestion"]["role"]
        assert "原始" in revised["suggestion"]["opening"]
        assert revised["suggestion"]["case"] == reopened["current"]["case"]
        ok(c.put(url + "/visit", json=payload(revised, "second", decision="deferred",
                                             observation="划除不是第二次独立观察。")))
        result = visit(c, url)
        assert len(result["history"]) == 2
        assert result["current"]["previous_revision"] == 1
        assert result["current"]["decision"] == "deferred"
        assert result["current"]["observation"].startswith("划除")
        assert result["history"][1]["opening"] == body["words"]["opening"]
        assert ok(c.get(url))["draft"] == draft


def test_stale_withdrawn_replaced_and_foreign_samples(tmp_path):
    with open_client(tmp_path, ScriptedRunner()) as c:
        url = project(c)
        private = intake(c, url, "私密", "text", "仅此一次保密事件")["id"]
        grant(c, url, private)
        old = visit(c, url)
        ok(c.put(url + "/visit", json=payload(old)))
        old = visit(c, url)
        grant(c, url, private, False)
        assert c.post(url + "/visit/check", json={"revision": old["revision"]}).status_code == 409
        assert c.put(url + "/visit", json=payload(old, "late")).status_code == 409
        assert visit(c, url)["suggestion"] is None
        assert "保密事件" not in str(visit(c, url))
        assert c.get(url + "/visit", params={"material": private}).status_code == 409
        foreign = intake(c, project(c, "Other"), "outside", "text", "never")["id"]
        assert c.get(url + "/visit", params={"material": foreign}).status_code == 409
        mid = intake(c, url, "回库", "csv", CSV)["id"]
        page = visit(c, url)
        assert c.post(url + "/materials", json=dict(title="bad", kind="csv", content="x,x\n1,2",
                                                    replaces=mid)).status_code == 422
        assert page["revision"] == visit(c, url)["revision"]
        swapped = CSV.replace("通过", "TEMP").replace("待验", "通过", 1).replace("TEMP", "待验")
        replacement = intake(c, url, "回库", "csv", swapped, mid)
        assert c.put(url + "/visit", json=payload(page, "old")).status_code == 409
        new = visit(c, url)
        assert new["suggestion"]["case"] == {"material_id": replacement["id"], "version": 2, "anchor": "row-2"}
        assert c.get(url + "/visit", params={"material": mid}).status_code == 409
        assert c.get(url + "/visit", params={"material": replacement["id"], "anchor": "calc-count-0"}).status_code == 409


@pytest.mark.parametrize("note", [
    "16:42 首次完成，员工压住消息，16:51 补记返工，17:08 取走。",
    "16:41 写入返工，16:42 首次完成，未查接收端读取。",
    "返工登记时间不明，当天顺利取走。",
    "同笔发送日志确认当次实读，记录了拦截动作。",
    "只在副本重放，模拟拦下了通知。",
])
def test_text_only_visit_never_promotes_a_signal_to_a_read(tmp_path, note):
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "交付", "text", note + "\n\n后记")
        page = visit(c, url)
        assert page["records"][0]["text"] == note
        assert page["suggestion"]["coverage"][0]["inspected"] == ["p-1"]
        assert "实读" in page["suggestion"]["limit"]
        assert "副本" in page["suggestion"]["stop_condition"]
        assert page["suggestion"]["case"]["anchor"] == "p-1"


def test_observation_preview_cannot_rewrite_a_choice_or_send_to_model(tmp_path):
    runner = ScriptedRunner()
    with open_client(tmp_path, runner) as c:
        url = project(c)
        intake(c, url, "回库", "csv", CSV)
        page = visit(c, url)
        saved = payload(page)
        ok(c.put(url + "/visit", json=saved))
        opened = visit(c, url)
        body = {"revision": opened["revision"], "selection": opened["selection"],
                "observation": "只有销售保存询单，清单是事后回填。"}
        suggested = ok(c.post(url + "/visit/preview", json=body))
        assert "销售" in suggested["role"] and "原始" in suggested["opening"]
        assert visit(c, url) == opened and not runner.calls
        intake(c, url, "更正", "text", "这是另一笔。")
        assert c.post(url + "/visit/preview", json=body).status_code == 409
        assert visit(c, url)["current"] == opened["current"]


def test_modified_action_header_and_separate_explanation_paragraphs(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        table = CSV.replace("收班划掉", "当晚被手工划掉").replace("待验", "通过")
        mid = intake(c, url, "盘点", "csv", table)["id"]
        assert visit(c, url)["suggestion"]["case"]["anchor"] == "row-3"
        correction = intake(c, url, "补充说明", "text",
                            "关于手写清单\n\n第二个字段是我事后按第一栏逐笔抄的，两列不能当两项独立观察。"
                            "\n\n接单员能导出顾客原始需求。现场只能拿副本演练。")
        supplemented = visit(c, url, material=mid, anchor="row-3", supplement=correction["id"], passage="p-1")
        assert supplemented["suggestion"]["role"] == "接单员"
        assert supplemented["suggestion"]["coverage"][1]["inspected"] == ["p-1", "p-2", "p-3"]
        assert [r["anchor"] for r in supplemented["records"][-3:]] == ["p-1", "p-2", "p-3"]
        assert "原始" in supplemented["suggestion"]["opening"]


@pytest.mark.parametrize("restriction", ["仅允许在副本演示，从未试过。", "演练者虚构", "首次见面。"])
def test_restrictions_do_not_create_historical_events(tmp_path, restriction):
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "初访", "text", restriction)
        q = visit(c, url)["suggestion"]
        for key in ("role", "opening", "alternative", "stop_condition", "gap", "keep"):
            assert not any(x in q[key] for x in ("的试验", "历史交易", "现行人工", "真实处理", "副本只验证了"))


@pytest.mark.parametrize("delta", [-1, 1])
def test_unfamiliar_numeric_pair_one_outlier_with_contrast(tmp_path, delta):
    with open_client(tmp_path) as c:
        url = project(c)
        table = f"批号,柜位,应到,实点\nB3,南,8,8\nB9,北,4,{4+delta}\nB4,北,7,7\nB5,南,2,2"
        mid = intake(c, url, "补货", "csv", table)["id"]
        for page in (visit(c, url), visit(c, url, material=mid, left="2", right="3")):
            q = page["suggestion"]
            assert q["case"]["anchor"] == "row-3" and q["comparison"]["anchor"] == "row-4"
            assert "B9" in q["opening"] and "应到" in q["opening"] and "实点" in q["opening"]
            assert ("少 1" if delta < 0 else "多 1") in q["opening"]
            assert "同" in page["why"] and "谁" in q["opening"]
            assert "规则" not in q["opening"] and "自动化" not in q["stop_condition"]
        assert c.get(url + "/visit", params=dict(material=mid, left="0", right="0")).status_code == 422
        body = payload(page, scope="只看副本，不改原单")
        ok(c.put(url + "/visit", json=body))
        extra = intake(c, url, "备注", "text", "尚未演示，只有前台留着原始记录。")
        checked = visit(c, url)
        assert checked["current"]["scope"] == body["scope"]
        assert checked["incoming"] == [extra["id"]]
        paired = visit(c, url, **checked["selection"], supplement=extra["id"], passage="p-1")
        assert paired["suggestion"]["case"] == q["case"]
        assert paired["suggestion"]["comparison"] == q["comparison"]


def test_numeric_pair_requires_actual_values_and_never_merges_repeated_ids(tmp_path):
    with open_client(tmp_path) as c:
        url = project(c)
        body = "x,y,z,k\nT,3,3,8\nT,,4,3\nT,1.2,1.1,8\nT,6,6,2"
        mid = intake(c, url, "Sample", "csv", body)["id"]
        view = visit(c, url, material=mid, left="1", right="2")
        assert view["suggestion"]["case"]["anchor"] == "row-4"
        assert "少 0.1" in view["suggestion"]["opening"]
        assert "3 / 4" in view["why"]
        assert view["suggestion"]["comparison"]["anchor"] == "row-2"
        assert c.get(url + "/visit", params=dict(material=mid, left="1", right="5")).status_code == 422


@pytest.mark.parametrize("write,focus", [("16:51", "之前"), ("16:41", "可见"), ("", "写入时间")])
def test_prompt_distinguishes_write_from_trigger_without_asserting_a_read(tmp_path, write, focus):
    with open_client(tmp_path) as c:
        url = project(c)
        intake(c, url, "交接", "text", f"16:42 首次亮灯。{write} 首次写入标记。17:08 交付。")
        q = visit(c, url)["suggestion"]
        assert "16:42" in q["opening"] and focus in q["opening"]
        assert "已实读" not in q["opening"]
