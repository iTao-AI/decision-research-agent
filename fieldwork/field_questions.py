"""Versioned field tests. Only the workspace can attest to scope and origin."""

import re

LIMIT = "现场待核。记录不能单独证明决策时实读、因果、普遍性或上线许可。"
FIELDS = ("role", "opening", "alternative", "stop_condition", "keep", "gap")


def coverage(material, inspected):
    """Use manifest order. Counts are evidence about one column only."""
    anchors = [a for a in material["anchors"] if a in inspected]
    return {
        "material_id": material["id"], "kind": material["kind"], "version": material["version"],
        "total": len(material["anchors"]), "inspected": anchors,
        "columns": material["columns"] if anchors else [],
        "calculations": sorted(a for a in inspected if a.startswith("calc-")),
    }


def inspection(label):
    return {
        "role": "能回放原始记录的经办人",
        "opening": f"能找出{label}当时用的原始凭据吗？",
        "alternative": "结果可能来自人工补救，也可能是当时的规则生效。",
        "stop_condition": "若找不到这次决策的实际读取和动作，先暂停自动化，只在副本重放。",
        "keep": "保留这笔原始记录，方便回查。",
        "gap": "写入、可见、实际读取与动作的先后仍待核对。",
    }


_ANCHOR = re.compile(r"(?<![a-z0-9])(?:row|p|page)-[0-9]+(?![a-z0-9])", re.I)
_FULL = re.compile(
    r"(?:已(?:经)?(?:逐行)?(?:核对|读完|看完|核完|通读|检查完)(?:整[张个份]?|全)表|"
    r"(?:所有行|每一行|全表)(?:都|均)?已(?:核实|检查|读过|看完)|"
    r"\b(?:inspected|checked|read|reviewed) (?:all (?:the )?(?:\d+ )?rows|the entire table)\b)", re.I,
)
_PRESUMED_READ = re.compile(
    r"(?:已经?|确实|必然|当时就|一定)(?:实读|读到|读取|看见|看到|可见)|"
    r"(?:already|actually|must have|did) (?:read|see|receive)\b", re.I,
)
_REPLAY = re.compile(r"副本|模拟|演练|replay|simulat", re.I)
_SAME_READ = re.compile(r"同(?:次|笔|一决策)(?:决策)?(?:已)?实读|same[- ]decision read", re.I)
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


def _reported_read(detail):
    """Require positive same-decision evidence on the selected record, never a join."""
    if "text" in detail:
        text = detail["text"]
        return bool(_SAME_READ.search(text) and not _REPLAY.search(text)
                    and not re.search(r"未|没有|缺|否|不明|未知|unknown|missing|not ", text, re.I))
    reported = False
    writes, triggers = [], []
    for cell in detail.get("cells", []):
        name, value = cell["column"], cell["value"].strip()
        if re.search("读取|实读|read", name, re.I) and _SAME_READ.fullmatch(value):
            reported = True
        if match := _TIME.fullmatch(value):
            time = tuple(map(int, match.groups()))
            if re.search("写入|登记|written|write", name, re.I):
                writes.append(time)
            if re.search("触发|亮灯|决策|signal|trigger|decision", name, re.I):
                triggers.append(time)
    return reported and (not writes or not triggers or max(writes) <= min(triggers))


def check_scope(text, manifests, reads, details, question, proposal):
    """Check visible pairs and explicit contradictions. Never grant proof status to prose."""
    from fieldwork.diagnosis_runtime import DiagnosisFailure

    for clause in re.split(r"[。；\n]", text):
        for anchor in _ANCHOR.findall(clause.lower()):
            possible = [m for m in manifests if anchor.split("-")[0] ==
                        {"csv": "row", "text": "p", "pdf": "page"}[m["kind"]]]
            named = [m for m in possible if m["id"] in clause or m["title"] in clause]
            # If ambiguous, another table's read cannot fill the gap.
            if not possible or any(anchor not in reads.get(m["id"], ()) for m in named or possible):
                raise DiagnosisFailure("diagnosis_citation_unobserved")
    partial = any(m["kind"] == "csv" and set(m["anchors"]) - reads.get(m["id"], set())
                  for m in manifests)
    if partial:
        for match in _FULL.finditer(text):
            if not re.search(r"(?:未|没|并非|not |n't |never )$", text[:match.start()], re.I):
                raise DiagnosisFailure("diagnosis_proposal_invalid")
        # Only full visible records can support a sample code. A count can itself
        # contain a list of IDs but says nothing about the other cells.
        visible = "\n".join(_record_text(detail) for (mid, anchor), detail in details.items()
                            if anchor in reads.get(mid, ()) and not anchor.startswith("calc-"))
        for code in re.findall(r"(?<![\w.-])([A-Z]{1,6}\d{1,8})(?![A-Za-z0-9])", text, re.ASCII):
            if not re.search(rf"(?<![A-Za-z0-9]){code}(?![A-Za-z0-9])", visible):
                raise DiagnosisFailure("diagnosis_citation_unobserved")
    if not question:
        return

    def detail(ref):
        return details[ref["material_id"], ref["anchor"]]

    case = detail(question["case"])
    other = question["comparison"]
    if other and _record_text(case) == _record_text(detail(other)):
        raise DiagnosisFailure("diagnosis_proposal_invalid")

    # An unsupported premise cannot survive in the rationale or the question.
    # Keep the observed case, but reduce the output to a request for the missing record.
    assertion = any(not re.search(r"(?:未|不能确定|不确定|是否|不代表|不能证明|若|如果|假设)$", text[:m.start()])
                    for m in _PRESUMED_READ.finditer(text))
    launch = re.search(r"(?:建议|可以|可直接|据此).{0,12}(?:排期|上线|放开|取消人工|撤掉人工)", proposal["recommendation"])
    if (assertion or launch) and not _reported_read(case):
        gap = "现有样本不能证明决策时实际读到了什么。请核对同次请求和动作日志。"
        question.update(inspection(f"「{case['title']}」的 {case['anchor']}"), gap=gap, origin="inspection")
        proposal.update(recommendation="先回放这一笔，再判断是否改变流程。", rationale=gap,
                        alternatives=question["alternative"], test=question["opening"],
                        change_notes="保留原始记录，暂缓自动化判断。", public_question=None)


def _record_text(detail):
    return detail.get("text") or "\n".join(
        f"{cell['column']}={cell['value']}" for cell in detail.get("cells", [])
    )


def native_question(project, run, prior, candidate, citations, manifests, reads):
    from fieldwork.diagnosis_runtime import DiagnosisFailure, FieldQuestion

    sources = {m["id"]: m for m in manifests}

    def resolve(ref):
        if ref is None:
            return None
        source = sources.get(ref["material_id"])
        if (not source or not source["active"] or ref["anchor"] not in source["anchors"]
                or ref["anchor"] not in reads.get(source["id"], ())):
            raise DiagnosisFailure("diagnosis_citation_unobserved")
        if ref not in citations:
            if len(citations) >= 40:
                raise DiagnosisFailure("diagnosis_proposal_invalid")
            citations.append(ref)
        return {**ref, "version": source["version"]}

    if candidate is None:
        # Old responders supply no field hypothesis. Keep the fallback a question.
        case = next((ref for ref in citations if sources[ref["material_id"]]["active"]
                     and not ref["anchor"].startswith("calc-")), None)
        if not case:
            return None
        text = inspection(f"这笔记录（{case['anchor']}）")
        comparison = None
        origin = "inspection"
    else:
        data = FieldQuestion.model_validate(candidate).model_dump()
        case, comparison = data.pop("case"), data.pop("comparison")
        if case == comparison:
            raise DiagnosisFailure("diagnosis_proposal_invalid")
        text, origin = data, "model"
    return {
        **text, "version": 1, "origin": origin, "project_id": project,
        "run_id": run, "previous_proposal_id": prior, "limit": LIMIT,
        "case": resolve(case), "comparison": resolve(comparison),
        "coverage": [coverage(m, reads.get(m["id"], set())) for m in manifests],
    }
