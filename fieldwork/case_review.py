"""After-sales review rules for verified correspondence and work-order passages."""

import re
from datetime import datetime

from .case_prose import _clauses, closure_proof, demo_proof, natural_body, signoff_proof, work_proof
from .demo_authorization import assess


_FACT_LINE = re.compile(r"\[FW:([a-z][a-z0-9_]*)=([^\]\r\n]*)\]")
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
_SIGNOFF_TEXT = (
    "order_ref", "actor", "role", "at", "scope", "authority_actor", "authority_at",
    "authority_scope", "authority_basis", "authority_owner",
)
_WORK_TEXT = (
    "order_ref", "scope", "verification_scope", "critical_detail", "critical_owner",
    "handling_owner", "verification_owner", "closed_ref", "closed_scope", "closed_at",
    "closed_actor", "closed_event",
)
_WORK_DETAILS = ("handling_detail", "verification_detail")


def paired_sources(evidence, correspondence_id, work_order_id):
    """Accept distinct, same-run, already verified passages for both business documents."""
    ids = correspondence_id, work_order_id
    if not all(isinstance(key, str) and key for key in ids) or correspondence_id == work_order_id:
        raise ValueError("case_review_invalid_materials")
    materials = {key: [] for key in ids}
    for row in evidence:
        material_id = row.get("material_id")
        if material_id in materials and row.get("producer_run_id") != "seed":
            materials[material_id].append(row)
    letters, orders = materials.values()
    if not letters or not orders:
        raise ValueError("case_review_missing_evidence")
    rows = letters + orders
    if any(not isinstance(row.get(key), str) or not row[key] for row in rows
           for key in ("id", "source_id", "consumer_run_id", "text")):
        raise ValueError("case_review_invalid_evidence")
    letter_sources = {row["source_id"] for row in letters}
    order_sources = {row["source_id"] for row in orders}
    if (len({row["id"] for row in rows}) != len(rows)
            or len({row["consumer_run_id"] for row in rows}) != 1
            or len(letter_sources | order_sources) != 2
            or len(letter_sources) != 1 or len(order_sources) != 1):
        raise ValueError("case_review_invalid_evidence")
    return letters, orders


def _date(value):
    try:
        if "T" in value:
            parsed = datetime.fromisoformat(value)
            if parsed.utcoffset() is not None:
                return parsed
    except (ValueError, TypeError):
        pass
    return None


def _decision(signoff, work):
    if signoff["kind"] in ("none", "withdrawn"):
        return "blocked", "signoff"

    approval_time, authority_time = _date(signoff["at"]), _date(signoff["authority_at"])
    if (
        not all(signoff[key] for key in ("actor", "role", "scope", "authority_basis"))
        or not work["order_ref"] or work["order_ref"] != signoff["order_ref"]
        or signoff["actor"] != signoff["authority_actor"]
        or signoff["scope"] != signoff["authority_scope"]
        or signoff["authority_kind"] != signoff["kind"]
        or approval_time is None or authority_time is None or authority_time > approval_time
    ):
        return "authority_unknown", "authority"
    if signoff["kind"] == "batch":
        return "batch_only", "batch"
    if not work["scope"] or signoff["scope"] != work["scope"]:
        return "authority_unknown", "authority"

    if work["handling_state"] != "completed":
        return "blocked", "handling"
    if work["verification_state"] != "passed" or work["verification_scope"] != work["scope"]:
        return "blocked", "verification"
    if work["critical_open"] != "no":
        return "blocked", "critical"
    if work["closure_state"] == "recorded":
        closed_time = _date(work["closed_at"])
        if (
            work["closed_ref"] != work["order_ref"] or work["closed_scope"] != work["scope"]
            or not work["closed_actor"] or not work["closed_event"]
            or closed_time is None or closed_time < approval_time
        ):
            return "blocked", "closure"
        return "closed", "closed"
    return "closable", "closable"


def _clean(value, *, required=False, maximum=500):
    if not isinstance(value, str):
        raise ValueError("case_review_invalid_field")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("case_review_invalid_field") from None
    value = value.strip()
    if len(value) < int(required) or len(value) > maximum:
        raise ValueError("case_review_invalid_field")
    return value


def _choice(value, choices):
    if value not in choices:
        raise ValueError("case_review_invalid_field")
    return value


def _refs(refs, rows):
    allowed = {row["id"] for row in rows}
    if (not isinstance(refs, list) or not 1 <= len(refs) <= len(allowed)
            or any(not isinstance(ref, str) or ref not in allowed for ref in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("case_review_invalid_reference")
    return refs.copy()


def _keys(value, expected):
    if not isinstance(value, dict) or value.keys() != set(expected):
        raise ValueError("case_review_invalid_field")
    return value


def _codes(values):
    if (not isinstance(values, list) or len(values) not in (0, 2)
            or any(not isinstance(code, str) or not _CODE.fullmatch(code) for code in values)
            or len(set(values)) != len(values)):
        raise ValueError("case_review_invalid_samples")
    return values.copy()


def _samples(values):
    if not isinstance(values, list) or len(values) not in (0, 2):
        raise ValueError("case_review_invalid_samples")
    pairs = [_keys(value, ("sample_id", "evidence_code")) for value in values]
    for key in ("sample_id", "evidence_code"):
        _codes([pair[key] for pair in pairs])
    return sorted((dict(pair) for pair in pairs), key=lambda pair: pair["sample_id"])


def _has_code(code, text):
    return re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(code)}(?![A-Za-z0-9_.-])", text) is not None


def _index_pairs(record):
    return [
        {"sample_id": record.get(f"sample_{index}_id", ""),
         "evidence_code": record.get(f"sample_{index}_evidence", "")}
        for index in (1, 2)
    ]


def _has_sample_pairs(samples, rows, *, fixture=False):
    record, _ = _fact_record(rows) if fixture else ({}, [])
    indexed = _index_pairs(record)
    if any(any(pair.values()) for pair in indexed):
        return all(pair in indexed for pair in samples)

    # For prose, require a distinct clause pairing one cited sample and one code.
    # Co-occurrence anywhere on a page could silently swap two valid code values.
    clauses = [clause for row in rows for clause in re.split(r"[\n，；。;]", natural_body(row["text"]))]
    for pair in samples:
        other = next(item for item in samples if item != pair)
        matching_clauses = [
            clause for clause in clauses
            if all(_has_code(value, clause) for value in pair.values())
        ]
        if not matching_clauses or any(any(_has_code(value, clause) for value in other.values())
                                       for clause in matching_clauses):
            return False
    return True


def validate_case_review(review, evidence, correspondence_id, work_order_id, *, fixture=False, complete=True):
    letters, orders = paired_sources(evidence, correspondence_id, work_order_id)
    _keys(review, (
        "determination", "reason", "next_owner", "next_check", "evidence_ids", "signoff",
        "work_order", "demo_use", "demo_scope", "demo_approved_at", "demo_authority",
        "demo_evidence_ids", "demo_sample_ids", "samples",
    ))
    signoff = _keys(review["signoff"], (*_SIGNOFF_TEXT, "kind", "authority_kind", "evidence_ids"))
    work_fields = (
        *_WORK_TEXT, "handling_state", "verification_state", "critical_open", "closure_state", "evidence_ids",
    )
    raw_work = review["work_order"]
    if not isinstance(raw_work, dict) or not set(work_fields) <= raw_work.keys() <= set(work_fields + _WORK_DETAILS):
        raise ValueError("case_review_invalid_field")
    work = raw_work
    signoff = {
        **{key: _clean(signoff[key]) for key in _SIGNOFF_TEXT},
        "kind": _choice(signoff["kind"], ("none", "batch", "final", "withdrawn")),
        "authority_kind": _choice(signoff["authority_kind"], ("batch", "final", "unknown")),
        "evidence_ids": _refs(signoff["evidence_ids"], letters),
    }
    work = {
        **{key: _clean(work[key]) for key in _WORK_TEXT},
        "handling_state": _choice(work["handling_state"], ("completed", "pending", "unknown")),
        "verification_state": _choice(work["verification_state"], ("passed", "pending", "unknown")),
        "critical_open": _choice(work["critical_open"], ("yes", "no", "unknown")),
        "closure_state": _choice(work["closure_state"], ("recorded", "unrecorded", "unknown")),
        "evidence_ids": _refs(work["evidence_ids"], orders),
    }
    cited_work = [row for row in orders if row["id"] in work["evidence_ids"]]
    for key in _WORK_DETAILS:
        excerpt = _clean(raw_work.get(key, ""), maximum=240)
        work[key] = excerpt if excerpt and any(excerpt in row["text"] for row in cited_work) else ""
    references = _refs(review["evidence_ids"], letters + orders)
    if not set(signoff["evidence_ids"] + work["evidence_ids"]).issubset(references):
        raise ValueError("case_review_invalid_reference")

    determination, check = _decision(signoff, work)
    if review["determination"] != determination:
        raise ValueError("case_review_inconsistent_determination")
    demo_use = _choice(review["demo_use"], ("customer", "internal", "pending"))
    demo_references = _refs(review["demo_evidence_ids"], letters)
    demo_scope, demo_at, demo_authority = (
        _clean(review[key]) for key in ("demo_scope", "demo_approved_at", "demo_authority")
    )
    letter_facts, _ = _fact_record(letters) if fixture else ({}, [])
    if fixture and demo_use == "customer" and (
        not demo_scope or not demo_authority or _date(demo_at) is None
        or not work["order_ref"] or signoff["order_ref"] != work["order_ref"]
        or letter_facts.get("demo_use", "customer") != "customer"
        or letter_facts.get("demo_scope", demo_scope) != demo_scope
        or _date(letter_facts.get("demo_approved_at", demo_at)) != _date(demo_at)
    ):
        raise ValueError("case_review_invalid_demo_authority")

    samples, demo_ids = _samples(review["samples"]), sorted(_codes(review["demo_sample_ids"]))
    declared_ids = [letter_facts.get(key, "") for key in ("demo_sample_1", "demo_sample_2")]
    cited_orders = [row for row in orders if row["id"] in work["evidence_ids"]]
    cited_demo = [row for row in letters if row["id"] in demo_references]
    if (demo_ids and (demo_use != "customer" or any(declared_ids) and sorted(declared_ids) != demo_ids)
            or any(not any(_has_code(code, row["text"] if fixture else natural_body(row["text"]))
                           for row in cited_demo) for code in demo_ids)
            or samples and (
                [pair["sample_id"] for pair in samples] != demo_ids
                or not _has_sample_pairs(samples, cited_orders, fixture=fixture)
            )):
        raise ValueError("case_review_invalid_samples")

    for key in ("reason", "next_owner", "next_check"):
        _clean(review[key], required=True)
    reason, owner, next_check = _follow_up(check, signoff, work)
    result = {
        "determination": determination,
        "reason": reason,
        "next_owner": owner,
        "next_check": next_check,
        "evidence_ids": references,
        "signoff": signoff,
        "work_order": work,
        "demo_use": demo_use,
        "demo_scope": demo_scope,
        "demo_approved_at": demo_at,
        "demo_authority": demo_authority,
        "demo_evidence_ids": demo_references,
        "demo_sample_ids": demo_ids,
        "samples": samples,
    }
    if fixture:
        return result
    return bind_case_prose(result, letters, orders, complete)


def bind_case_prose(review, letters, orders, complete=True):
    signoff, work = review["signoff"], review["work_order"]
    letter_body, work_body = _clauses(letters), _clauses(orders)
    work_rows = [row for row in orders if row["id"] in work["evidence_ids"]]
    work_cited = _clauses(work_rows)
    closure_supported = work["closure_state"] == "recorded" and complete and closure_proof(work, work_cited)
    if work["closure_state"] == "recorded" and not closure_supported:
        work.update(closure_state="unknown", closed_event="", closed_actor="", closed_at="")
    legacy_scope = ""
    matched_samples = bool(review["samples"] and _has_sample_pairs(review["samples"], work_rows))
    if complete and review["demo_use"] == "customer" and matched_samples and review["demo_scope"]:
        demo_cited = _clauses([row for row in letters if row["id"] in review["demo_evidence_ids"]])
        legacy_scope = demo_proof(review, demo_cited, letter_body)
    scope, authorization = assess(review, letters, work_rows, complete, legacy_scope)
    if scope and not matched_samples:
        scope = ""
        authorization["findings"] = [finding for finding in authorization["findings"]
                                     if finding["kind"] in {"live_access", "review_owner"}]
        authorization["gaps"].append("核对两份样本的原始工单、工单编号及各自的依据码。")
    if not scope and review["demo_use"] == "customer":
        review.update(demo_use="pending", demo_scope="", demo_approved_at="", demo_authority="",
                      demo_sample_ids=[], samples=[])
    elif scope:
        review["demo_scope"] = scope

    if signoff["kind"] in {"batch", "final"}:
        signoff_cited = _clauses([row for row in letters if row["id"] in signoff["evidence_ids"]])
        if not complete or not signoff_proof(signoff, signoff_cited, letter_body):
            signoff.update(kind="none", actor="", role="", scope="", at="", authority_basis="")
            review.update(determination="authority_unknown", reason="本次正文尚不足以核实签认、授权人、时间及适用范围。",
                          next_owner=signoff["authority_owner"] if signoff["authority_owner"] and any(
                              signoff["authority_owner"].replace(" ", "") in part for part in letter_body) else "客户授权负责人",
                          next_check="核对同一工单的签认原件、委托授权、签认时点和覆盖范围。")
        elif review["determination"] in {"closable", "closed"}:
            gap = work_proof(work, work_cited, work_body, signoff["at"])
            if not gap and review["determination"] == "closed" and not closure_supported:
                gap = "closure"
            if gap:
                if gap == "critical":
                    work.update(critical_open="unknown", critical_detail="")
                elif gap == "verification":
                    work.update(verification_state="unknown")
                elif gap == "handling":
                    work.update(handling_state="unknown")
                reason, owner, check = _follow_up(gap, signoff, work)
                if gap == "signoff":
                    reason = "有复测或处理更新，原签认未能覆盖更新后的结果。"
                review.update(determination="blocked", reason=reason, next_owner=owner, next_check=check)
    review["prose_basis"] = bool(scope)
    review["demo_authorization"] = authorization
    return review


def _fact_record(rows):
    """Read explicit fields in controlled PDFs. The live model receives the cited prose."""
    values, references = {}, []
    for row in rows:
        for line in row["text"].splitlines():
            match = _FACT_LINE.fullmatch(line.strip())
            if match is None:
                continue
            key, value = match.groups()
            value = value.strip()
            if key in values and values[key] != value:
                raise ValueError("case_review_conflicting_facts")
            values[key] = value
            if row["id"] not in references:
                references.append(row["id"])
    return values, references


def replay_pending_access(letters, work_order_ref):
    facts, references = _fact_record(letters)
    if facts.get("order_ref") == work_order_ref and facts.get("live_read") == "pending":
        return _clean(facts.get("live_read_owner", "")), references
    return "", []


def _follow_up(check, signoff, work):
    authority_owner = signoff["authority_owner"] or "客户授权负责人"
    order_owner = "工单负责人"
    handling = work["handling_detail"] or "补齐处理记录"
    verification = work["verification_detail"] or "补齐未覆盖的班次或范围并记录结果"
    needs_verification = work["verification_state"] == "pending" or bool(
        work["verification_scope"] and work["verification_scope"] != work["scope"]
    )
    if check in ("batch", "signoff"):
        reason = (f"现有签认仅适用于{signoff['scope']}，全单最终确认仍待取得。" if check == "batch"
                  else "当前没有可用的客户最终签认。")
        if work["critical_open"] == "yes":
            detail = work["critical_detail"] or "工单仍有关键遗留。"
            return (reason + detail, work["critical_owner"] or order_owner,
                    "复核关键遗留并记录处理和复测结果，再取得适用的最终签认。")
        if work["handling_state"] == "pending":
            later = f"随后由{work['verification_owner'] or order_owner}{verification}。" if needs_verification else ""
            return (reason + "工单仍待处理。", work["handling_owner"] or order_owner,
                    f"{handling}。{later}再取得适用的最终签认。")
        if needs_verification:
            return (reason + "工单尚缺全范围验证。", work["verification_owner"] or order_owner,
                    f"{verification}，再取得适用的最终签认。")
        return reason, authority_owner, "取得有权人对本单完整范围的有效最终确认。"

    return {
        "authority": ("现有签认的主体、授权、时间或适用范围无法对应到同一工单。",
                      authority_owner, "核对签认人身份、授权原件、签发时间及适用范围。"),
        "handling": ("处理记录尚未确认完成。", work["handling_owner"] or order_owner, handling + "。"),
        "verification": ("核验结果尚未覆盖全单。", work["verification_owner"] or order_owner, verification + "。"),
        "critical": (work["critical_detail"] or "关键遗留尚未核实清零。",
                     work["critical_owner"] or order_owner, "核实关键遗留的跨班处理和复测结果。"),
        "closure": ("已有的关单记录与签认时间或适用范围无法对应。",
                    order_owner, "核对关单事件编号、实际操作者、时点和适用范围。"),
        "closable": ("有权人已最终确认，处理及全单核验通过，未记录关键遗留。",
                     order_owner, "请有权操作者核对并办理关单，随后保留关单记录。"),
        "closed": ("工单有独立关单记录，其范围和时间与最终确认一致。",
                   work["closed_actor"], f"核对并保留关单事件 {work['closed_event']} 及对应依据。"),
    }[check]


def replay_case_review(evidence, correspondence_id, work_order_id):
    letters, orders = paired_sources(evidence, correspondence_id, work_order_id)
    letter, letter_refs = _fact_record(letters)
    record, work_refs = _fact_record(orders)
    if not letter.get("order_ref") or not record.get("order_ref"):
        raise ValueError("case_review_missing_facts")
    signoff = {
        **{key: letter.get(f"signoff_{key}", "") for key in ("actor", "role", "at", "scope")},
        **{key: letter.get(key, "") for key in _SIGNOFF_TEXT if not key in ("actor", "role", "at", "scope")},
        "kind": letter.get("signoff_kind", "none"),
        "authority_kind": letter.get("authority_kind", "unknown"),
        "evidence_ids": letter_refs,
    }
    work = {
        **{key: record.get(key, "") for key in (*_WORK_TEXT, *_WORK_DETAILS)},
        **{key: record.get(key, "unknown") for key in
           ("handling_state", "verification_state", "critical_open", "closure_state")},
        "scope": record.get("order_scope", ""),
        "evidence_ids": work_refs,
    }
    _choice(signoff["kind"], ("none", "batch", "final", "withdrawn"))
    determination, check = _decision(signoff, work)
    reason, owner, next_check = _follow_up(check, signoff, work)
    demo_use = _choice(letter.get("demo_use", "pending"), ("customer", "internal", "pending"))
    scope, approved_at, demo_authority = (
        letter.get(key, "") for key in ("demo_scope", "demo_approved_at", "demo_authority")
    )
    if letter["order_ref"] != record["order_ref"] or demo_use == "customer" and (
        not scope or _date(approved_at) is None or not demo_authority
    ):
        demo_use = "pending"

    demo_ids, samples = [], []
    if demo_use == "customer":
        authorized = [letter.get(f"demo_sample_{index}", "") for index in (1, 2)]
        if all(authorized):
            demo_ids = _codes(authorized)
        proposed = _index_pairs(record)
        if (demo_ids and all(all(pair.values()) for pair in proposed)
                and {pair["sample_id"] for pair in proposed} == set(demo_ids)):
            samples = proposed

    return validate_case_review({
        "determination": determination,
        "reason": reason,
        "next_owner": owner,
        "next_check": next_check,
        "evidence_ids": work_refs + letter_refs,
        "signoff": signoff,
        "work_order": work,
        "demo_use": demo_use,
        "demo_scope": scope,
        "demo_approved_at": approved_at,
        "demo_authority": demo_authority,
        "demo_evidence_ids": letter_refs,
        "demo_sample_ids": demo_ids,
        "samples": samples,
    }, evidence, correspondence_id, work_order_id, fixture=True)


def prepared_pair_matches(project, samples):
    return bool(samples) and project.get("sample_prepared") is True and _samples(
        project.get("prepared_samples", [])
    ) == samples
