"""Bounded positive evidence for Fieldwork's two local business gates."""

import re
import unicodedata
from datetime import datetime


_CLOCK = re.compile(
    r"(?:(?P<year>\d{4})[年/-])?(?P<month>\d{1,2})[月/-](?P<day>\d{1,2})日?"
    r"[T日]?(?P<hour>\d{1,2})[:时](?P<minute>\d{2})(?::(?P<second>\d{2}))?(?P<zone>[+-]\d{2}:\d{2})?"
)
_SPLIT = re.compile(r"[。；;！？\r\n]+")
_ACTIVITY = re.compile(r"走查|演示|展示|示范|排练|演练|对客|对外|客户(?:方)?(?:观看|现场)|样本(?:外发|出示|递交)")
_ALLOWED = re.compile(r"^(?:正式|明确|已经|已)?(?:批准|同意|允许|准许|准予|核准|授权|许可|可)(?P<scope>.+)$")
_APPROVAL_RECORD = r"(?:签发|发布|出具|作出|登记)(?:了)?(?:本次|走查|演示|活动)?(?:审批|批准|许可|授权|决定)(?:书|单)?"
_AUDIENCE = r"(?:(?:向|对|面向|给|供)(?:本次)?(?:客户方|客户)|对客)"
_ASSET_USE = r"(?:展示|演示|使用|出示|提供)"
_WORK_AREA = re.compile(r"全(?:单|部|范围)|本(?:工)?单(?:全范围|全部)|整单|所有(?:工位|班次|点位)|白班和夜班")
_CHECK = re.compile(r"复测|复验|测试|验证|核验")
_CHECK_TITLE = re.compile(
    r"(?:售后|设备|工单)?(?:(?:维修|处理)(?:与|及))?(?:复测|复验|测试|验证|核验)(?:记录|报告)"
)
_CHECK_TASK_SCOPE = re.compile(r"(?:更换|维修|修复|调整|安装|处理)[\w-]+?(?:并|及)(?:复测|复验|测试|验证|核验)[\w-]+")
_CHECK_STATE = re.compile(r"已|未|待|仍|尚|仅|不|失败|异常|通过|完成|结果|结论")
_OPEN_AREA = re.compile(r"遗留|异常|待处理|待维修|待复测|撤回|重新打开|重开|重新受理")
_SIGN = re.compile(r"签认|签署|验收|签字|签收|终验")
_REF = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z][A-Za-z0-9]*-[A-Za-z0-9-]+(?![A-Za-z0-9_-])")
_REPLACES = re.compile(
    r"(?:本函|本次(?:授权|批准|许可|结论|复测|核查|验收))"
    r"(?:已)?(?:替代|取代|覆盖)(?:此前|原有|先前|原)(?:安排|审批|限制|范围|记录|结论|授权|许可)"
)


def _compact(text):
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", "", text).replace(",", "，")


def natural_body(text):
    """Remove isolated scenario-control lines from the live model projection."""
    return "\n".join(line for line in text.splitlines()
                     if not line.lstrip().startswith("[FW:") and line.strip() != "台账字段")


def _clauses(rows):
    return [_compact(part) for row in sorted(rows, key=lambda row: row.get("page_start", 1))
            for part in _SPLIT.split(natural_body(row["text"])) if part.strip()]


def _clock(stamp):
    return datetime.fromisoformat(stamp) if stamp else None


def _at(clause, stamp):
    """Bind the printed local clock to this assertion, never the visit date."""
    match = _CLOCK.search(clause)
    if not match or not stamp:
        return None
    parts = match.groupdict()
    if parts["year"] and int(parts["year"]) != stamp.year:
        return None
    if parts["zone"] and parts["zone"].replace(":", "") != stamp.strftime("%z"):
        return None
    if parts["second"] and int(parts["second"]) != stamp.second:
        return None
    if tuple(int(parts[key]) for key in ("month", "day", "hour", "minute")) != (
        stamp.month, stamp.day, stamp.hour, stamp.minute
    ):
        return None
    return _without_clock(clause, match)


def _without_clock(clause, match=None):
    match = match or _CLOCK.search(clause)
    if not match:
        return clause
    prefix = re.sub(r"(?:在|于)$", "", clause[:match.start()].rstrip("，:：、"))
    tail = clause[match.end():].lstrip("，:：、")
    return prefix + tail


def _mentioned(value, clauses):
    value = _compact(value)
    return bool(value and any(value in clause for clause in clauses))


def _scope_statement(text, ids):
    match = _ALLOWED.fullmatch(text)
    if not match:
        return False
    scope = match["scope"]
    separator = r"(?:与|和|、|以及)(?:样本)?"
    options = "|".join(separator.join(re.escape(item) for item in pair)
                       for pair in (ids, tuple(reversed(ids))))
    assets = rf"(?:这|上述|前述|指定的)?(?:两份)?(?:经|已)?(?:脱敏|匿名化)(?:的)?(?:导出)?样本(?:编号)?(?:为)?(?:{options})"
    visit = r"(?:(?:在|于)?(?:\d{1,2}月\d{1,2}日)?(?:周[一二三四五六日天])?(?:本次|此次|当日|现场|售后)?(?:走查|演示|验收|验证)(?:时|中|会上)?)?"
    audience, use = _AUDIENCE, _ASSET_USE
    patterns = (
        rf"{visit}{audience}{use}{assets}",
        rf"{visit}{use}{assets}(?:进行|用于){audience}{use}",
        rf"{assets}(?:在|于|用于)?{visit}{audience}{use}",
        rf"{audience}{use}{assets}{visit}",
    )
    return any(re.fullmatch(pattern, scope, re.I) for pattern in patterns)


def _prior_to(clause, anchor):
    previous, latest = (_CLOCK.search(line) for line in (clause, anchor))
    if not previous or not latest or bool(previous["year"]) != bool(latest["year"]):
        return False
    fields = ("year", "month", "day", "hour", "minute")
    return tuple(int(previous[key] or 0) for key in fields) < tuple(int(latest[key] or 0) for key in fields)


def _signed_after(stamp, line):
    clock = _CLOCK.search(line)
    if not clock or not stamp:
        return False
    fields = ("year", "month", "day", "hour", "minute")
    return tuple(int(clock[key] or stamp.year) for key in fields) <= tuple(getattr(stamp, key) for key in fields)


def _issued_by(text, authority):
    actor = re.split(r"依照|依据|依|（|\(", authority, 1)[0]
    if not actor or not text.startswith(actor):
        return False
    codes = set(_REF.findall(authority))
    return codes <= set(_REF.findall(text))


def _approval_record(text, authority):
    actor = re.split(r"依照|依据|依|（|\(", authority, 1)[0]
    return (_issued_by(text, authority)
            and re.fullmatch(rf"{re.escape(actor)}(?:已|正式)?{_APPROVAL_RECORD}(?:[号编号:：]*[A-Za-z0-9-]+)?[：:]?", text))


def _identified_action(clause, codes):
    for code in sorted(codes):
        match = re.fullmatch(
            rf"(?:按|依照|根据)?(?:走查|演示|活动)?(?:审批|批准|许可|授权|决定)"
            rf"(?:书|单)?(?:编号|号)?{re.escape(code)}[：:，]?(?:载明|确认|明确)?[：:，]?(?P<action>.+)",
            clause,
        )
        if match:
            return match["action"]
    return clause


def _covers_followon(clause):
    return re.fullmatch(
        r"(?:本次|本函|该项|本项|该)?(?:许可|批准|授权|范围)"
        r"(?:仅)?限(?:于)?(?:本次|此次|上述|这次|前述)(?:走查|演示|展示|核验)"
        r"(?:和|及|与)(?:上述|这|指定的|前述)?两份(?:脱敏|匿名化)?样本", clause
    ) is not None


def demo_proof(review, cited, current):
    """Return the visible scope only when a direct current grant can be established."""
    try:
        stamp = _clock(review["demo_approved_at"])
    except ValueError:
        return ""
    ids = review["demo_sample_ids"]
    if not stamp or len(ids) != 2 or not _mentioned(review["work_order"]["order_ref"], cited):
        return ""
    authority = _compact(review["demo_authority"])
    matches = []
    for index, clause in enumerate(cited):
        preceding = _at(cited[index - 1], stamp) if index else None
        inline = _at(clause, stamp)
        authority_codes = set(_REF.findall(authority))
        observed = _identified_action(clause, authority_codes)
        if _scope_statement(observed, ids):
            if preceding and _approval_record(preceding, authority):
                matches.append((cited[index - 1], clause))
            elif observed != clause:
                # A named decision permits the scope sentence to appear outside
                # the original recording order.
                matches.extend((record, clause) for record in cited if (
                    (issuer := _at(record, stamp)) and _approval_record(issuer, authority)
                ))
        elif inline and _issued_by(inline, authority):
            action = inline.split("，")[-1]
            if action == inline:
                actor = re.split(r"依照|依据|依|（|\(", authority, 1)[0]
                action = inline[len(actor):].lstrip(":：")
            if _scope_statement(action, ids):
                matches.append((clause, action))
    for anchor, scope in matches:
        replaces = any(_REPLACES.fullmatch(clause) for clause in cited)
        codes = set(_REF.findall(authority)) | set(ids)
        uncertain = [
            clause for clause in current if (_ACTIVITY.search(clause) or codes.intersection(_REF.findall(clause)))
            and clause not in (anchor, scope)
            and not _covers_followon(clause)
            and not re.fullmatch(r"回复(?:工单|来函|申请).+申请", clause)
            and not _REPLACES.fullmatch(clause)
            and not (replaces and _prior_to(clause, anchor))
        ]
        if not uncertain:
            return scope
    return ""


def signoff_proof(signoff, clauses, current):
    actor, order = signoff["actor"], signoff["order_ref"]
    if not (_mentioned(order, clauses) and actor):
        return False
    role = _compact(signoff["role"])
    actor = _compact(actor)
    try:
        signed_at, authorized_at = _clock(signoff["at"]), _clock(signoff["authority_at"])
    except ValueError:
        return False
    expected_scope = _compact(signoff["scope"])
    signed, delegated = set(), set()
    basis = _compact(signoff["authority_basis"])
    codes = set(_REF.findall(basis))
    issuer = re.split(r"授权登记|授权记录|委托书|授权书|签发|登记|作出|委托|授权", basis, 1)[0]
    if not issuer or issuer == basis:
        return False
    issuer = re.escape(issuer)
    record_kind = r"(?:授权登记|授权记录|委托书|授权书|书面委托)"
    record_code = r"(?:编号|号)?(?:" + "|".join(map(re.escape, sorted(codes))) + ")" if codes else ""
    record_anchor = re.compile(
        rf"{issuer}(?:已经|已)?(?:签发|登记|发布|出具|保存)?{record_kind}{record_code}(?:载明|记录|记载)?[：:]?"
    )
    basis_ref = rf"(?:(?:该|此|这份|上述)?{record_kind}(?:{record_code})?(?:明确|载明|记载)?[：:]?)"
    coverage = rf"(?:{re.escape(expected_scope)}|(?:本工单|本单|该单)?(?:全范围|全单|整单|全部范围))"
    person = rf"(?:(?:{re.escape(role)})?{re.escape(actor)}|{re.escape(actor)}[（(]{re.escape(role)}[）)])"
    delegation = re.compile(
        rf"(?:明确|正式|已经|已)?(?:委托|授权|指定|委任)(?:由|给)?{person}"
        rf"(?:代表(?:本方|客户方|客户))?"
        rf"(?:(?:就|对|针对){coverage}(?:签认|签署|验收|签字)"
        rf"|(?:签认|签署|验收|签字)(?:{coverage}|权限(?:涵盖|覆盖){coverage}))"
    )
    quotes = r'[“”"「」]'
    for index, line in enumerate(clauses):
        actual = _at(line, signed_at)
        # The actor performs sign-off in the affirmative, within the recorded scope.
        title = rf"{person}(?:已|正式)?"
        sign_kind = r"(?:最终签认|最终验收|终验)" if signoff["kind"] == "final" else r"(?:抽样签认|抽样验收|抽验|签认)?"
        if actual:
            actual = re.sub(quotes, "", actual)
            if (re.fullmatch(rf"{title}(?:签认|签署|确认|完成|通过){coverage}{sign_kind}", actual)
                    or re.fullmatch(rf"{title}(?:就|对|针对){coverage}(?:作出|签署|完成|通过|签字确认){sign_kind}", actual)):
                signed.add(line)
        grant = _at(line, authorized_at)
        if grant:
            grant = re.sub(quotes, "", grant)
            direct = re.match(rf"^{issuer}[：:，]?", grant)
            if direct and not codes and delegation.fullmatch(grant[direct.end():]):
                delegated.add(line)
            if record_anchor.fullmatch(grant):
                for position, statement in enumerate(clauses):
                    cleaned = re.sub(quotes, "", statement)
                    linked = position == index + 1 or bool(codes.intersection(_REF.findall(cleaned)))
                    cleaned = re.sub(rf"^{basis_ref}", "", cleaned)
                    if linked and delegation.fullmatch(cleaned):
                        delegated.update((line, statement))
    if not signed or not delegated:
        return False
    replaces = any(_REPLACES.fullmatch(line) for line in clauses)
    unexplained = [
        line for line in current if _SIGN.search(line) and line not in signed | delegated
        and (actor in line or _compact(order) in line or _WORK_AREA.search(line) or _CLOCK.search(line)
             or codes.intersection(_REF.findall(line)) or re.search(r"撤回|取消|作废|重新|仍待|待再次", line))
        and not _REPLACES.fullmatch(line) and not (replaces and any(_prior_to(line, event) for event in signed))
    ]
    return not unexplained


def _finished(line, owner):
    source = _without_clock(line)
    owner = _compact(owner)
    if owner and source.startswith(owner):
        source = source[len(owner):].lstrip("，:：")
    return re.fullmatch(
        r"(?:(?:换件|更换部件|完成更换)(?:、|并)(?:复位|复原)(?:并记录)?|处理记录确认|维修记录显示|处理记录载明|记录)?"
        r"(?:维修|更换|修复|处理|处置)(?:均)?(?:已)?(?:完成|完毕)", source
    ) is not None


def _passed(line):
    line = _without_clock(line)
    scope = r"(?:各班次|每个班次|白班(?:与|和|、)夜班|全部点位|全部范围|全范围|全单|整单)"
    check = r"(?:复测|复验|测试|验证|核验)"
    passed = r"(?:均|全部|均已|已|一致)?通过(?:，相关(?:复测|核验|验证)记录齐备)?"
    return re.fullmatch(rf"(?:{scope}{check}(?:结果)?{passed}|{check}(?:结果)?[：:]{scope}{passed})", line) is not None


def _cleared(line):
    line = _without_clock(line)
    return re.fullmatch(
        r"(?:(?:关单|工单|处理)?(?:检查项|清单|检查|核查|复查)(?:逐项)?(?:复核|查验|确认)?[，:：])?"
        r"(?:目前|当前)?(?:(?:没有|无|未发现|已消除)(?:未处理的?|未解决的?)?(?:任何)?(?:关键|阻断性)(?:遗留|问题|异常)(?:项)?"
        r"|(?:关键|阻断性)(?:遗留|问题|异常)(?:项)?(?:已全部|均已|已)(?:消除|处理完毕|关闭|清零))", line
    ) is not None


def work_proof(work, cited, current, signed_at):
    if not _mentioned(work["order_ref"], cited):
        return "verification"
    if not any(_finished(line, work["handling_owner"]) for line in cited):
        return "handling"
    checks = [line for line in cited if _passed(line)]
    if not checks:
        return "verification"
    verifier = re.escape(_compact(work["verification_owner"]))
    scope = r"(?:全范围|全单|整单|全部点位|白班和夜班全范围|各班次)"
    performed = re.compile(rf"(?:{verifier})?(?:已|正式)?(?:完成|进行了){scope}(?:复测|复验|验证|核验)")
    replaces = any(_REPLACES.fullmatch(line) for line in cited)
    order_header = f"工单{_compact(work['order_ref'])}:"
    first_order_line = next((index for index, line in enumerate(current) if line.startswith(order_header)), -1)
    topic = current[first_order_line].removeprefix(order_header) if first_order_line >= 0 else ""
    scope_only = _CHECK_TASK_SCOPE.fullmatch(topic) and not _CHECK_STATE.search(topic)
    unresolved_checks = [
        line for index, line in enumerate(current) if _CHECK.search(line)
        and not (_passed(line) or performed.fullmatch(_without_clock(line))
                 or (index + 1 == first_order_line and _CHECK_TITLE.fullmatch(line))
                 or (index == first_order_line and scope_only)
                 or _REPLACES.fullmatch(line)
                 or (replaces and any(_prior_to(line, check) for check in checks)))
    ]
    if unresolved_checks:
        return "verification"
    clears = [line for line in cited if _cleared(line)]
    if not clears or any(
        _OPEN_AREA.search(line) and not _cleared(line) and not _REPLACES.fullmatch(line)
        and not (replaces and any(_prior_to(line, cleared) for cleared in clears))
        for line in current
    ):
        return "critical"
    if replaces and any(_CHECK.search(line) and not _passed(line)
                        and not performed.fullmatch(_without_clock(line)) and _CLOCK.search(line)
                        for line in current):
        stamp = _clock(signed_at)
        if not all(_signed_after(stamp, event) for event in checks + clears):
            return "signoff"
    return None


def closure_proof(work, cited):
    try:
        stamp = _clock(work["closed_at"])
    except ValueError:
        return False
    actor, event, order = (_compact(work[key]) for key in ("closed_actor", "closed_event", "closed_ref"))
    for clause in cited:
        record = _at(clause, stamp)
        if record and re.fullmatch(
            rf"{re.escape(actor)}(?:已|正式)?(?:关闭|关单|闭单)(?:工单)?{re.escape(order)}"
            rf"[，:：](?:关闭|关单|闭单)?(?:流水|事件)(?:号|编号)?[：:]?{re.escape(event)}", record
        ):
            return True
    return False
