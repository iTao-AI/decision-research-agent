"""The single outbound preparation task and its readback in the local project."""

import json
import re
from datetime import datetime
from hashlib import sha256
from uuid import uuid4

from .bitable import BitableError, DONE_STATUS, IMMUTABLE_FIELDS, INITIAL_STATUS, RESULT_FIELDS, STATUS_FIELD
from .service import FieldworkError
from .store import json_text


_TASK = "准备两份走查样本并标出各自证据"
_PURPOSE = "模拟客户案例，仅供售后走查联调"
_CODE = re.compile(r"[A-Za-z0-9._-]{1,80}")


def _digest(value):
    return sha256(json_text(value).encode()).hexdigest()


def _conflict(code, message):
    return FieldworkError(code, message, 409)


def _receipt(error):
    return {"problem": error.code, "request_id": error.request_id, "provider_code": error.provider_code}


def _loaded(row, field):
    return json.loads(row[field]) if row[field] is not None else None


class Walkthrough:
    def __init__(self, service, adapter=None):
        self.service = service
        self.store = service.store
        self.adapter = adapter
        self.checked_target = None
        self.check = None

    @staticmethod
    def _row(db):
        return db.execute("SELECT * FROM walkthrough_action WHERE singleton = 1").fetchone()

    @staticmethod
    def _scope_current(db, snapshot, ids):
        # The selected work order and known exact copies can arrive in either
        # order. Other newer material must be accounted for before any write.
        omitted = db.execute(
            """SELECT 1 FROM materials
               WHERE state = 'active' AND sha256 NOT IN (SELECT sha256 FROM materials WHERE id IN (?, ?))
                 AND rowid > (SELECT MIN(original.rowid) FROM materials AS original
                              JOIN materials AS letter ON letter.sha256 = original.sha256 WHERE letter.id = ?)
               LIMIT 1""",
            (*ids, ids[0]),
        ).fetchone()
        if omitted:
            return False
        review = snapshot["case_review"]
        order_ref = review["work_order"]["order_ref"]
        # A differently formatted copy must not overrule an already reviewed
        # restriction. If its effect has no recorded time, retire it explicitly.
        approved_at = datetime.fromisoformat(review["demo_approved_at"])
        grant_seen = False
        for row in db.execute("SELECT snapshot FROM confirmed WHERE version < ? ORDER BY version", (snapshot["version"],)):
            prior = json.loads(row["snapshot"])
            restriction = prior.get("case_review", {})
            if not restriction or restriction["work_order"]["order_ref"] != order_ref:
                continue
            if restriction["demo_use"] == "customer":
                grant_seen = True
                continue
            # A new validated proposal can correct an incomplete reading of the
            # exact same correspondence. The prior candidate supplied no newer material.
            if prior.get("correspondence_id") == ids[0]:
                continue
            awaiting_reapproval = restriction["demo_use"] == "pending" and (
                grant_seen or restriction["signoff"]["kind"] == "withdrawn"
            )
            if (
                (restriction["demo_use"] != "internal" and not awaiting_reapproval)
                or not db.execute("SELECT 1 FROM materials WHERE state = 'active' AND id = ?",
                                  (prior.get("correspondence_id"),)).fetchone()
            ):
                continue
            try:
                restricted_at = datetime.fromisoformat(restriction["demo_approved_at"])
                if restricted_at.utcoffset() is None or approved_at <= restricted_at:
                    return False
            except ValueError:
                return False
        return True

    def _basis(self, db):
        project = self.store.project(db, self.service.mode)
        snapshot = project["confirmed"]
        review = snapshot.get("case_review", {})
        ids = [snapshot.get("correspondence_id"), snapshot.get("work_order_id")]
        samples = review.get("samples", [])
        if (
            review.get("demo_use") != "customer" or review.get("prose_basis") is not True or not review.get("demo_scope")
            or not review.get("demo_approved_at") or None in ids
            or len(samples) != 2
            or any(not _CODE.fullmatch(pair["sample_id"]) or not _CODE.fullmatch(pair["evidence_code"]) for pair in samples)
            or samples[0]["sample_id"] == samples[1]["sample_id"]
            or not review.get("demo_evidence_ids")
            or any(not any(source["id"] == ref and source["material_id"] == ids[0] for source in snapshot["evidence"])
                   for ref in review["demo_evidence_ids"])
            or self.store.intake_pending(db)
        ):
            return None
        proposal = self.service._proposal(db, snapshot["proposal_id"])
        if proposal["basis_revision"] + 1 != project["revision"]:
            return None
        for identity in ids:
            material = self.store.material(db, identity)
            if material is None or material["state"] != "active":
                return None
        if not self._scope_current(db, snapshot, ids):
            return None
        return {
            "revision": project["revision"], "version": snapshot["version"], "proposal_id": snapshot["proposal_id"],
            "material_ids": ids, "materials_fingerprint": self.store.materials_fingerprint(db),
            "scope": review["demo_scope"], "approved_at": review["demo_approved_at"], "expected_samples": samples,
        }

    def _preview(self, basis):
        if basis is None or self.adapter is None:
            return None
        target = self.adapter.target_key
        action_id = "FW-" + _digest([basis["proposal_id"], target])[:32]
        fields = dict(zip(IMMUTABLE_FIELDS, (action_id, _TASK, "现场演示负责人", f"V{basis['version']}", _PURPOSE)))
        fields[STATUS_FIELD] = INITIAL_STATUS
        return {"preview_id": _digest([target, basis, fields]), "target_key": target, "version": basis["version"],
                "scope": basis["scope"], "approved_at": basis["approved_at"], "fields": fields}

    def _applicable(self, db, row):
        snapshot = self.store.project(db, self.service.mode)["confirmed"]
        review = snapshot.get("case_review", {})
        return (self.store.materials_fingerprint(db) == row["materials_fingerprint"]
                and [snapshot.get("correspondence_id"), snapshot.get("work_order_id")] == _loaded(row, "material_ids")
                and review.get("demo_use") == "customer"
                and review.get("prose_basis") is True
                and review.get("samples") == _loaded(row, "expected_samples")
                and not self.store.intake_pending(db))

    def _view(self, db):
        row = self._row(db)
        basis = self._basis(db)
        preview = self._preview(basis) if row is None else None
        local_preview = {
            "version": basis["version"], "scope": basis["scope"], "approved_at": basis["approved_at"],
            "samples": basis["expected_samples"],
        } if basis else None
        action = None
        if row is not None:
            applicable = self._applicable(db, row) and (
                row["checked_digest"] is not None or basis is not None
                and basis["revision"] == row["basis_revision"]
            )
            action = {
                **{key: row[key] for key in ("action_id", "target_key", "version", "state", "record_id", "readback_digest")},
                **{key: _loaded(row, key) for key in ("fields", "create_receipt", "search_receipt", "readback", "expected_samples")},
                "applicable": applicable,
                "progress_confirmed": row["checked_digest"] is not None,
            }
        return {
            "connection": "enabled" if self.adapter else "disabled",
            "kind": self.adapter.kind if self.adapter else None,
            "target_key": self.adapter.target_key if self.adapter else None,
            "preflight": self.check,
            "local_preview": local_preview,
            "preview": preview,
            "action": action,
        }

    def view(self):
        with self.store.connect() as db:
            return self._view(db)

    def _provider(self, row=None):
        if self.adapter is None:
            raise _conflict("connector_disabled", "外部连接未启用。")
        if row is not None and self.adapter.target_key != row["target_key"]:
            raise _conflict("target_changed", "当前测试表与已授权目标不同，请恢复原目标后再查询。")
        return self.adapter

    def _check_target(self, adapter, target):
        self.checked_target = None
        try:
            result = adapter.preflight()
            if result.get("ok") is not True:
                raise BitableError("response_invalid")
            if result.get("target_key") != target or adapter.target_key != target:
                raise BitableError("target_changed", request_id=result.get("request_id", ""))
            self.check = {"ok": True, "request_id": result.get("request_id")}
            self.checked_target = target
        except BitableError as error:
            self.check = {"ok": False, **_receipt(error)}

    def preflight(self):
        with self.service._exclusive("decisions"):
            adapter = self._provider()
            self._check_target(adapter, adapter.target_key)
            return self.view()

    def authorize(self, preview_id):
        with self.service._exclusive("decisions"):
            with self.store.connect() as db:
                existing = self._row(db)
                adapter = self._provider(existing)
                if existing is not None:
                    if existing["preview_id"] == preview_id:
                        return self._view(db)
                    raise _conflict("intent_exists", "项目已有一条外发意图，可独立查询原任务。")
                basis = self._basis(db)
                preview = self._preview(basis)
                if preview is None or preview["preview_id"] != preview_id:
                    raise _conflict("preview_changed", "对客授权、确认版本或外发内容有变化。请先核对当前依据。")
                if self.checked_target != adapter.target_key:
                    raise _conflict("preflight_required", "请先核对专用测试表的字段权限和合成校验行。")
            # Hold the project decision lock through recheck and create, without
            # holding a SQLite transaction over the provider read. The provider
            # can still change its table between these two requests.
            self._check_target(adapter, preview["target_key"])
            if not self.check["ok"]:
                raise _conflict(self.check["problem"], "专用测试表复验失败。请修正后重新预检，再授权外发。")
            with self.store.connect(write=True) as db:
                fields, token = preview["fields"], str(uuid4())
                db.execute(
                    """INSERT INTO walkthrough_action (
                        singleton, action_id, client_token, preview_id, target_key, basis_revision, version,
                        material_ids, materials_fingerprint, fields, expected_samples, state, create_receipt
                    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unknown', ?)""",
                    (fields["动作ID"], token, preview_id, preview["target_key"], basis["revision"], basis["version"],
                     json_text(basis["material_ids"]), basis["materials_fingerprint"], json_text(fields),
                     json_text(basis["expected_samples"]), json_text({"problem": "response_unconfirmed"})),
                )
            try:
                result = adapter.create(token, fields)
                record_id = result["record_id"]
                receipt = {"problem": None, "request_id": result.get("request_id")}
            except BitableError as error:
                record_id, receipt = None, _receipt(error)
            with self.store.connect(write=True) as db:
                db.execute("UPDATE walkthrough_action SET state = ?, record_id = ?, create_receipt = ? WHERE singleton = 1",
                           ("acknowledged" if record_id else "unknown", record_id, json_text(receipt)))
                return self._view(db)

    @staticmethod
    def _check_result(result, row):
        matches = result["records"]
        if not matches:
            return "not_found", None
        if len(matches) != 1:
            return "multiple_records", None
        record = matches[0]
        expected = _loaded(row, "fields")
        fields = record["fields"]
        if (row["record_id"] is not None and row["record_id"] != record["record_id"]
                or any(fields.get(name) != expected[name] for name in IMMUTABLE_FIELDS)
                or fields.get(STATUS_FIELD) not in (INITIAL_STATUS, DONE_STATUS)):
            return "record_mismatch", None
        readback = {"record_id": record["record_id"], STATUS_FIELD: fields[STATUS_FIELD]}
        # Only the approved pair of opaque codes is useful to DRA. Do not persist
        # arbitrary text entered in the external table.
        if fields[STATUS_FIELD] == DONE_STATUS:
            pairs = _loaded(row, "expected_samples")
            values = [value for pair in pairs for value in (pair["sample_id"], pair["evidence_code"])]
            if any(fields.get(name) != value for name, value in zip(RESULT_FIELDS, values)):
                return "sample_mismatch", readback
            readback["samples"] = pairs
        return None, readback

    def _reconcile(self, action_id):
        with self.store.connect() as db:
            row = self._row(db)
            if row is None or row["action_id"] != action_id:
                raise _conflict("action_missing", "未找到这条已授权的走查任务。")
            adapter = self._provider(row)
        try:
            result = adapter.search(action_id)
            problem, readback = self._check_result(result, row)
            receipt = {"problem": problem, "request_id": result.get("request_id")}
        except BitableError as error:
            readback, receipt = None, _receipt(error)
        with self.store.connect(write=True) as db:
            if readback is None:
                next_state = "unknown"
                record_id = row["record_id"]
            else:
                next_state = "completed" if "samples" in readback else "matched"
                record_id = readback["record_id"]
            db.execute(
                """UPDATE walkthrough_action SET state = ?, record_id = ?, search_receipt = ?,
                   readback = ?, readback_digest = ? WHERE singleton = 1""",
                (next_state, record_id, json_text(receipt), json_text(readback) if readback else None,
                 _digest(readback) if readback and "samples" in readback else None),
            )
            return self._view(db)

    def reconcile(self, action_id):
        with self.service._exclusive("decisions"):
            return self._reconcile(action_id)

    def confirm(self, action_id, readback_digest):
        with self.service._exclusive("decisions"):
            with self.store.connect() as db:
                row = self._row(db)
                if row is None or row["action_id"] != action_id:
                    raise _conflict("action_missing", "未找到这条已授权的走查任务。")
                if row["checked_digest"] == readback_digest:
                    return self._view(db)
                basis = self._basis(db)
                if basis is None or basis["revision"] != row["basis_revision"] or basis["version"] != row["version"]:
                    raise _conflict("stale_action", "原确认安排已变化，旧任务仅供回查。")
            self._reconcile(action_id)
            with self.store.connect(write=True) as db:
                row = self._row(db)
                if row["readback_digest"] != readback_digest or row["state"] != "completed":
                    raise _conflict("readback_changed", "读回未能确认同一对样本，请重新检查任务和证据。")
                db.execute("UPDATE walkthrough_action SET checked_digest = ? WHERE singleton = 1", (readback_digest,))
                db.execute("UPDATE project SET revision = revision + 1 WHERE singleton = 1")
                self.store.supersede(db)
                return self._view(db)
