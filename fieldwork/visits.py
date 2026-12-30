"""Local, operator-owned visit revisions, separate from draft and model input."""

from hashlib import sha256
import json
import re

from fieldwork.diagnosis_evidence import anchors, source_detail, validated_text
from fieldwork.field_questions import FIELDS, LIMIT, coverage, inspection
from fieldwork.field_samples import compare_pair, pair_question, rank_samples, row_label, row_prompt
from fieldwork.service import FieldworkError
from fieldwork.store import json_text

VISIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnosis_visit (
    project TEXT NOT NULL REFERENCES diagnosis_project(id),
    revision INTEGER NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL,
    basis TEXT NOT NULL, note TEXT NOT NULL, PRIMARY KEY(project, revision), UNIQUE(project, key)
);
CREATE TABLE IF NOT EXISTS diagnosis_visit_withdrawal (
    material TEXT PRIMARY KEY REFERENCES diagnosis_material(id), generation INTEGER NOT NULL
);
"""
_PAIR_KEYS = {"left", "right", "mode"}
_SELECTION = {"material", "anchor", "supplement", "passage", "run"} | _PAIR_KEYS


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _changed():
    return FieldworkError("visit_changed", "选择、资料或授权已变化。请重新读取后再核对。", 409)


def _invalid():
    return FieldworkError("invalid_visit", "请核对样本、问题与选择。", 422)


def _locator(record):
    return {key: record[key] for key in ("material_id", "version", "anchor")}


def _timing_prompt(text):
    # Keep clock comparisons conditional. Dates, event IDs and clock offsets can differ.
    signals, writes, confirmations = set(), set(), set()
    for match in re.finditer(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)\s*([^，。；\n\d]{1,20})", text):
        stamp = f"{int(match[1]):02d}:{match[2]}"
        if re.search("亮灯|触发|首次亮|首次完成|signal|trigger", match[3], re.I):
            signals.add(stamp)
        if re.search("写入|登记|补记|written|write", match[3], re.I):
            writes.add(stamp)
        if re.search("确认|acknowledg", match[3], re.I):
            confirmations.add(stamp)
    if len(signals) != 1 or len(writes) > 1:
        return None
    signal = signals.pop()
    if not writes:
        if len(confirmations) == 1 and re.search("接收|收到|receiv", text, re.I):
            confirmed = confirmations.pop()
            return dict(opening=f"能指一下，哪条记录能分清 {signal} 触发后何时收到、是否到 {confirmed} 才确认？",
                        gap="先核对是否同一笔。确认时间不能代替收到时间。")
        if not re.search("写入|补记|written|write", text, re.I):
            return None
        opening = f"能找到 {signal} 这笔的首次写入时间吗？"
    elif (write := writes.pop()) > signal:
        opening = f"若是同一天同一笔，{signal} 在 {write} 写入之前。那一刻接收端读到了什么，谁随后介入？"
    else:
        opening = f"能核对是否同一笔吗？{write} 写入后何时可见，{signal} 触发时接收端实际读到了什么？"
    return dict(opening=opening, gap="先核对是否同一笔、时间是否可比。写入时间不能代替实际读取。")


def _passage_question(record):
    label = f"第 {record['page_start']} 页" if record["kind"] == "pdf" else f"第 {record['line_start']} 行"
    words = {
        "role": "先确认谁能说明这段记录",
        "opening": f"能从{label}挑一个具体例子吗？当时有哪些选择，哪份原始记录能帮助区分？",
        "alternative": "可能写的是约定，也可能记录了实际做法。",
        "stop_condition": "若只有安排或许可，先核对范围，演示只用获准副本。拿到原始记录后再判断。",
        "gap": "谁做了什么、发生时间和适用范围仍待确认。",
        "keep": "保留原话和使用限制。",
    }
    text = record["text"]
    if re.search("副本|模拟|演练|replay|simulation", text, re.I):
        words.update(opening=f"{label}提到的范围内，允许用哪个例子核对？哪些动作不能做？",
                     gap="是否做过、能否代表实际情形都待确认。")
    elif re.search("确认当次实读|已核实同笔读取|verified read", text, re.I):
        words.update(opening=f"能沿{label}找到同一次读取的原始依据吗？若有，后续动作是谁触发的？",
                     gap="先核对是否同一次读取，再确认是哪一步改变了结果。")
    elif timing := _timing_prompt(text):
        words.update(timing)
    return words


def _follow_up(words, record, label):
    text = record.get("text", "")
    if re.search(r"回填|推算|推导|照抄|补填|(?:不能|并非|不是|不算|不具).{0,8}独立|(?:后来|事后).{0,18}(?:抄|记|填)|derived|copied|inferred|backfill", text, re.I):
        owner = re.search(r"(?:只有|仅)([\u4e00-\u9fff]{1,12}?)(?:有|保留|持有|能调|保存|留着)", text)
        if not owner:
            owner = re.search(r"(?:^|[。！？\n，；])([\u4e00-\u9fff]{2,8}?)(?:能|可|能够)(?:导出|调取|提供|回放)", text)
        return {**words, "role": owner[1] if owner else "原始记录保管人",
                "opening": f"能调出「{label}」对应的原始请求，回放当时实际看到的内容和动作吗？",
                "alternative": "若两栏来自同一次观察，就不能互相印证。",
                "gap": "需确认补件所说的来源关系，并用同一事件的原始流水核对。",
                "keep": "原表仍可定位样本，暂缓让原填表人重复报数。"}
    if re.search("副本|模拟|演练|replay|simulation", text, re.I):
        return {**words, "opening": f"关于「{label}」，可以用什么副本核对？能否另找原始记录对照？",
                "gap": "演示范围、是否做过和原始动作仍需分开核对。"}
    if re.search("确认当次实读|已核实同笔读取|verified read", text, re.I):
        return {**words, "opening": f"能在「{label}」找到同次读取的依据吗？若能，下一步动作是谁触发的？",
                "gap": "确认读取仍不能证明动作由它触发。"}
    if timing := _timing_prompt(text):
        return {**words, **timing}
    return {**words, "opening": f"能指给我看，哪一处会改变对「{label}」的判断吗？",
            "gap": "两份记录的关系和各自能说明的范围待核。"}


class VisitBook:
    def __init__(self, workspace):
        self.ws = workspace

    def _index(self, db, project):
        info = self.ws._project(db, project)
        materials = db.execute("""
            SELECT m.id, m.version, m.kind, m.active, m.grant_id, w.generation
            FROM diagnosis_material m LEFT JOIN diagnosis_visit_withdrawal w ON w.material=m.id
            WHERE m.project=? ORDER BY m.rowid
        """, (project,)).fetchall()
        available = {m["id"]: m for m in materials if m["active"] and (not m["generation"] or m["grant_id"])
                     and (m["kind"] != "pdf" or self.ws.mke is not None)}
        generations = {m["id"]: m["generation"] for m in materials}
        latest = db.execute("""SELECT * FROM diagnosis_run WHERE project=? AND status='ready'
                               ORDER BY rowid DESC LIMIT 1""", (project,)).fetchone()
        model = self.ws._proposal_view(db, latest).get("next_question") if latest else None
        draft = self.ws._draft(db, project, info["head"])
        basis = _digest([list(map(tuple, materials)), latest["id"] if latest else None,
                         draft["id"], draft["grant_id"], self.ws.destination, bool(model)])
        rows = db.execute("""SELECT revision, basis, note FROM diagnosis_visit WHERE project=?
                             ORDER BY revision DESC LIMIT 20""", (project,)).fetchall()
        history = []
        incoming = []
        for row in rows:
            note = json.loads(row["note"])
            inventory = note.pop("inventory", None)
            if not history and inventory is not None:
                incoming = [key for key, m in available.items()
                            if key not in inventory and m["version"] == 1 and not m["generation"]]
            dependencies = note.pop("generations")
            hidden = any(generations.get(key) != value for key, value in dependencies.items())
            if note["run_id"]:
                run = self.ws._run(db, project, note["run_id"])
                hidden |= not self.ws._question_current(db, run, json.loads(run["basis"]))
            history.append({"revision": row["revision"], "hidden": True} if hidden else note)
        serial = rows[0]["revision"] if rows else 0
        current = history[0] if history and not history[0].get("hidden") else None
        return {"revision": _digest([project, serial, basis]), "serial": serial, "current": current,
                "history": history, "changed": bool(rows and rows[0]["basis"] != basis),
                "available": list(available), "incoming": incoming, "model": model}, available, basis

    def _detail(self, db, project, available, identity, anchor):
        if identity not in available:
            raise _changed()
        material = self.ws._material(db, project, identity)
        data = json.loads(material["data"])
        locators = anchors(material["kind"], data)
        if anchor not in locators:
            raise _changed()
        return source_detail(self.ws.directory / project, self.ws.mke, material, data, anchor, "operator")

    def _select(self, db, project, index, available, selection):
        if (not isinstance(selection, dict) or selection.keys() - _SELECTION
                or any(not isinstance(v, str) or not v for v in selection.values())):
            raise _invalid()
        model, current = index["model"], index["current"]
        if not selection and current and all(ref["material_id"] in available
                                             for ref in (current["case"], current["comparison"]) if ref):
            selection = current["selection"]
            # Only the default view can recover the original sample. Explicit
            # requests for an obsolete passage still fail the version check.
            if "supplement" in selection and selection["supplement"] not in available:
                selection = {k: v for k, v in selection.items() if k not in ("supplement", "passage")}
        if not selection and model and all(ref["material_id"] in available
                                           for ref in (model["case"], model["comparison"]) if ref):
            selection = {"run": model["run_id"]}
        if not available and not selection:
            return dict(selection={}, suggestion=None, records=[], options=[], why="")
        if ("passage" in selection) != ("supplement" in selection):
            raise _invalid()
        if "run" in selection:
            if selection.keys() - {"run", "passage", "supplement"}:
                raise _invalid()
            run = self.ws._run(db, project, selection["run"])
            model = self.ws._proposal_view(db, run).get("next_question") if run["status"] == "ready" else None
            if not model or model["run_id"] != selection["run"]:
                raise _changed()
            records = [self._detail(db, project, available, ref["material_id"], ref["anchor"])
                       for ref in (model["case"], model["comparison"]) if ref]
            selected = dict(selection=selection, suggestion=model, records=records, options=[],
                            why="诊断提议，核查范围仅限本轮模型实际收到的记录。")
        else:
            selected = self._local(db, project, available, selection)
        if "supplement" in selection:
            self._supplement(db, project, available, selected)
        return selected

    def _local(self, db, project, available, selection):
        mid = selection.get("material") or next(
            (key for key in reversed(available) if available[key]["kind"] == "csv"), next(reversed(available), None))
        if mid not in available:
            raise _changed()
        material = self.ws._material(db, project, mid)
        data = json.loads(material["data"])
        kind = material["kind"]
        locators = anchors(kind, data)
        other = None
        pair = None
        if kind == "csv":
            try:
                pair = compare_pair(**data, **{k: selection[k] for k in _PAIR_KEYS if k in selection})
            except ValueError:
                raise FieldworkError("invalid_pair", "请选两个不同的栏位和比较方式。文字或编号可按原文比较。", 422) from None
            if pair:
                selection = {**selection, "left": str(pair.left), "right": str(pair.right)}
                order = pair.order()
            else:
                ranks = rank_samples(**data)
                order = [i for i, _, _ in ranks]
            options = [{"anchor": locators[i], "label": row_label(data["columns"], data["rows"][i], i + 2)}
                       for i in order]
            anchor = selection.get("anchor", options[0]["anchor"])
            if anchor not in locators:
                raise _changed()
            if pair:
                i = locators.index(anchor)
                contrast = pair.contrast(data["rows"], i)
            else:
                i, contrast, why = next(entry for entry in ranks if locators[entry[0]] == anchor)
            if contrast is not None:
                other = locators[contrast]
            inspected = locators
        else:
            if _PAIR_KEYS.intersection(selection):
                raise _invalid()
            options = [{"anchor": a, "label": f"第 {n} {'段' if kind == 'text' else '页'}"}
                       for n, a in enumerate(locators, 1)]
            anchor = selection.get("anchor", locators[0])
            inspected = [anchor]
            why = "从这段原文开始，把约定、观察和待核问题分开。"
        record = self._detail(db, project, available, mid, anchor)
        label = next(o["label"] for o in options if o["anchor"] == anchor)
        records = [record]
        if other:
            records.append(self._detail(db, project, available, mid, other))
        if pair:
            words, why = pair_question(**data, pair=pair, i=i, other=contrast, label=label)
        elif kind == "csv":
            role, opening = row_prompt(data["columns"], data["rows"][i], label)
            words = {**inspection(label), "role": role, "opening": opening}
            if role == "记录经办人":
                words.update(role="先确认记录人", alternative="也可能是填写口径不同。",
                             keep="保留原表和行号。", gap="字段含义、填写人和适用时间待核。",
                             stop_condition="口径不一致就先停下比较，取同口径的记录再核。")
        else:
            words = _passage_question(record)
        scope = [coverage({**dict(available[mid]), "columns": data["columns"], "anchors": locators}, inspected)]
        question = {**words, "version": 1, "origin": "local", "project_id": project, "run_id": None,
                    "case": _locator(record), "comparison": _locator(records[1]) if other else None,
                    "supplement": None, "coverage": scope, "limit": LIMIT}
        result = dict(selection={**selection, "material": mid, "anchor": anchor}, records=records,
                      suggestion=question, options=options, why=why)
        if pair:
            result["pair"] = pair.scope(locators)
        return result

    def _supplement(self, db, project, available, selected):
        selection, records = selected["selection"], selected["records"]
        question = selected["suggestion"]
        sid, passage = selection["supplement"], selection["passage"]
        extra = self._detail(db, project, available, sid, passage)
        if any(_locator(r) == _locator(extra) for r in records):
            raise _invalid()
        records.append(extra)
        question["supplement"] = _locator(extra)
        src = self.ws._material(db, project, sid)
        payload = json.loads(src["data"])
        source_anchors = anchors(src["kind"], payload)
        passages = [passage]
        if src["kind"] == "text" and sid != question["case"]["material_id"]:
            # A heading, correction and record owner may occupy separate paragraphs.
            start = source_anchors.index(passage)
            passages = source_anchors[start:start + 3]
            context = [self._detail(db, project, available, sid, a) for a in passages[1:]]
            records.extend(context)
            extra = {"text": "\n".join(r["text"] for r in [extra, *context])}
        scope = question.setdefault("local_coverage", []) if question["run_id"] else question["coverage"]
        if scope and sid == scope[0]["material_id"]:
            scope[0]["inspected"] = list(dict.fromkeys([*scope[0]["inspected"], *passages]))
        else:
            scope.append(coverage({**dict(available[sid]), "columns": payload["columns"],
                                   "anchors": source_anchors}, passages))
        label = self._label(selected)
        question.update(_follow_up({k: question[k] for k in FIELDS}, extra, label))
        selected["why"] += "补件仅供对照，是否同一件、是否满足改变条件仍待核。"

    @staticmethod
    def _label(selected):
        source = selected["records"][0]
        return next((entry["label"] for entry in selected["options"] if entry["anchor"] == source["anchor"]),
                    f"《{source['title']}》{source['anchor']}")

    def read(self, project, selection):
        with self.ws._connect() as db:
            index, available, _ = self._index(db, project)
            return {**index, **self._select(db, project, index, available, selection)}

    def check(self, project, revision, selection, observation=None):
        with self.ws._connect() as db:
            index, available, _ = self._index(db, project)
            if revision != index["revision"] or not selection:
                raise _changed()
            selected = self._select(db, project, index, available, selection)
            if observation is not None:
                observation = validated_text(observation, "现场观察", 1200)
                label = self._label(selected)
                words = {k: selected["suggestion"][k] for k in FIELDS}
                return _follow_up(words, {"text": observation}, label)
            return {"revision": revision}

    def save(self, project, key, request):
        fingerprint = _digest(request)
        with self.ws._connect(write=True) as db:
            previous = db.execute("SELECT fingerprint,revision FROM diagnosis_visit WHERE project=? AND key=?",
                                  (project, key)).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise _changed()
                return {"revision": previous["revision"]}
            index, available, basis = self._index(db, project)
            if request.get("revision") != index["revision"]:
                raise _changed()
            selection = request.get("selection")
            words = request.get("words")
            decision = request.get("decision")
            if (not selection or not isinstance(words, dict) or words.keys() != set(FIELDS)
                    or decision not in ("needed", "deferred", "cancelled", "declined")):
                raise _invalid()
            selected = self._select(db, project, index, available, selection)
            question = selected["suggestion"]
            serial = index["serial"] + 1
            dependencies = {r["material_id"]: available[r["material_id"]]["generation"] for r in selected["records"]}
            note = {**question, **{k: validated_text(v, "现场问题", 360) for k, v in words.items()},
                    "revision": serial, "previous_revision": serial - 1 or None,
                    "generations": dependencies, "selection": selected["selection"],
                    "inventory": [row[0] for row in db.execute(
                        "SELECT id FROM diagnosis_material WHERE project=?", (project,))],
                    "scope": validated_text(request.get("scope", ""), "带走范围", 360, empty=True),
                    "decision": decision, "reason": validated_text(request.get("reason"), "选择理由", 600),
                    "observation": validated_text(request.get("observation", ""), "现场观察", 1200, empty=True)}
            db.execute("INSERT INTO diagnosis_visit(project,revision,key,fingerprint,basis,note) VALUES(?,?,?,?,?,?)",
                       (project, serial, key, fingerprint, basis, json_text(note)))
            return {"revision": serial}
