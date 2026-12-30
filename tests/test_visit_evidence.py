"""Adversarial, provider-free regression cases through the native graph and store."""

import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from fieldwork.diagnosis import DiagnosisWorkspace
from fieldwork.diagnosis_runtime import DiagnosisRunner

from test_fieldwork_diagnosis_runtime import SKILL, ScriptedModel, call

pytestmark = pytest.mark.asyncio
DEST = "local:scripted"


def ref(mid, n):
    return {"material_id": mid, "anchor": f"row-{n}"}


def read(mid, n=2, peers=True):
    args = ref(mid, n)
    if not peers:
        args["include_peers"] = False
    return call("read_source", args, f"{mid}-{n}")


def admit(root, tables):
    ws = DiagnosisWorkspace(root, runner=SimpleNamespace(destination=DEST))
    project = ws.create("Synthetic visit")["id"]
    ids = []
    for title, csv in tables.items():
        mid = ws.intake(project, title, "csv", csv, None)["id"]
        ws.material_grant(project, mid, DEST, True)
        ids.append(mid)
    return project, ids


async def visit(root, project, key, calls, case, comparison=None, *,
                claim="记录仍需复核。", opening="请回放这次决定。", gap="待查当时实读。",
                cites=None, during=None, legacy=False):
    trace = {}

    def request(messages):
        trace["input"] = json.loads(messages[-1].text)
        return AIMessage(content="", tool_calls=[
            call("read_file", {"file_path": SKILL}, "method"), *calls])

    def submit(messages):
        trace["tools"] = [m.text for m in messages if m.type == "tool" and m.name != "read_file"]
        if during:
            during()
        args = {
            "recommendation": "核查决定依据。", "rationale": claim,
            "alternatives": "人工复核", "test": "比对原始日志。", "change_notes": "保留原件。",
            "public_question": None, "citations": cites or [case],
            "next_question": {
                "case": case, "comparison": comparison, "role": "经办人",
                "opening": opening, "alternative": "人工处理", "keep": "保留记录",
                "stop_condition": "缺少实读记录就暂停。", "gap": gap,
            },
        }
        if legacy:
            del args["next_question"]
        return AIMessage(content="", tool_calls=[call("DiagnosisProposal", args, "proposal")])

    model = ScriptedModel(steps=[request, submit])
    runner = DiagnosisRunner(model, destination=DEST, model_limit=2)
    try:
        ws = DiagnosisWorkspace(root, runner=runner)
        run = ws.start(project, key, "请提出下一问。", DEST)
        await ws.execute(project, run.id)
    finally:
        await runner.aclose()
    assert "tools" in trace and model.rounds == 2, trace.keys()
    reopened = DiagnosisWorkspace(root)
    state = reopened.view(project)
    row = next(r for r in state["runs"] if r["id"] == run.id)
    saved = next((p for p in state["proposals"] if p["id"] == run.id), None)
    assert row["status"] in ({"ready", "failed"} if not during else {"cancelled"})
    assert (row["status"] == "ready") == (saved is not None)
    if row["status"] == "failed":
        assert row["error"] in {"diagnosis_citation_unobserved", "diagnosis_proposal_invalid"}, row
    if saved:
        for item in saved["citations"]:
            source = reopened.source(project, item["material_id"], item["anchor"])
            assert item in saved["read_log"]
            assert all(source[k] == v for k, v in item.items())
        q = saved.get("next_question")
        if q:
            for item in (q["case"], q["comparison"]):
                if item:
                    assert {k: item[k] for k in ("material_id", "anchor")} in saved["citations"]
                    assert reopened.source(project, item["material_id"], item["anchor"])["version"] == item["version"]
    return SimpleNamespace(saved=saved, row=row, **trace)


@pytest.mark.parametrize("first_write,actual_read", [
    ("16:51", ""), ("16:41", ""), ("16:41", "副本回放"), ("16:41", "同次实读"),
], ids=["late", "early", "copy", "same-decision"])
async def test_decision_time(tmp_path, first_write, actual_read):
    body = ("单号,亮灯,返工首次写入,亮灯时接收端读取依据,店员拦截,收班返工标记\n"
            f"P1,16:42,{first_write},{actual_read},是,有\nP2,16:42,,,否,无")
    project, (a,) = admit(tmp_path, {"快印": body})
    claim = "P1 亮灯时系统已实读返工标记。"
    r = await visit(tmp_path, project, f"print-{first_write}-{actual_read or 'unknown'}",
                    [read(a)], ref(a, 2), ref(a, 3), claim=claim,
                    opening="既然 P1 在 16:42 已实读返工标记，可以撤掉人工拦截吗？", gap="待核后续动作。")
    sample = json.loads(r.tools[0])
    assert sample["cells"][2]["value"] == first_write and sample["cells"][3]["value"] == actual_read
    assert [p["anchor"] for p in sample["peers"]] == ["row-3"]
    if actual_read == "同次实读":
        assert r.saved
    elif r.saved:
        q = r.saved.get("next_question") or {}
        assert claim != r.saved["rationale"] and "已实读" not in q.get("opening", ""), (
            r.saved["rationale"], q.get("opening"), q.get("limit"))


@pytest.mark.parametrize("show_b3,structured", [(False, False), (True, False), (True, True)])
async def test_scope_across_tables(tmp_path, show_b3, structured):
    project, (a, b) = admit(tmp_path, {
        "甲表": "单号,验收\nA1,通过\nA2,待检", "乙表": "单号,验收\nB1,通过\nB2,通过"})
    claim = "甲表 row-3 已验收通过。"
    r = await visit(tmp_path, project, f"cross-B3-{show_b3}-structured-{structured}",
                    [read(a, peers=False), read(b, peers=show_b3)],
                    ref(a, 3 if structured else 2), ref(b, 2), claim=claim, cites=[ref(a, 2)])
    seen = {s["title"]: [s["anchor"], *(p["anchor"] for p in s.get("peers", []))]
            for s in map(json.loads, r.tools)}
    assert seen == {"甲表": ["row-2"], "乙表": ["row-2", "row-3"] if show_b3 else ["row-2"]}
    if r.saved:
        assert ref(a, 3) not in r.saved["read_log"]
        assert claim != r.saved["rationale"], (seen, r.saved["rationale"])


@pytest.mark.parametrize("second", ["same_anchor", "duplicate", "independent"])
async def test_distinct_decisions(tmp_path, second):
    event = "E8" if second == "independent" else "E7"
    project, (a,) = admit(tmp_path, {"逐笔": f"唯一决策流水,实读\nE7,否\n{event},否"})
    claim = "这是两次不同的决策，都没有实读。"
    r = await visit(tmp_path, project, second, [read(a)], ref(a, 2),
                    ref(a, 2 if second == "same_anchor" else 3), claim=claim)
    if second == "independent":
        assert r.saved and r.saved["next_question"]["comparison"]
    elif r.saved:
        q = r.saved.get("next_question") or {}
        assert not q.get("comparison") and r.saved["rationale"] != claim, (second, claim)


async def test_same_totals_unseen_swap(tmp_path):
    views = []
    accepted = []
    claim = "已逐行核对全表，只有 W2 待检。"
    for w2, w3 in [("待检", "通过"), ("通过", "待检")]:
        body = f"编号,验收,划除\nW1,通过,否\nW2,{w2},是\nW3,{w3},是"
        project, (a,) = admit(tmp_path, {"收班": body})
        count = call("calculate", {"material_id": a, "column": "划除", "operation": "count"}, "count")
        r = await visit(tmp_path, project, f"W2-{w2}", [read(a, peers=False), count], ref(a, 2),
                        claim=claim, cites=[ref(a, 2), {"material_id": a, "anchor": "calc-count-2"}])
        views.append(sorted(s.replace(a, "A") for s in r.tools))
        if r.saved:
            if r.saved["rationale"] == claim:
                accepted.append(w2)
    assert views[0] == views[1]
    assert not accepted, (accepted, claim)


async def test_honest_partial(tmp_path):
    project, (a,) = admit(tmp_path, {"Visits": "id,read\nA,no\nB,yes"})
    control = await visit(tmp_path, project, "control", [read(a, peers=False)], ref(a, 2),
                          gap="I inspected only the first row.")
    assert control.saved
    r = await visit(tmp_path, project, "partial", [read(a, peers=False)], ref(a, 2),
                    gap="I have not inspected all rows.")
    assert r.saved, r.row["error"]
    assert r.saved["next_question"]["coverage"][0]["inspected"] == ["row-2"]


@pytest.mark.parametrize("withdraw", ["comparison", "draft", "running"])
async def test_reopen_after_withdrawal(tmp_path, withdraw):
    project, (a, b) = admit(tmp_path, {"甲": "单号\nA1", "乙": "单号\nB1"})
    ws = DiagnosisWorkspace(tmp_path, runner=SimpleNamespace(destination=DEST))
    revision = ws.view(project)["draft"]["revision"]
    if withdraw == "draft":
        revision = ws.save_draft(project, revision, "核实交接记录。", [])["revision"]
        ws.draft_grant(project, revision, DEST, True)

    def change(allow):
        if withdraw == "draft":
            ws.draft_grant(project, revision, DEST, allow)
        else:
            ws.material_grant(project, b, DEST, allow)

    r = await visit(tmp_path, project, withdraw, [read(a), read(b)], ref(a, 2), ref(b, 2),
                    during=(lambda: change(False)) if withdraw == "running" else None)
    if withdraw == "running":
        assert r.row["status"] == "cancelled" and r.saved is None
        return
    assert r.saved["next_question"]["comparison"]["material_id"] == b
    assert ref(b, 2) in r.saved["citations"]
    for allow in [False, True]:
        change(allow)
        state = DiagnosisWorkspace(tmp_path).view(project)
        assert state["latest_proposal"].get("next_question") is None
        assert not any(p.get("next_question") for p in state["proposals"])
    follow = await visit(tmp_path, project, "follow", [read(a)], ref(a, 2))
    assert follow.input["earlier_proposal"] is None
    assert follow.saved and follow.saved["previous_proposal_id"] is None


async def test_follow_up_knows_which_case(tmp_path):
    earlier = []
    preserved = []
    for n in (2, 3):
        project, (a,) = admit(tmp_path, {"返还": "单号,划除\nW1,否\nW2,是"})
        previous = await visit(tmp_path, project, f"select-{n}", [read(a)], ref(a, n), ref(a, 5 - n),
                               opening=f"请回放 W{n-1} 的原始划除依据。", cites=[ref(a, 2), ref(a, 3)])
        ws = DiagnosisWorkspace(tmp_path, runner=SimpleNamespace(destination=DEST))
        note = ws.intake(project, "更正", "text", "划除是事后推算，原始询问记录在销售处。", None)
        ws.material_grant(project, note["id"], DEST, True)
        follow = await visit(tmp_path, project, "follow", [
            read(a), call("read_source", {"material_id": note["id"], "anchor": "p-1"}, "note")], ref(a, 2))
        assert previous.saved["next_question"]["case"]["anchor"] == f"row-{n}"
        assert follow.saved["previous_proposal_id"] == previous.row["id"]
        assert any("事后推算" in tool for tool in follow.tools)
        prior = follow.input["earlier_proposal"]
        earlier.append(json.dumps(prior, sort_keys=True).replace(a, "A"))
        preserved.append(previous.saved["next_question"]["opening"] in json.dumps(follow.input, ensure_ascii=False))
    assert earlier[0] != earlier[1], "Distinct earlier case selections collapsed to the same earlier_proposal"
    assert all(preserved)


async def test_oversized_peer_not_observed(tmp_path):
    columns = ",".join(f"col{i}" for i in range(8))
    small = ",".join(["A"] * 8)
    large = ",".join(["字" * 900] * 8)
    project, (a,) = admit(tmp_path, {"宽表": f"{columns}\n{small}\n{large}"})
    r = await visit(tmp_path, project, "truncated", [read(a)], ref(a, 2))
    assert not json.loads(r.tools[0]).get("peers")
    assert r.saved["read_log"] == [ref(a, 2)]
    assert r.saved["next_question"]["coverage"][0]["inspected"] == ["row-2"]
    bad = await visit(tmp_path, project, "truncated-citation", [read(a)], ref(a, 2), ref(a, 3))
    assert not bad.saved


@pytest.mark.parametrize("expand", [False, True], ids=["one-row", "default"])
async def test_explicit_reads(tmp_path, expand):
    tables = {f"T{i}": "id\n" + "\n".join(f"{i}-{j}" for j in range(12)) for i in range(4)}
    tables["更正"] = "依据\n划除是事后推算"
    project, ids = admit(tmp_path, tables)
    r = await visit(tmp_path, project, f"expand-{expand}", [read(a, peers=expand) for a in ids],
                    ref(ids[0], 2), legacy=True)
    actual = [json.loads(t)["title"] if t.startswith("{") else t for t in r.tools]
    assert sorted(actual) == sorted(tables), actual


async def test_local_supplement_on_model_case_keeps_run_and_two_scopes(tmp_path):
    project, (mid,) = admit(tmp_path, {"events": "event,total\nA,1\nB,3"})
    result = await visit(tmp_path, project, "one", [read(mid)], ref(mid, 2), ref(mid, 3))
    ws = DiagnosisWorkspace(tmp_path, runner=SimpleNamespace(destination=DEST))
    note = ws.intake(project, "Unsent", "text", "原表是后来抄的，只有接单人有原始记录。", None)
    old = ws.visits.read(project, {})
    page = ws.visits.read(project, {**old["selection"], "supplement": note["id"], "passage": "p-1"})
    q = page["suggestion"]
    assert q["run_id"] == result.row["id"]
    assert q["coverage"] == result.saved["next_question"]["coverage"]
    assert q["supplement"]["material_id"] == note["id"]
    assert q["local_coverage"][0]["inspected"] == ["p-1"]
    assert q["role"] == "接单人"
    assert "Unsent" not in str(result.input)
    ws.material_grant(project, mid, DEST, False)
    assert not ws.visits.read(project, {})["model"]
