"""Bind one confirmed Fieldwork action to native public research."""

from hashlib import sha256
import json
import re
import unicodedata
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from agent.research_findings_contracts import ResearchFindingsReport, ResearchFindingsScope
from .case_review import prepared_pair_matches
from .service import FieldworkError, _text
from .store import PROJECT_TITLE, json_text

_PROFILE = "generic-evidence-report"
_STORE_HEADER = "X-DRA-Research-Store"
_STORE_ID = re.compile(r"[a-f0-9]{32}")
_RUN_ID = re.compile(r"run_[a-f0-9]{32}")
_FINDING_ID = re.compile(r"f[1-9][0-9]{0,2}")
_HASH = re.compile(r"[a-f0-9]{64}")
_MAX_RESPONSE = 4 * 1024 * 1024
# Document-local identifiers with digits or a delimiter. General terms remain editable.
_DOCUMENT_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{3,}")


def _origin(value):
    parts = urlsplit(value)
    if (
        parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1", "localhost"}
        or parts.username is not None or parts.password is not None
        or parts.path not in {"", "/"} or "?" in value or "#" in value
        or any(character.isspace() or ord(character) < 32 for character in value)
    ):
        raise ValueError("Research API must be a loopback HTTP origin")
    host = "[::1]" if parts.hostname == "::1" else "127.0.0.1"
    port = 80 if parts.port is None else parts.port
    if not port:
        raise ValueError("Research API port is invalid")
    return f"http://{host}:{port}"


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate response member")
    return result


def _invalid_constant(_):
    raise ValueError("invalid response constant")


def _decode(content):
    data = json.loads(content, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
    if not isinstance(data, dict):
        raise ValueError("invalid response shape")
    return data


class ResearchUnavailable(Exception):
    pass


class ResearchStoreChanged(ResearchUnavailable):
    pass


class ResearchAPI:
    def __init__(self, origin):
        self.origin = _origin(origin)

    def request(self, path, *, store=None, request=None, key=None, raise_on_error=False):
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if store:
            headers[_STORE_HEADER] = store
        if key:
            headers["Idempotency-Key"] = key
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=3.0) as client:
                method = "POST" if request is not None else "GET"
                with client.stream(method, self.origin + path, headers=headers, json=request) as response:
                    if response.status_code == 404:
                        return None
                    if response.status_code not in {200, 409} or response.headers.get("content-encoding", "identity") != "identity":
                        if raise_on_error:
                            raise ResearchUnavailable
                        return None
                    body = bytearray()
                    for chunk in response.iter_raw(chunk_size=64 * 1024):
                        if len(body) + len(chunk) > _MAX_RESPONSE:
                            raise ResearchUnavailable
                        body.extend(chunk)
                    data = _decode(bytes(body).decode("utf-8"))
                    if response.status_code == 409:
                        detail = data.get("detail")
                        if isinstance(detail, dict) and detail.get("code") == "research_store_mismatch":
                            raise ResearchStoreChanged
                        if raise_on_error:
                            raise ResearchUnavailable
                        return None
                    return data
        except (httpx.HTTPError, ValueError, RecursionError):
            raise ResearchUnavailable from None

    def identity(self):
        data = self.request("/health")
        if data and data.get("service") == "decision-research-agent":
            public = data.get("public_research")
            store = public.get("store_id") if isinstance(public, dict) else None
            if _matches(_STORE_ID, store):
                return store
        raise ResearchUnavailable


def _request_body(data):
    if set(data) != {"questions", "report_language"}:
        raise FieldworkError("research_questions_invalid", "请填写公开研究问题与报告语言。", 422)
    try:
        scope = ResearchFindingsScope.model_validate(data).model_dump(mode="json")
        request = {"query": scope["questions"][0]["text"], "profile_id": _PROFILE, "scope": scope}
        json_text(request).encode("utf-8")
        return request
    except (ValueError, UnicodeError):
        raise FieldworkError("research_questions_invalid", "请填写有效且编号唯一的公开研究问题。", 422) from None


def _normalized(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def _reject_project_details(request, snapshot):
    review = snapshot["case_review"]
    signoff = review["signoff"]
    private = {
        re.split(r"[·｜]", PROJECT_TITLE, maxsplit=1)[0], snapshot["proposal_id"],
        review["demo_scope"], review["demo_authority"], review["demo_approved_at"], review["work_order"]["order_ref"],
        signoff["actor"], signoff["authority_actor"], review["work_order"].get("closed_actor", ""),
    }
    private.update(value for pair in review["samples"] for value in pair.values())
    for source in snapshot["evidence"]:
        if source["producer_run_id"] == "seed":
            continue
        private.update(source[key] for key in ("id", "material_id", "source_id", "publication_id"))
        private.add(source["title"])
        private.update(clause for clause in re.split(r"[\n。！？；]", source["text"]) if len(clause.strip()) >= 8)
        private.update(
            token for token in _DOCUMENT_CODE.findall(unicodedata.normalize("NFKC", source["text"]))
            if any(char.isdigit() for char in token) or (token.isupper() and ("-" in token or "_" in token))
        )
    # Check exact, known local details. The operator still controls and reviews the public wording.
    candidates = {_normalized(value) for value in private if value}
    submitted = [_normalized(value) for question in request["scope"]["questions"] for value in question.values()]
    if any(candidate and candidate in value for candidate in candidates for value in submitted):
        raise FieldworkError("research_project_details", "请移除本地工单、样本标识、人员或资料原句，再提交公开的方法问题。", 422)


def _selection(data):
    decision, note, owner = data.get("decision"), data.get("note"), data.get("owner")
    refs, revision = data.get("finding_ids"), data.get("revision")
    if (
        type(revision) is not int or revision < 1 or decision not in ("keep", "follow_up")
        or not _text(note) or not _text(owner, minimum=int(decision == "follow_up"), maximum=160)
        or not isinstance(refs, list) or not 1 <= len(refs) <= 20
        or not all(_matches(_FINDING_ID, ref) for ref in refs) or len(set(refs)) != len(refs)
        or data.get("artifact_id") != "research-findings.json" or not _matches(_HASH, data.get("content_hash"))
    ):
        raise FieldworkError("research_assessment_invalid", "请选择研究发现并填写适用理由或待核事项。", 422)
    return {"decision": decision, "note": note.strip(), "owner": owner.strip(), "finding_ids": sorted(refs),
            "artifact_id": data["artifact_id"], "content_hash": data["content_hash"]}


def _artifact(data, run_id, artifact_id, kind, media):
    if not data or (
        data.get("run_id") != run_id or data.get("execution_status") != "completed" or data.get("delivery_status") != "ready"
    ):
        return None
    artifact = data.get("artifact")
    if not isinstance(artifact, dict) or (
        artifact.get("artifact_id") != artifact_id or artifact.get("kind") != kind or artifact.get("media_type") != media
    ):
        return None
    content = artifact.get("content")
    if not isinstance(content, str) or not content.strip():
        return None
    try:
        digest = sha256(content.encode("utf-8")).hexdigest()
    except UnicodeError:
        return None
    return artifact if digest == artifact.get("content_hash") else None


class SupplementalResearch:
    def __init__(self, service, research_api):
        self.service = service
        self.store = service.store
        self.api = ResearchAPI(research_api) if research_api is not None else None

    def _current(self, db):
        """The accepted snapshot must already use separately checked sample feedback."""
        state = db.execute("SELECT revision, confirmed_version AS version FROM project").fetchone()
        version, revision = state["version"], state["revision"]
        if self.store.intake_pending(db):
            return None
        snapshot = self.store.snapshot(db, version)
        if "case_review" not in snapshot:
            return None
        prepared = self.store.prepared_samples(db, snapshot["correspondence_id"], snapshot["work_order_id"], snapshot)
        if not prepared:
            return None
        basis = db.execute(
            """SELECT p.basis_revision, r.input_json
               FROM proposals AS p JOIN analysis_runs AS r ON r.id = p.dra_run_id
               WHERE p.id = ? AND p.status = 'accepted'""",
            (snapshot["proposal_id"],),
        ).fetchone()
        if (
            basis is None or basis["basis_revision"] + 1 != revision
            or not prepared_pair_matches(json.loads(basis["input_json"])["project"], prepared)
        ):
            return None
        return f"fr_{version}_{revision}", version, revision, snapshot

    @staticmethod
    def _row(db, identity):
        return db.execute("SELECT * FROM supplemental_research WHERE id = ?", (identity,)).fetchone()

    @staticmethod
    def _follow_up_row(db, identity):
        return db.execute("SELECT * FROM supplemental_research_follow_up WHERE id = ?", (identity,)).fetchone()

    @staticmethod
    def _status(row):
        return "draft" if row is None else "accepted" if row["run_id"] else "uncertain"

    def index(self):
        with self.store.connect() as db:
            current = self._current(db)
            active = current[0] if current else None
            rows = db.execute(
                """SELECT id, version, revision,
                          CASE WHEN run_id IS NULL THEN 'uncertain' ELSE 'accepted' END AS status
                   FROM supplemental_research
                   UNION ALL
                   SELECT f.id, f.version, f.revision, 'draft' FROM supplemental_research_follow_up AS f
                   WHERE NOT EXISTS (SELECT 1 FROM supplemental_research AS r WHERE r.id = f.id)
                   ORDER BY revision DESC"""
            )
            return {"active_id": active, "records": [{**dict(row), "applicable": row["id"] == active} for row in rows]}

    def _basis(self, db, identity):
        row = self._row(db, identity)
        follow_up = self._follow_up_row(db, identity)
        current = self._current(db)
        applicable = current is not None and current[0] == identity
        if applicable:
            _, version, revision, snapshot = current
        elif row or follow_up:
            basis = row or follow_up
            version, revision = basis["version"], basis["revision"]
            snapshot = self.store.snapshot(db, version)
        else:
            raise FieldworkError("research_not_found", "当前安排没有这条补充研究。", 404)
        return row, version, revision, snapshot, applicable, follow_up

    def _connection(self, row=None):
        if self.api is None:
            return "unconfigured", None
        if row and row["target_origin"] != self.api.origin:
            return "changed", None
        try:
            store = self.api.identity()
        except ResearchUnavailable:
            return "unavailable", None
        if row and row["store_id"] != store:
            return "changed", None
        return "ready", store

    @staticmethod
    def _require_connection(connection):
        if connection == "changed":
            raise FieldworkError("research_store_changed", "研究服务的存储已变化。请恢复原连接后再核对。", 409)
        if connection == "unconfigured":
            raise FieldworkError("research_unconfigured", "请先配置隔离的本机研究服务。", 409)
        if connection != "ready":
            raise FieldworkError("research_unavailable", "研究服务暂不可用。草稿和现场事项仍可查阅。", 503)

    @staticmethod
    def _require_current(current, identity):
        if not current or current[0] != identity:
            raise FieldworkError("research_basis_changed", "原安排的业务依据已变化，请重新核对当前事项。", 409)

    def _run(self, run_id, store_id, request):
        data = self.api.request(f"/api/runs/{run_id}", store=store_id)
        if not data or (
            data.get("run_id") != run_id or data.get("profile_id") != _PROFILE
            or data.get("scope") != request["scope"] or data.get("query") != request["query"]
            or data.get("execution_status") not in ("pending", "running", "completed", "completed_with_fallback", "failed")
            or data.get("delivery_status") not in ("pending", "ready", "review_required", "blocked", "failed")
        ):
            return None
        return data

    def _findings(self, row, request):
        run_id = row["run_id"]
        data = self.api.request(f"/api/runs/{run_id}/findings", store=row["store_id"])
        artifact = _artifact(data, run_id, "research-findings.json", "research_findings_json", "application/json")
        if not artifact:
            return None
        try:
            report = ResearchFindingsReport.model_validate(data.get("report"))
            if (
                report.run_id == run_id and report.profile_id == _PROFILE and report.profile_version == "1"
                and [question.model_dump(mode="json") for question in report.questions] == request["scope"]["questions"]
                and _decode(artifact["content"]) == data["report"]
            ):
                return data
        except (ValueError, RecursionError):
            pass
        return None

    def detail(self, identity):
        with self.store.connect() as db:
            row, version, revision, snapshot, applicable, follow_up = self._basis(db, identity)
        action = next(item for item in snapshot["items"] if item["area"] == "demo")
        references = {ref for item in snapshot["items"] for ref in item["evidence_ids"]}
        review = snapshot["case_review"]
        references.update(review["evidence_ids"] + review["demo_evidence_ids"])
        request = json.loads(row["request"]) if row else None
        connection, _ = self._connection(row)
        run_id = row["run_id"] if row else None
        run = findings = result = None
        if run_id and connection == "ready":
            try:
                run = self._run(run_id, row["store_id"], request)
                if run is None:
                    connection = "unavailable"
                elif run["delivery_status"] == "ready":
                    findings = self._findings(row, request)
                    result = self.api.request(f"/api/runs/{run_id}/result", store=row["store_id"])
                    if not _artifact(result, run_id, "research-report.md", "research_findings_markdown", "text/markdown"):
                        result = None
            except ResearchStoreChanged:
                connection = "changed"
                run = findings = result = None
            except ResearchUnavailable:
                connection = "unavailable"
                run = findings = result = None
        return {
            "id": identity, "version": version, "revision": revision, "applicable": applicable, "action": action,
            "proposal_id": snapshot["proposal_id"], "evidence": [source for source in snapshot["evidence"] if source["id"] in references],
            "status": self._status(row), "connection": connection, "request": request, "run_id": run_id,
            "run": run, "findings": findings, "result": result,
            "assessment": json.loads(row["assessment"]) if row and row["assessment"] else None,
            "follow_up": {"note": follow_up["note"], "owner": follow_up["owner"]} if follow_up else None,
        }

    def _dispatch(self, row):
        request = json.loads(row["request"])
        store_id = row["store_id"]
        try:
            receipt = self.api.request("/api/runs", store=store_id, request=request, key=row["request_key"])
            run_id = receipt.get("run_id") if receipt else None
            if not (
                _matches(_RUN_ID, run_id) and receipt.get("status") == "started"
                and _text(receipt.get("thread_id"), maximum=128)
                and receipt.get("segment_id") == f"{run_id}_seg_000"
                and type(receipt.get("idempotent_replay")) is bool
            ):
                return
            run = self._run(run_id, store_id, request)
        except ResearchUnavailable:
            return
        if run and run.get("thread_id") == receipt["thread_id"]:
            with self.store.connect(write=True) as db:
                db.execute(
                    """UPDATE supplemental_research SET run_id = ? WHERE id = ? AND run_id IS NULL
                       AND NOT EXISTS (SELECT 1 FROM supplemental_research WHERE run_id = ?)""",
                    (run_id, row["id"], run_id),
                )

    def submit(self, identity, data):
        request = _request_body(data)
        with self.service._exclusive("decisions"):
            with self.store.connect() as db:
                row, version, revision, snapshot, applicable, _ = self._basis(db, identity)
                if not applicable:
                    self._require_current(None, identity)
                _reject_project_details(request, snapshot)
            if row:
                if json.loads(row["request"]) != request:
                    raise FieldworkError("research_intent_exists", "已有研究按原问题提交，请核对原请求。", 409)
            else:
                connection, store = self._connection()
                self._require_connection(connection)
                with self.store.connect(write=True) as db:
                    self._require_current(self._current(db), identity)
                    db.execute(
                        """INSERT INTO supplemental_research(id, version, revision, target_origin, store_id, request_key, request)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (identity, version, revision, self.api.origin, store, "fr-" + uuid4().hex, json_text(request)),
                    )
                    row = self._row(db, identity)
                self._dispatch(row)
        return self.detail(identity)

    def retry(self, identity):
        with self.service._exclusive("decisions"):
            with self.store.connect() as db:
                row = self._row(db, identity)
                self._require_current(self._current(db), identity)
                if row is None:
                    raise FieldworkError("research_intent_missing", "没有可恢复的研究提交。", 409)
            if not row["run_id"]:
                connection, _ = self._connection(row)
                self._require_connection(connection)
                self._dispatch(row)
        return self.detail(identity)

    def assess(self, identity, data):
        selection = _selection(data)
        with self.store.connect() as db:
            row = self._assessment_row(db, identity, data["revision"], selection)
        if not row["assessment"]:
            connection, _ = self._connection(row)
            self._require_connection(connection)
            try:
                result = self._findings(row, json.loads(row["request"]))
            except ResearchStoreChanged:
                self._require_connection("changed")
            except ResearchUnavailable:
                self._require_connection("unavailable")
            if not result or (
                result["artifact"]["content_hash"] != selection["content_hash"]
                or not set(selection["finding_ids"]) <= {finding["finding_id"] for finding in result["report"]["findings"]}
            ):
                raise FieldworkError("research_findings_changed", "请重开当前研究，核对报告及所选发现。", 409)
            with self.store.connect(write=True) as db:
                current = self._assessment_row(db, identity, data["revision"], selection)
                if current["run_id"] != row["run_id"]:
                    raise FieldworkError("research_findings_changed", "研究成果已变化，请重新核对。", 409)
                if not current["assessment"]:
                    db.execute("UPDATE supplemental_research SET assessment = ? WHERE id = ?", (json_text(selection), identity))
        return self.detail(identity)

    def follow_up(self, identity, data):
        revision, note, owner = data.get("revision"), data.get("note"), data.get("owner")
        if type(revision) is not int or revision < 1 or not _text(note) or not _text(owner, maximum=160):
            raise FieldworkError("research_follow_up_invalid", "请填写待核事项和负责角色。", 422)
        note, owner = note.strip(), owner.strip()
        with self.store.connect(write=True) as db:
            current = self._current(db)
            self._require_current(current, identity)
            if current[2] != revision:
                raise FieldworkError("research_basis_changed", "原安排的业务依据已变化，请重新核对当前事项。", 409)
            previous = self._follow_up_row(db, identity)
            if previous is None:
                db.execute(
                    "INSERT INTO supplemental_research_follow_up(id, version, revision, note, owner) VALUES (?, ?, ?, ?, ?)",
                    (identity, current[1], revision, note, owner),
                )
            elif (previous["note"], previous["owner"]) != (note, owner):
                raise FieldworkError("research_follow_up_recorded", "此事项已有待核记录，请先查阅原先的记录。", 409)
        return self.detail(identity)

    def _assessment_row(self, db, identity, revision, selection):
        self._require_current(self._current(db), identity)
        row = self._row(db, identity)
        if row is None or not row["run_id"] or row["revision"] != revision:
            raise FieldworkError("research_basis_changed", "研究尚未受理或业务依据已变化。", 409)
        if row["assessment"] and json.loads(row["assessment"]) != selection:
            raise FieldworkError("research_assessment_recorded", "这次研究已有记录，请先查阅原先的适用判断。", 409)
        return row
