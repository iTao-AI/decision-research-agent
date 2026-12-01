"""Bind a scoped walkthrough grant to the correspondence and indexed samples."""

import re
from dataclasses import dataclass
from datetime import datetime

from .case_prose import _CLOCK, _REF, _at, _compact, _without_clock, natural_body


_SENTENCE = re.compile(r"[^。；;！？\r\n]+[。；;！？]?")
_CODE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}"
_ROLE = r"[^，。；：:、]{2,40}?"
_ISSUE = r"(?:签发|签出|签署|出具|发布|作出|下达|登记)"
_AUTHORITY_DOCUMENT = r"(?:授权册|授权登记|授权记录|授权书|委托书|名册|清单|登记册)"
_DOCUMENT = (rf"(?:补充|再次|新|书面|样本|走查|对客|对外)*"
             rf"(?:{_AUTHORITY_DOCUMENT}|许可|审批|批复|批准|决定|通知|授权|回函)")
_RECORD = re.compile(
    rf"(?P<actor>{_ROLE})(?:(?:按|依照|依据|根据|依)(?P<basis>{_CODE}))?"
    rf"(?:正式|已)?{_ISSUE}(?:了)?(?P<kind>{_DOCUMENT})?(?:书|单|函)?(?:编号|号)?[：:]?(?P<code>{_CODE})[：:]?"
)
_DAY = r"(?:(?P<year>\d{4})[年/-])?(?P<month>\d{1,2})[月/-](?P<day>\d{1,2})日?"
_SESSION = re.compile(rf"{_DAY}(?:的)?(?:"
                      r"(?P<hour>\d{1,2})[:时](?P<minute>\d{2})分?|(?P<period>上午|下午|早上|晚间|晚上|中午))")
_WINDOW_CLOCK = rf"{_DAY}(?:(?P<hour>\d{{1,2}})[:时](?P<minute>\d{{2}})分?)?"
_EVENT = re.compile(r"走查|演示|展示|验收|查看|查阅|回看|复看|联查|联检|复核|交流|场次|会议|(?:对照|核对|交底|说明)会")
_ACTIVITY = re.compile(r"对客|对外|外示|样本|场次|走查|演示|对照会|联查|回看")
_ADVERSE = re.compile(r"不(?:得|予|再|可|允许)|未(?:纳入|授权|授予|批准|获)|取消|暂停|撤(?:回|销|掉)|"
                      r"收回|废止|作废|失效|终止|暂缓|停止执行|禁止|不(?:展示|出示|举行|播放)|"
                      r"限.{0,14}内部|只.{0,14}内部|仍受|仍(?:不|未)|另行(?:申请|签发|审批)|须.*重.*签发")
_UNCERTAIN = re.compile(r"未|不得|不予|不能|取消|撤销|待定|若|如果|视情况|草案|请示|拟|仅供|仅限内部")
_HISTORICAL = re.compile(r"历史(?:档案|记录|回函)|此前.{0,10}(?:节录|摘录)|仅作.{0,10}(?:存档|参考)")
_DENIED_DUTY = re.compile(r"无权|没有.{0,8}(?:职权|权限)|已免除|不归|不再.{0,8}(?:负责|签发)|撤销.{0,8}(?:职权|权限)")
_CURRENT_PERMISSION = r"(?:本函|本许可|该许可|本次许可|本次授权)"
_REVOKED = re.compile(
    rf"{_CURRENT_PERMISSION}(?:已|现|正式)?(?:自即日(?:起|开始)|即日起)?"
    r"(?:撤销|撤回|作废|废止|失效|不再生效|(?:暂停|暂缓|停止|终止)(?:执行|使用|生效|适用|(?=$|[，：:])))"
)
_RESCHEDULE = re.compile(r"(?<![不未])(?:改期|延期|顺延|推迟|延后|(?:改|调整|变更)(?:到|至|为))")
_CONDITIONAL_MOVE = re.compile(r"(?:无[需须]|不(?:必|用|会|得|作|拟)|(?:如|若)(?:需|要)|如果|是否|拟|考虑)[^，]{0,8}$")
_ALLOW = r"(?:允许|同意|批准|准许|准予|核准|授权|许可|可|准)"
_AUDIENCE = r"(?:(?:向|对|面向|面对|给|供)(?:本次)?(?:客户方|客户)|当客户面|在客户面前)"
_DISPLAY = r"(?:展示|出示|演示|呈示|呈现|提供|使用|播放|讲解)"
_LIVE_ROLE = re.compile(
    rf"(?:待(?:由|经)?|须(?:先|另行)?(?:由|经|取得)?|需(?:另行)?(?:取得|由|经))(?P<role>{_ROLE})"
    r"(?:的)?(?:另行|单独)?(?:另出|出具)?(?:书面)?(?:审批|批准|批复|核准|同意|签批|许可|签字|确认)"
)
_LIVE_APPROVER = re.compile(
    rf"(?:由|经|取得)(?P<role>{_ROLE})(?:的)?书面(?:批复|审批|批准|同意|确认)"
)


def _bare(text):
    return _compact(text).strip("，。；;！？")


def _code_in(code, text):
    return bool(code and re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(code)}(?![A-Za-z0-9_.-])", text))


@dataclass(frozen=True)
class Clause:
    evidence_id: str
    quote: str
    text: str


@dataclass(frozen=True)
class Record:
    index: int
    stamp: datetime
    actor: str
    basis: str
    code: str
    kind: str


def _clauses(rows):
    return [
        Clause(row["id"], quote, _bare(quote))
        for row in sorted(rows, key=lambda row: row.get("page_start", 1))
        for match in _SENTENCE.finditer(natural_body(row["text"]))
        if (quote := match[0].strip()) and _bare(quote)
    ]


def _finding(kind, value, sources):
    return {"kind": kind, "value": value, "citations": [
        {"evidence_id": line.evidence_id, "quote": line.quote} for line in dict.fromkeys(sources)
    ]}


def _printed_time(text, year):
    match = _CLOCK.search(text)
    if not match:
        return None
    try:
        return datetime(int(match["year"] or year), *(int(match[key] or 0) for key in
                        ("month", "day", "hour", "minute", "second")))
    except ValueError:
        return None


def _records(lines, year):
    records = []
    for index, line in enumerate(lines):
        stamp = _printed_time(line.text, year)
        content = re.sub(r"^[^|｜，]{0,12}(?:记录|登记|摘要)[|｜]", "", line.text)
        match = _RECORD.fullmatch(_without_clock(content)) if stamp and not _UNCERTAIN.search(line.text) else None
        if match and not _UNCERTAIN.search(match["actor"]):
            records.append(Record(index, stamp, match["actor"], match["basis"] or "", match["code"], match["kind"] or ""))
    return records


def _delegation(records, lines, record, order):
    actor = re.escape(record.actor)
    def applicable(line):
        return (not _UNCERTAIN.search(line.text) and not _ADVERSE.search(line.text)
                and (re.search(r"本(?:工)?单|本案", line.text) or _code_in(order, line.text))
                and "样本" in line.text and re.search(r"对客|对外|外示|客户", line.text))

    for registry in records:
        if (registry.stamp >= record.stamp or record.basis and registry.code != record.basis
                or not re.search(_AUTHORITY_DOCUMENT, registry.kind)):
            continue
        if any(_code_in(registry.code, line.text) and _ADVERSE.search(line.text) for line in lines):
            continue
        code = re.escape(registry.code)
        duty = re.compile(
            rf"(?:{code}(?:中|内)?(?:明确)?(?:指定|授权|委托|列明)(?:由)?{actor}|"
            rf"(?:根据|依照|依据|按){code}[，：:]?{actor})(?:负责|可以|有权|获授权)?{_ISSUE}"
        )
        for line in lines:
            if duty.match(line.text) and applicable(line):
                return [lines[registry.index], line]
    if not record.basis:
        duties = [line for line in lines if applicable(line) and re.match(
            rf"(?:由)?{actor}[，：:]?(?:受委托|受命|获授权|有权|依职责|受权|承担|负责|为本(?:工)?单).+", line.text
        ) and re.search(rf"{_ISSUE}|授权|许可|审批|批准|批复|权限", line.text)]
        for line in lines:
            if _UNCERTAIN.search(line.text) or _ADVERSE.search(line.text):
                continue
            grant = re.fullmatch(rf"[^，：:]+?(?:把|将)(?P<duty>[^，]+?)(?:授予|委托给|交由|授权给){actor}", line.text)
            reverse = re.fullmatch(
                r"(?P<name>[^，]{2,10})担任(?P<role>[^，]{2,36})，由[^，]+?(?:授予|委托|授权)(?P<duty>[^，]+)",
                line.text,
            )
            if reverse and reverse["role"] + reverse["name"] == record.actor:
                grant = reverse
            if grant and re.search(r"对客|对外|外示|客户", grant["duty"]) and re.search(
                rf"{_ISSUE}|许可|审批|批准|批复", grant["duty"]
            ) and re.search(rf"样本|{_DISPLAY}", grant["duty"]):
                duties.append(line)
        if len(duties) == 1:
            return duties
    return []


def _order_identifiers(text):
    text = _SESSION.sub("", text)
    orders = set(re.findall(rf"(?:工单|派工单)(?:编号|号)?[：:]?({_CODE})", text))
    orders.update(re.findall(rf"(?<![A-Za-z0-9_.-])({_CODE})(?:售后)?(?:工单|派工单)", text))
    return orders


def _session_qualifier(text, order):
    return (_order_identifiers(text) == {order} and _SESSION.search(text) and _EVENT.search(text)
            and not _UNCERTAIN.search(text) and not _ADVERSE.search(text)
            and not re.search(r"除.{0,100}(?:外|以外)|参考|参照|沿用原|同批|原场次|历史", text)
            and len(_SESSION.findall(text)) == 1)


def _grant(text, ids):
    if ids is None:
        pair = rf"{_CODE}(?:、|与|和|及|以及)(?:样本)?{_CODE}"
    else:
        pair = "|".join(r"(?:、|与|和|及|以及)(?:样本)?".join(map(re.escape, order)) for order in (ids, ids[::-1]))
    anonymized = r"(?:经|已)?(?:脱敏|匿名化|去标识(?:化)?)(?:后)?的?"
    count = r"(?:两份|两项|两段|两件)"
    assets = (rf"(?:所列|下列|指定的)?(?:这|上述|本次)?(?:"
              rf"{count}?{anonymized}[\u4e00-\u9fff]{{0,8}}?样本(?:编号)?(?:为)?(?:{pair})|"
              rf"{anonymized}(?:{pair}){count}(?:样本|[\u4e00-\u9fff]{{1,12}}))")
    start = (rf"(?:(?:本场次|本场|本次|该场次|该次)(?:中|内)?|"
             rf"(?:仅|只)在(?:本次|本轮|这次|这轮|该场)[\u4e00-\u9fff]{{1,10}})?[，：:]?(?:仅|只)?{_ALLOW}")
    return not _UNCERTAIN.search(text) and bool(re.fullmatch(
        rf"{start}(?:将|把)?(?:{_AUDIENCE}{_DISPLAY}{assets}|"
        rf"{assets}{_AUDIENCE}{_DISPLAY}|{assets}{_DISPLAY}{_AUDIENCE}|{_DISPLAY}{assets}{_AUDIENCE})", text
    ))


def _scope_at(lines, index, order, ids):
    """Recognize an explicit event and grant on one line or two adjacent lines."""
    text = lines[index].text
    for delimiter in ("，", "：", ":"):
        qualifier, separator, grant = text.partition(delimiter)
        if separator and _session_qualifier(qualifier, order) and _grant(grant, ids):
            return [lines[index]]
    inline = re.fullmatch(rf"(?P<allow>{_ALLOW})(?:在|于)?(?P<session>.+?)(?P<grant>{_AUDIENCE}.+)", text)
    if inline and _session_qualifier(inline["session"], order) and _grant(inline["allow"] + inline["grant"], ids):
        return [lines[index]]
    if index and _grant(text, ids) and _session_qualifier(lines[index - 1].text, order):
        return lines[index - 1:index + 1]
    return []


def _scope_key(text):
    return re.sub(r"[，。；;！]", "", _compact(text))


def _relations(records, lines, order):
    codes = {record.code for record in records}
    record_at = {record.index: record.code for record in records}
    relations = []
    current = None
    for index, line in enumerate(lines):
        current = record_at.get(index, current)
        if not _ACTIVITY.search(line.text) or _UNCERTAIN.search(line.text):
            continue
        match = re.fullmatch(
            rf"(?P<new>{_CODE})(?P<limited>仅|只)?(?:替代|取代|覆盖|解除|撤销|取消)(?P<old>{_CODE})(?P<scope>.+)",
            line.text,
        )
        if match and match["new"] in codes and _code_in(order, match["scope"]):
            relations.append((match["new"], match["old"], bool(match["limited"]), match["scope"], line))
            continue
        if match and match["new"] in codes and match["old"] in codes:
            # A withdrawal of a named decision can be stated without repeating the order.
            if not match["limited"] and _ADVERSE.search(line.text):
                relations.append((match["new"], match["old"], False, match["scope"], line))
        relaxation = re.fullmatch(
            rf"(?P<old>{_CODE})(?P<scope>(?:仅|只)(?:对|在|就|限于)[^，]+?)"
            r"(?:解除|放宽|让出|停止执行)(?:原有|原)?(?:限制|管控|约束)"
            r"(?:，(?:其余|其他).+)?",
            line.text,
        )
        if relaxation and current and current != relaxation["old"]:
            relations.append((current, relaxation["old"], True, relaxation["scope"], line))
    return relations


def _conflicts(lines, records, record, relations, selected, order, ids):
    by_code = {item.code: item for item in records}
    if len(by_code) != len(records):
        return [], [lines[item.index] for item in records if item.code == record.code]
    displaced = [line for _, old, _, _, line in relations if old == record.code]
    if displaced:
        return [], displaced
    relevant = {_event_key(match, record.stamp.year) for line in selected for match in _SESSION.finditer(line.text)}
    replacements = [
        (old, line) for new, old, limited, scope, line in relations
        if new == record.code and limited
        and (old not in by_code or (by_code[old].stamp < record.stamp and by_code[old].actor == record.actor))
        and re.search(r"本次|本轮|这次|这轮|这一次|此次|此轮|指定|该场|这一", scope)
        and all(_event_key(match, record.stamp.year) in relevant for match in _SESSION.finditer(scope))
        and all(code == order or code in ids for code in re.findall(_CODE, _SESSION.sub("", scope)))
    ]
    restrictions = [line for _, line in replacements]
    superseded = {code for code, _ in replacements}
    superseded.update(old for new, old, _, _, _ in relations if new in superseded and old in by_code
                      and by_code[old].stamp < by_code[new].stamp)
    record_at = {item.index: item for item in records}
    current = None
    for index, line in enumerate(lines):
        current = record_at.get(index, current)
        text = line.text
        if line in selected or index in record_at or line in restrictions:
            continue
        revoked = _REVOKED.search(text)
        adverse = revoked or _ADVERSE.search(text)
        if not _ACTIVITY.search(text) and not revoked and not _code_in(record.code, text) and not (
            adverse and ("客户" in text or any(_code_in(code, text) for code in superseded))
        ):
            continue
        if not adverse:
            if _scope_at(lines, index, order, None) and (not current or current.code not in superseded):
                return restrictions, [line]
            continue
        clock = _printed_time(text.split("，", maxsplit=1)[0], record.stamp.year) if "，" in text else None
        mentioned_events = {_event_key(match, record.stamp.year) for match in _SESSION.finditer(text)}
        ties_to_grant = _code_in(record.code, text) or bool(mentioned_events & relevant)
        if (current and current.code in superseded and index < record.index and not ties_to_grant
                and not (clock and clock >= record.stamp)):
            continue
        sample_mentions = re.findall(rf"(?:样本|编号)(?:为)?({_CODE})", text)
        sample_mentions += re.findall(rf"(?:备查|保留|存档|留存|保管)(?:件|材料|样本)(?P<code>{_CODE})", text)
        other_sample = bool(sample_mentions and all(sample not in ids for sample in sample_mentions)
                            and not any(_code_in(sample, text) for sample in ids))
        remaining = (re.search(r"其余|其他|原场|仍不举行", text) and not ties_to_grant
                     and any(_code_in(code, text) for code in superseded))
        only_this_event = re.fullmatch(
            r"[^，]{0,16}(?:只|仅)(?:为|限于|限|覆盖|适用|用于|及于)(?:本|此|上述|前述|该)[^，]{1,24}，"
            r"(?:其他|其余|别的)(?:场合|用途|场次|材料)[^，]{0,8}(?:不得|不能|不应)[^，]+",
            text,
        )
        if (other_sample or remaining or only_this_event) and not ties_to_grant:
            restrictions.append(line)
            continue
        return restrictions, [line]
    return restrictions, []


def _event_key(match, year):
    return (int(match["year"] or year), int(match["month"]), int(match["day"]),
            int(match["hour"]) if match["hour"] else match["period"],
            int(match["minute"] or 0))


def _rescheduled_session(lines, event, order, year, issuing_context):
    event_key = _event_key(event, year)
    approved = _EVENT.search(event.string[event.end():]) or _EVENT.search(event.string)
    if not approved:
        return None
    current_event = re.compile(
        rf"(?:本次|本场|该场|上述|前述)(?:的)?(?:对客|对外|客户)(?:的)?{re.escape(approved[0])}(?:已|现|现已)?"
    )
    for index, line in enumerate(lines):
        if _order_identifiers(line.text) - {order}:
            continue
        for change in _RESCHEDULE.finditer(line.text):
            original = line.text[:change.start()]
            if _CONDITIONAL_MOVE.search(original):
                continue
            if index in issuing_context and current_event.fullmatch(original):
                return line
            old = next(reversed(list(_SESSION.finditer(original))), None)
            if not old or _event_key(old, year) != event_key:
                continue
            context = original[old.end():]
            topic = _EVENT.search(context)
            if topic and topic[0] == approved[0] and not re.search(r"内部|排练|排演", context):
                return line
    return None


def _time_range(match, year, *, upper=False):
    date = datetime(int(match["year"] or year), int(match["month"]), int(match["day"]))
    if match["hour"]:
        return date.replace(hour=int(match["hour"]), minute=int(match["minute"]))
    if not upper:
        return date
    return date.replace(hour=23, minute=59, second=59)


def _session_limits(event, year):
    return _time_range(event, year), _time_range(event, year, upper=True)


def _outside_validity(lines, code, year, event):
    subject = rf"(?:{_CURRENT_PERMISSION}|{re.escape(code)})" if code else _CURRENT_PERMISSION
    for line in lines:
        expires = re.search(rf"{subject}[^，]{{0,16}}(?:截至|截止至|有效至){_WINDOW_CLOCK}", line.text)
        starts = re.search(rf"{subject}[^，]{{0,12}}?(?:自|从|于){_WINDOW_CLOCK}(?:起)?生效", line.text)
        if not expires and not starts:
            continue
        if not event:
            return line
        try:
            start, end = _session_limits(event, year)
            if (expires and end > _time_range(expires, start.year, upper=True)
                    or starts and start < _time_range(starts, start.year)):
                return line
        except ValueError:
            return line
    return None


def _scope_gap(review, lines, documented, year):
    claimed = _bare(review["demo_scope"])
    claimed_sessions = {_event_key(match, year) for match in _SESSION.finditer(claimed)}
    cancelled = [
        line for line in lines if re.search(r"取消|撤(?:销|回|掉)|停用|不举行", line.text)
        and any(_event_key(event, year) in claimed_sessions for event in _SESSION.finditer(line.text))
    ]
    if cancelled:
        return "候选引用的场次已取消，请核对当前适用场次。", cancelled
    if len(documented) == 1:
        proof = documented[0]
        extra = [code for code in review["demo_sample_ids"] if not any(_code_in(code, line.text) for line in proof)]
        if extra:
            limits = [line for line in lines if _ADVERSE.search(line.text)
                      and any(_code_in(code, line.text) for code in extra)]
            return "候选样本 " + "、".join(extra) + " 超出本次许可的对客名单。", proof + limits
    if not _order_identifiers(claimed) or not claimed_sessions:
        return "候选缺少适用工单或具体场次，请核对完整范围。", []
    return "核对候选的工单、具体场次及两份样本是否与签发原句完全对应。", []


def _roles(lines, order):
    owners, live = [], []
    for line in lines:
        text = line.text
        match = re.fullmatch(
            rf"(?:请|由)?(?P<role>{_ROLE})(?:负责|可|应|核对职责为)(?:核验|复核|核实|核对)"
            r".*(?:签发|发文|签页|授权|许可|权限).*",
            text,
        ) or re.fullmatch(
            rf"(?:请|由)?(?P<role>{_ROLE})(?:负责|承担).*(?:签发|发文|签页|授权|许可|权限)"
            r".*(?:的)?(?:核验|复核|核实|核对)",
            text,
        )
        if match and not _UNCERTAIN.search(text) and not (_order_identifiers(text) - {order}):
            named_documents = set(_REF.findall(text)) - {order}
            if all(any(other != line and _code_in(code, other.text) for other in lines) for code in named_documents):
                owners.append((match["role"], line))
        if (re.search(r"(?:实时|即时).{0,10}(?:接口|读取|告警|数据|诊断|通道)", text)
                and (match := _LIVE_ROLE.search(text) or _LIVE_APPROVER.search(text))
                and not _UNCERTAIN.search(match["role"])):
            live.append((match["role"], line))
    roles = {role for role, _ in owners}
    owner = next(iter(roles)) if len(roles) == 1 else ""
    live_roles = {role for role, _ in live}
    live_role = next(iter(live_roles)) if len(live_roles) == 1 else ""
    findings = []
    if owner:
        findings.append(_finding("review_owner", owner, [line for _, line in owners]))
    if live_role:
        findings.append(_finding("live_access", live_role, [line for _, line in live]))
    return owner, findings


def _add_grant(findings, review, order_rows, signed, scope, authority, restrictions):
    samples = review["samples"]
    sample_lines = [
        line for line in _clauses(order_rows) if any(
            all(_code_in(value, line.text) for value in sample.values()) for sample in samples
        )
    ]
    findings.extend((
        _finding("signer", review["demo_authority"], signed + authority),
        _finding("time", review["demo_approved_at"], signed),
        _finding("scope", " ".join(line.quote for line in scope), scope),
        _finding("samples", "、".join(f"{item['sample_id']}（{item['evidence_code']}）" for item in samples),
                 scope + sample_lines),
    ))
    if restrictions:
        findings.append(_finding("restrictions", "恢复范围以本次许可为准，其余限制继续适用", restrictions))


def assess(review, letters, order_rows, complete, legacy_scope):
    """Return the accepted scope and an explanation derived only from current evidence."""
    lines = _clauses(letters)
    order = review["work_order"]["order_ref"]
    owner, findings = _roles(lines, order)
    explanation = {"owner": owner, "findings": findings, "gaps": []}
    gaps = explanation["gaps"]
    cited = set(review["demo_evidence_ids"])
    ids = review["demo_sample_ids"]
    if review["demo_use"] == "internal":
        limits = [line for line in lines if line.evidence_id in cited and
                  _ACTIVITY.search(line.text) and _ADVERSE.search(line.text)]
        if limits:
            findings.append(_finding("restrictions", "回函列出的范围限制", limits))
        return "", explanation
    if not complete:
        gaps.append("补齐当前回函和工单的完整原文。")
    drafts = [line for line in lines if re.search(r"仅为.{0,12}草案|尚未生效|待正式签发|未经批准|本函.{0,6}草案", line.text)]
    if drafts:
        gaps.append("当前回函尚未生效，请核对正式签发记录。")
        findings.append(_finding("restrictions", "原文标明当前文件尚未生效", drafts))
    if not review["demo_scope"]:
        gaps.append("核对本次工单与具体走查场次，补齐适用范围。")
    if len(ids) != 2 or not review["samples"]:
        gaps.append("核对两份可对客样本及工单中的对应依据码。")
    if not review["demo_authority"]:
        gaps.append("核对样本许可签发人及其职权。")
    try:
        stamp = datetime.fromisoformat(review["demo_approved_at"])
        if stamp.utcoffset() is None:
            raise ValueError
    except ValueError:
        stamp = None
        gaps.append("核对样本许可签发日期与时间。")
    if gaps or review["demo_use"] != "customer":
        return "", explanation

    work_lines = _clauses(order_rows)
    sample_lines = [line for line in work_lines if any(
        all(_code_in(value, line.text) for value in sample.values()) for sample in review["samples"]
    )]
    if (not any(order in _order_identifiers(row.text) for row in work_lines)
            or any(_order_identifiers(line.text) - {order} for line in sample_lines)):
        gaps.append("工单编号与工单原文不一致。")
        return "", explanation
    if legacy_scope:
        matched = [line for line in lines if line.evidence_id in cited and legacy_scope in line.text]
        actor = re.split(r"依照|依据|依|（|\(", _compact(review["demo_authority"]), maxsplit=1)[0]
        signed = [line for line in lines if line.evidence_id in cited
                  and (body := _at(line.text, stamp)) and body.startswith(actor)]
        revoked = [line for line in lines if _REVOKED.search(line.text) or (
            actor in line.text and _DENIED_DUTY.search(line.text)
        )]
        event = _SESSION.search(legacy_scope) or re.search(_WINDOW_CLOCK, legacy_scope)
        invalid_window = _outside_validity(lines, "", stamp.year, event)
        if revoked or invalid_window:
            gaps.append("回函载有撤销、职权变更或适用期限限制，请核对当前场次。")
            findings.append(_finding("restrictions", "待核对的许可限制", revoked or [invalid_window]))
            return "", explanation
        if matched and signed:
            _add_grant(findings, review, order_rows, signed, matched, [], [])
        return legacy_scope, explanation

    records = _records(lines, stamp.year)
    signed = [record for record in records if record.actor == _compact(review["demo_authority"])
              and _at(lines[record.index].text, stamp)]
    if len(signed) != 1:
        gaps.append("核对签发人、签发时间及许可文书编号是否对应同一条记录。")
        return "", explanation
    record, = signed
    denied = [line for line in lines if record.actor in line.text and _DENIED_DUTY.search(line.text)
              and re.search(rf"{_ISSUE}|许可|审批|批准|批复|签发权", line.text)]
    if denied:
        gaps.append("回函对同一签发人的许可职权存在冲突，请核实签发权限。")
        findings.append(_finding("restrictions", "签发权限存在冲突", denied))
        return "", explanation
    delegated = _delegation(records, lines, record, order)
    if not delegated or any(line.evidence_id not in cited for line in [lines[record.index], *delegated]):
        gaps.append("缺少同一工单的样本许可签发职权或当前版本引用。")
        return "", explanation

    next_record = next((item.index for item in records if item.index > record.index), len(lines))
    first_scope_index = record.index + 1
    issue_records = [item for item in records if not re.search(_AUTHORITY_DOCUMENT, item.kind)]
    if len(issue_records) == 1 and not any(_HISTORICAL.search(line.text) for line in lines[:record.index]):
        first_scope_index = 0
    scope_index, scope = next(((index, selected) for index in range(first_scope_index, next_record)
                               if (selected := _scope_at(lines, index, order, ids))
                               and all(line.evidence_id in cited for line in selected)
                               and _scope_key(review["demo_scope"]) == _scope_key("".join(line.quote for line in selected))), (-1, []))
    if not scope:
        action_limits = [
            line for line in lines if _order_identifiers(line.text) == {order} and _SESSION.search(line.text)
            and _ADVERSE.search(line.text) and re.search(r"对客|对外|客户", line.text)
        ]
        documented = [selected for index in range(first_scope_index, next_record)
                      if (selected := _scope_at(lines, index, order, None))
                      and all(line.evidence_id in cited for line in selected)]
        gap, sources = _scope_gap(review, lines, documented, stamp.year)
        if sources:
            findings.append(_finding("restrictions", "需要与候选核对的许可原句", sources))
        if action_limits and not sources:
            findings.append(_finding("restrictions", "回函明示的对客限制", action_limits))
            gaps.append("回函载有对客限制，请先核对场次内的允许和限制是否冲突。")
        gaps.append(gap)
        return "", explanation
    event = next(match for line in scope if (match := _SESSION.search(line.text)))
    try:
        session_start, _ = _session_limits(event, stamp.year)
    except ValueError:
        gaps.append("工单回函中的场次日期或时间无效。")
        return "", explanation
    if session_start < record.stamp:
        gaps.append("走查场次可能早于许可签发，请核实场次时间。")
        return "", explanation
    invalid_window = _outside_validity(lines, record.code, record.stamp.year, event)
    if invalid_window:
        gaps.append("走查场次超出回函明确载明的适用期限。")
        findings.append(_finding("restrictions", "走查场次超出适用期限", [invalid_window]))
        return "", explanation
    issuing_context = range(max(scope_index, record.index) + 1, next_record)
    moved = _rescheduled_session(lines, event, order, stamp.year, issuing_context)
    if moved:
        gaps.append("回函已调整原走查场次，请核对新场次及其对客许可。")
        findings.append(_finding("restrictions", "原走查场次已调整", [moved]))
        return "", explanation
    relations = _relations(records, lines, order)
    restrictions, conflict = _conflicts(lines, records, record, relations, scope, order, ids)
    if conflict:
        if any(old == record.code for _, old, _, _, _ in relations):
            gaps.append("候选使用的旧许可已被替代，原场次不得继续采用，请核对当前限制。")
        else:
            gaps.append("当前回函有可能冲突的用途限制，请核对新许可替代的适用范围与仍有效的限制。")
        findings.append(_finding("restrictions", "待核对的冲突或限制", conflict))
        return "", explanation
    _add_grant(findings, review, order_rows, [lines[record.index]], scope, delegated, restrictions)
    return " ".join(line.quote for line in scope), explanation
