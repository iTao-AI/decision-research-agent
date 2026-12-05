"""Associate confirmed public Research intents with local diagnosis revisions."""

from collections.abc import Callable
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from agent.research_findings_contracts import ResearchFindingsReport
from agent.source_url_policy import is_publishable_source_url
from api.run_creation_models import validate_idempotency_key

from .research import (
    ResearchAPI,
    ResearchStoreChanged,
    ResearchUnavailable,
    _artifact,
    _decode,
    _matches,
    _request_body,
    _RUN_ID,
)
from .service import FieldworkError, _text
from .store import json_text


_SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnosis_research (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    client_key TEXT NOT NULL,
    destination TEXT NOT NULL,
    store_id TEXT NOT NULL,
    request_key TEXT NOT NULL UNIQUE,
    request TEXT NOT NULL,
    run_id TEXT,
    UNIQUE (project_id, client_key),
    UNIQUE (destination, store_id, run_id)
)
"""

_EXECUTION = ("pending", "running", "completed", "completed_with_fallback", "failed")
_DELIVERY = ("pending", "ready", "review_required", "blocked", "failed")
_REVIEW = ("not_required", "required", "resolved")


class DiagnosisResearch:
    def __init__(
        self, root: Path, api: ResearchAPI | str | None = None, *,
        validate_outbound: Callable[[str, str, str], None],
    ):
        root = Path(root)
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.path = root / "diagnosis-research.sqlite3"
        self.api = ResearchAPI(api) if isinstance(api, str) else api
        self._validate_outbound = validate_outbound
        self.path.touch(mode=0o600, exist_ok=True)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'public_research_store'").fetchone():
                raise ValueError("research_ledger_not_isolated")
            db.execute(_SCHEMA)
            db.commit()

    @property
    def destination(self) -> str | None:
        return self.api.origin if self.api is not None else None

    def _connect(self):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        return closing(db)

    @staticmethod
    def _summary(row):
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "revision": row["revision"],
            "question": json.loads(row["request"])["query"],
            "destination": row["destination"],
            "status": "accepted" if row["run_id"] else "uncertain",
            "run_id": row["run_id"],
        }

    def index(self, project_id: str) -> list[dict]:
        with self._connect() as db:
            return [self._summary(row) for row in db.execute(
                "SELECT * FROM diagnosis_research WHERE project_id = ? ORDER BY rowid DESC", (project_id,),
            )]

    def _row(self, project_id, research_id):
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM diagnosis_research WHERE project_id = ? AND id = ?", (project_id, research_id),
            ).fetchone()
        if row is None:
            raise FieldworkError("research_not_found", "该项目没有这条公开研究。", 404)
        return row

    def _by_key(self, project_id, key):
        with self._connect() as db:
            return db.execute(
                "SELECT * FROM diagnosis_research WHERE project_id = ? AND client_key = ?", (project_id, key),
            ).fetchone()

    def _connection(self, row=None):
        if self.api is None:
            return "unconfigured", None
        if row is not None and self.destination != row["destination"]:
            return "changed", None
        try:
            store_id = self.api.identity()
        except ResearchUnavailable:
            return "unavailable", None
        if row is not None and store_id != row["store_id"]:
            return "changed", None
        return "ready", store_id

    @staticmethod
    def _require_connection(connection):
        if connection == "unconfigured":
            raise FieldworkError("research_unconfigured", "请先配置隔离的本机公开研究服务。", 409)
        if connection == "changed":
            raise FieldworkError("research_store_changed", "请恢复原研究服务和存储后再核对。", 409)
        if connection != "ready":
            raise FieldworkError("research_unavailable", "公开研究服务暂不可用。工作稿仍可查阅。", 503)

    def submit(self, project_id: str, key: str, revision: str, question: str, destination: str) -> dict:
        try:
            validate_idempotency_key(key)
        except ValueError:
            raise FieldworkError("research_key_invalid", "请使用本次确认的研究提交编号。", 422) from None
        if not _text(project_id, maximum=128) or not _text(revision, maximum=128):
            raise FieldworkError("research_revision_invalid", "请选择这条公开研究对应的工作稿版本。", 422)
        request = _request_body({"questions": [{"question_id": "q1", "text": question}], "report_language": "zh-CN"})
        if question != request["query"]:
            raise FieldworkError("research_question_changed", "请核对去掉首尾空白后实际要发送的问题。", 422)
        row = self._by_key(project_id, key)
        if row is not None:
            return self._same_intent(row, revision, request, destination)
        self._validate_outbound(project_id, revision, question)
        if self.destination is not None and destination != self.destination:
            raise FieldworkError("research_destination_changed", "请核对当前的公开研究发送目的地。", 409)
        connection, store_id = self._connection()
        self._require_connection(connection)
        identity = "dr_" + uuid4().hex
        with self._connect() as db:
            entry = db.execute(
                """INSERT INTO diagnosis_research
                   (id, project_id, revision, client_key, destination, store_id, request_key, request)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (project_id, client_key) DO NOTHING""",
                (identity, project_id, revision, key, destination, store_id, "dr-" + uuid4().hex, json_text(request)),
            )
            created = entry.rowcount == 1
        if not created:
            return self._same_intent(self._by_key(project_id, key), revision, request, destination)
        self._dispatch(self._row(project_id, identity))
        return self.detail(project_id, identity)

    def _same_intent(self, row, revision, request, destination):
        if (row["revision"], json.loads(row["request"]), row["destination"]) != (revision, request, destination):
            raise FieldworkError("research_intent_exists", "提交编号已绑定原问题、工作稿与目的地。", 409)
        return self.detail(row["project_id"], row["id"])

    def retry(self, project_id: str, research_id: str) -> dict:
        row = self._row(project_id, research_id)
        if row["run_id"] is None:
            connection, _ = self._connection(row)
            self._require_connection(connection)
            try:
                receipt = self.api.request(
                    "/api/runs/creation/receipt", store=row["store_id"], key=row["request_key"],
                    raise_on_error=True,
                )
                if receipt is None:
                    # A missing key or a legacy service needs the original explicit,
                    # privacy-checked create path. Receipt reads never send the question.
                    self._validate_outbound(project_id, row["revision"], json.loads(row["request"])["query"])
                    self._dispatch(row)
                elif receipt.get("idempotent_replay") is True:
                    self._bind_receipt(row, receipt)
            except ResearchStoreChanged:
                self._require_connection("changed")
            except ResearchUnavailable:
                pass
        return self.detail(project_id, research_id)

    def _dispatch(self, row):
        try:
            receipt = self.api.request(
                "/api/runs", store=row["store_id"], request=json.loads(row["request"]), key=row["request_key"],
            )
            if receipt is not None:
                self._bind_receipt(row, receipt)
        except ResearchUnavailable:
            pass

    def _bind_receipt(self, row, receipt):
        run_id = receipt.get("run_id")
        if not (
            _matches(_RUN_ID, run_id) and receipt.get("status") == "started"
            and _text(receipt.get("thread_id"), maximum=128)
            and receipt.get("segment_id") == f"{run_id}_seg_000"
            and type(receipt.get("idempotent_replay")) is bool
        ):
            return
        store_id = row["store_id"]
        run = self._run(run_id, store_id, json.loads(row["request"]))
        if run is not None and run.get("thread_id") == receipt["thread_id"]:
            with self._connect() as db:
                db.execute(
                    """UPDATE diagnosis_research SET run_id = ? WHERE id = ? AND run_id IS NULL
                       AND NOT EXISTS (SELECT 1 FROM diagnosis_research
                                       WHERE destination = ? AND store_id = ? AND run_id = ?)""",
                    (run_id, row["id"], row["destination"], store_id, run_id),
                )

    def _run(self, run_id, store_id, request):
        data = self.api.request(f"/api/runs/{run_id}", store=store_id)
        if not data or (
            data.get("run_id") != run_id or data.get("profile_id") != request["profile_id"]
            or data.get("profile_version") != "1" or data.get("query") != request["query"]
            or data.get("scope") != request["scope"]
            or data.get("execution_status") not in _EXECUTION or data.get("delivery_status") not in _DELIVERY
            or data.get("review_status") not in _REVIEW
        ):
            return None
        return data

    def _findings(self, row, request):
        run_id = row["run_id"]
        data = self.api.request(f"/api/runs/{run_id}/findings", store=row["store_id"])
        artifact = _artifact(data, run_id, "research-findings.json", "research_findings_json", "application/json")
        if artifact is None:
            return None
        try:
            report = ResearchFindingsReport.model_validate(data.get("report"))
            if (
                report.run_id != run_id or report.profile_id != request["profile_id"] or report.profile_version != "1"
                or [question.model_dump(mode="json") for question in report.questions] != request["scope"]["questions"]
                or _decode(artifact["content"]) != data["report"]
                or any(not is_publishable_source_url(ref.source_url) for finding in report.findings for ref in finding.references)
            ):
                return None
        except (ValueError, RecursionError):
            return None
        return {
            "report": report.model_dump(mode="json"),
            "artifact": {name: artifact[name] for name in ("artifact_id", "content_hash")},
        }

    def detail(self, project_id: str, research_id: str) -> dict:
        row = self._row(project_id, research_id)
        result = self._summary(row)
        connection, _ = self._connection(row)
        run = findings = None
        if row["run_id"] is not None and connection == "ready":
            request = json.loads(row["request"])
            try:
                run = self._run(row["run_id"], row["store_id"], request)
                if run is None:
                    connection = "unavailable"
                elif run["delivery_status"] == "ready":
                    findings = self._findings(row, request)
            except ResearchStoreChanged:
                run, connection = None, "changed"
            except ResearchUnavailable:
                run, connection = None, "unavailable"
        if run is not None:
            execution, delivery = run["execution_status"], run["delivery_status"]
            if findings is not None:
                result["status"] = "ready"
            elif delivery == "ready":
                result["status"] = "failed"
                result["error"] = "research_findings_unverified"
            elif execution in ("failed", "completed_with_fallback") or delivery in ("failed", "blocked"):
                result["status"] = "failed"
            elif execution in ("pending", "running"):
                result["status"] = execution
            run = {name: run.get(name) for name in ("run_id", "execution_status", "delivery_status", "review_status")}
        return {**result, "connection": connection, "run": run, "findings": findings}
