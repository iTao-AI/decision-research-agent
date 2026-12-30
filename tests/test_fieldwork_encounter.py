"""Scripted examples test what reaches a two-call model and what survives readback."""

import json

from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
import pytest

from fieldwork.diagnosis import DiagnosisWorkspace
from fieldwork.diagnosis_runtime import DiagnosisRunner
from test_fieldwork_diagnosis_runtime import SKILL, ScriptedModel, call, proposal


class BoundModel(ScriptedModel):
    question_fields: dict = {}

    def bind_tools(self, tools, **kwargs):
        result = super().bind_tools(tools, **kwargs)
        tool = next(t for t in tools if t.name == "DiagnosisProposal")
        schema = convert_to_openai_tool(tool)["function"]["parameters"]
        self.question_fields = schema["properties"]["next_question"]["anyOf"][0]["properties"]
        return result


# Same entry, two decisions. The handover note settles what was recorded.
# It cannot tell us how the old card was made or what the photo actually shows.
CARDS = ("编号,交接,制卡记录\nN4,完成,馆员手写后复核\n"
         "N7,完成,新机套印索书号，交接单记号码完整可见，制卡员留有同册旧卡和交接照片")

# Sample answers supplied by the script. The runner must leave their language intact.
EXAMPLES = [
    (
        "能否只按编号放行戏服？",
        "编号,交付,现场记录\nT2,正确,按单交付\nT9,正确,配衣员发现拿错后换回了戏服，留有试装照",
        "拿错", "当时换回戏服的配衣员", "T9 那次，您怎么发现戏服拿错了？",
        "记录写明配衣员发现了差错，交付结果本身区分不了两笔。",
        "核实配衣员提到的线索在放行前是否可用，先验证编号能否区分两件戏服。",
        "编号可能没错，是实物细节暴露了问题。",
        "若靠编号以外的细节才认出，暂停只按编号放行。",
        "保留交付前由配衣员看实物的机会。",
        "尚不清楚识别线索。再请制衣师核对出借前的记录。",
    ),
    (
        "能否提前发现这类差错？",
        "编号,交付,现场记录\nT9,正确,配衣员凭袖口红线换回了戏服，制衣师保留出借前的工艺卡\nT2,正确,按单交付",
        "红线", "保留工艺卡的制衣师", "T9 出借前的工艺卡上写了袖口那根红线吗？",
        "配衣员已经说明了线索，制衣师手里的卡能核对是否事先有记录。",
        "核对工艺卡当时的版本。若有该特征，再用副本试能否提前提醒。",
        "这根线可能只是配衣员熟悉的实物特征。",
        "卡上没有就保留实物核对。有记录再验证能否在出借前提示。",
        "先保留袖口核对，避免丢掉有效的发现办法。",
        "卡片是否当时可用仍待核，需另向配衣员确认。",
    ),
    (
        "能否按系统关单时间收取场地超时费？",
        "场次,关单,当班记录\nB2,准时,正常\nB8,超时,前台留有还钥匙小票",
        "超时", "保管小票的前台值班员", "B8 那张还钥匙的小票上印的是几点？",
        "前台留有独立时间凭据，只看关单状态不能判定占用时长。",
        "用小票与预约截止时间比对，另核收费约定与实际退场时间。",
        "可能按时归还，稍后才关单。",
        "若到点前已还钥匙，先暂停按关单时间收费。",
        "保留小票供复核。", "还钥匙与退场是否同时仍需核对，计费约定另查。",
    ),
    (
        "保留人工复核，新机能省下手抄索书号的工夫吗？", CARDS,
        "套印", "保管旧卡的制卡员", "能看看 N7 的旧卡，索书号是手写的吗？",
        "记录写明新卡由机器印制，另一册书的做法不能证明这册的旧卡也要手写。",
        "若旧卡是手写的，再比较新旧制卡和复核的总工时。",
        "旧卡也可能是机器印的。",
        "若旧卡也是机印的，就不能把抄号算成节省的工时。",
        "保留人工复核。", "旧流程用时和新增操作仍待核。",
    ),
    (
        "能否让馆员只看交接照片远程核号？", CARDS,
        "套印", "保管交接照片的制卡员", "N7 交接那张照片里，索书号能看全吗？",
        "交接单说号码完整可见，照片本身还没看过。",
        "若照片清晰，再用获准副本试一次远程复核。",
        "看实物时能看全，拍照却可能漏了末位。",
        "若照片缺号，继续当面验卡。",
        "保留实物核对。", "其他照片的可读性待核。",
    ),
    (
        "保留验票，提前分区装票省人工吗？",
        "场次,交接,当班记录\nF2,签收,整叠交柜台\nF8,签收,后台分区装票后交柜台，售票员签收",
        "分区装票", "签收 F8 的售票员", "F8 那回，票送到后你们还得再分一遍吗？",
        "直接把票发给观众和重分后再发，签收记录可以完全一样。",
        "核实柜台是否少做了一道工，再连同后台准备比较总工时。",
        "后台先分，柜台仍照旧重分。",
        "若柜台照旧重分，先不计节省。", "保留验票。", "口述待核，两处实际用时未知。",
    ),
    (
        "只凭音量突降就自动切麦，能替代人工吗？",
        "场次,结果,场记\nM1,正常,全程用主麦\nM8,正常,手动切到备用麦，录音师散场后调出录音",
        "备用麦", "当时操作切麦的人，身份待确认", "M8 切到备用麦前，您那边发生了什么？",
        "事后调录音不能说明谁先察觉，也不能说明切换的原因。",
        "若当事人说音量突降，再核实切换前的输入能否捕捉这一变化。",
        "也可能是台上示意换麦，声音一直正常。",
        "若是看手势换麦，暂停只按音量切换的方案。",
        "保留人工切换。", "操作人和当时经过仍待核实。",
    ),
]


async def encounter(directory, example):
    task, table, clue, role, opening, reason, check, alternative, stop, keep, gap = example
    submission_inputs = []

    def read(messages):
        assert task in messages[-1].text and "只能见一位同事" in messages[-1].text
        prompt = " ".join(messages[0].text.split())
        assert "one person" in prompt and "one short question" in prompt
        return AIMessage(content="", tool_calls=[
            call("read_file", {"file_path": SKILL}, "method"),
            call("read_source", {"material_id": mid, "anchor": "row-2"}, "table"),
        ])

    def submit(messages):
        tools = {m.name: m.text for m in messages if m.type == "tool"}
        submission_inputs.append((" ".join(messages[0].text.split()), tools["read_file"]))
        record = json.loads(tools["read_source"])
        rows = [record, *record["peers"]]
        selected, = [r for r in rows if any(clue in c["value"] for c in r["cells"])]
        other, = [r for r in rows if r != selected]
        refs = [{"material_id": mid, "anchor": r["anchor"]} for r in (selected, other)]
        response = proposal(refs)
        response.tool_calls[0]["args"].update(
            recommendation=stop, alternatives=alternative, test=check, change_notes=keep,
            rationale=f"{selected['cells'][-1]['value']}。对照记录为{other['cells'][-1]['value']}。{reason}{gap}",
            next_question=dict(case=refs[0], comparison=refs[1], role=role, opening=opening,
                               alternative=alternative, stop_condition=stop, keep=keep, gap=gap),
        )
        return response

    model = BoundModel(steps=[read, submit])
    runner = DiagnosisRunner(model, destination="local:scripted", model_limit=2, tool_limit=60)
    ws = DiagnosisWorkspace(directory, runner=runner)
    project = ws.create("One visit")["id"]
    mid = ws.intake(project, "现场记录", "csv", table, None)["id"]
    ws.material_grant(project, mid, runner.destination, True)
    draft = ws.save_draft(project, ws.view(project)["draft"]["revision"], "只在本机保留我的选择。", [])
    request = task + "只有十五分钟，只能见一位同事。给我一句能当面问的话。"
    intent = ws.start(project, "initial", request, runner.destination)
    try:
        await ws.execute(project, intent.id)
    finally:
        await runner.aclose()
    saved = DiagnosisWorkspace(directory).view(project)
    assert saved["draft"] == draft
    assert saved["latest_proposal"], saved["runs"]
    (prompt, method), = submission_inputs
    assert "one item they can show" not in prompt
    assert "accessible original" in prompt
    assert "firsthand" in prompt and "if anything" in prompt
    assert "answer opening from the evidence you actually read" in prompt
    assert "both explanations" in prompt and "what was visible at the time" in prompt
    assert "two plausible answers to opening against stop_condition" in prompt
    assert "first clue" in method and "who noticed" in method
    assert all(part in method for part in ("no change", "someone else", "saw nothing", "lead to verify"))
    assert "ask for the missing original" not in method
    fields = model.question_fields
    assert "one person" in fields["role"].get("description", "")
    assert "who noticed" in fields["role"]["description"]
    assert "one short question" in fields["opening"].get("description", "")
    assert "firsthand" in fields["opening"]["description"]
    assert "one item" not in fields["opening"]["description"]
    assert "verify" in fields["gap"]["description"]
    assert all(fields[k].get("description") for k in ("alternative", "keep", "gap", "stop_condition"))
    assert fields["opening"]["maxLength"] == 360
    assert model.rounds == 2
    return saved["latest_proposal"]


@pytest.mark.asyncio
@pytest.mark.parametrize("example", EXAMPLES, ids=[
    "rescue", "clue-known", "timing", "prior-work", "verify-photo", "same-receipt", "later-review",
])
async def test_one_person_visit_handoff(tmp_path, example):
    saved = await encounter(tmp_path, example)
    q = saved["next_question"]
    _, table, clue, role, opening, reason, check, alternative, stop, keep, gap = example
    assert q["origin"] == "model" and q["version"] == 1
    assert q["role"] == role and q["opening"] == opening
    # A check on these spoken examples, never a runtime restriction on language or names.
    assert len(opening) <= 30 and opening.count("？") == 1
    assert (q["alternative"], q["stop_condition"], q["keep"], q["gap"]) == (alternative, stop, keep, gap)
    assert clue in table.splitlines()[int(q["case"]["anchor"].split("-")[1]) - 1]
    assert {q["case"]["anchor"], q["comparison"]["anchor"]} == {"row-2", "row-3"}
    assert q["coverage"][0]["inspected"] == ["row-2", "row-3"]
    assert len(saved["citations"]) == 2 and gap in saved["rationale"]
    assert reason in saved["rationale"] and saved["test"] == check
    assert saved["runtime"]["model_calls"] == 2
    assert saved["runtime"]["tool_calls"] == 2
