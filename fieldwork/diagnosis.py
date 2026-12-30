"""Single-operator Fieldwork authority for versions, model grants, and drafts."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from uuid import uuid4

from fieldwork.diagnosis_discovery import (
    DEFAULT_QUESTION, DISCOVERY_SCHEMA, MAX_INITIAL_MATERIALS, DiscoveryConflict,
    check_revision, parse_bundle, read_revision, revision_number, world_diff,
)
from fieldwork.diagnosis_evidence import (
    MAX_TEXT_BYTES, RunReader, anchors, calculation_anchor, parse_material, pdf_material, source_detail, validated_text,
)
from fieldwork.field_questions import FIELDS, check_scope, native_question
from fieldwork.service import FieldworkError
from fieldwork.store import json_text
from fieldwork.visits import VISIT_SCHEMA, VisitBook


_SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnosis_project (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, head TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diagnosis_material (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES diagnosis_project(id),
    title TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL, active INTEGER NOT NULL,
    version INTEGER NOT NULL, replaces TEXT REFERENCES diagnosis_material(id),
    destination TEXT, grant_id TEXT
);
CREATE TABLE IF NOT EXISTS diagnosis_draft (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES diagnosis_project(id),
    text TEXT NOT NULL, sources TEXT NOT NULL, destination TEXT, grant_id TEXT
);
CREATE TABLE IF NOT EXISTS diagnosis_run (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES diagnosis_project(id),
    key TEXT NOT NULL, question TEXT NOT NULL, destination TEXT NOT NULL,
    basis TEXT NOT NULL, status TEXT NOT NULL, error TEXT, proposal TEXT,
    UNIQUE(project, key)
);
CREATE TABLE IF NOT EXISTS diagnosis_draft_basis (
    draft TEXT NOT NULL REFERENCES diagnosis_draft(id),
    proposal TEXT NOT NULL REFERENCES diagnosis_run(id),
    PRIMARY KEY(draft, proposal)
);
CREATE INDEX IF NOT EXISTS diagnosis_material_project ON diagnosis_material(project);
CREATE INDEX IF NOT EXISTS diagnosis_draft_project ON diagnosis_draft(project);
CREATE UNIQUE INDEX IF NOT EXISTS diagnosis_single_active_run
    ON diagnosis_run(project) WHERE status = 'running';
"""
MAX_DRAFT = 24_000
MAX_PROJECT_MATERIALS = 120
MAX_RUN_MATERIALS = 24
MAX_RUN_READS = 48
_MAX_RUN_RESPONSE_BYTES = 128 * 1024
_CITATION_FIELDS = {"material_id", "anchor"}
_PROPOSAL_FIELDS = ("recommendation", "rationale", "alternatives", "test", "change_notes")
_USAGE_FIELDS = ("model_calls", "tool_calls", "input_tokens", "output_tokens", "usage_reported_calls")
_DIAGNOSIS_RUN = "diagnosis_run"
_DISCOVERY_RUN = "diagnosis_discovery_run"


def _run_table(discovery):
    # Only these internal constants are interpolated into SQL.
    return _DISCOVERY_RUN if discovery else _DIAGNOSIS_RUN


def _id():
    return uuid4().hex


def _conflict(message):
    return FieldworkError("conflict", message, 409)


def _denied():
    return FieldworkError("destination_denied", "当前处理目的地与授权不匹配。", 403)


def _grant_value(allowed):
    if type(allowed) is not bool:
        raise FieldworkError("grant_required", "请选择授权或撤回。", 422)
    return allowed


def _material_view(row, destination):
    data = json.loads(row["data"])
    return {"id": row["id"], "title": row["title"], "kind": row["kind"],
            "anchors": anchors(row["kind"], data), "columns": data["columns"],
            "granted": bool(destination and row["destination"] == destination and row["grant_id"]),
            "grant_destination": row["destination"] if row["grant_id"] else None,
            "active": bool(row["active"]), "version": row["version"], "replaces": row["replaces"]}


def _run_view(row):
    return {field: row[field] for field in ("id", "question", "destination", "status", "error")}


@dataclass(frozen=True)
class RunIntent:
    id: str
    response: dict
    created: bool


class DiagnosisWorkspace:
    def __init__(self, directory: Path, *, runner=None, mke=None):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.runner, self.mke = runner, mke
        self.destination = runner.destination if runner is not None else None
        self.path = self.directory / "workspace.sqlite"
        self.path.touch(mode=0o600, exist_ok=True)
        with self._connect(write=True) as db:
            db.executescript(_SCHEMA + DISCOVERY_SCHEMA + VISIT_SCHEMA)
        self.visits = VisitBook(self)

    @contextmanager
    def _connect(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @contextmanager
    def own_worker(self):
        # Reviving a process never resends an uncertain private request.
        with (self.directory / ".worker.lock").open("ab") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("This Fieldwork diagnosis directory already has a running service.") from None
            with self._connect(write=True) as db:
                for table in (_DIAGNOSIS_RUN, _DISCOVERY_RUN):
                    db.execute(f"UPDATE {table} SET status='interrupted',error='service_restarted' WHERE status='running'")
            yield

    @staticmethod
    def _project(db, project):
        row = db.execute("SELECT * FROM diagnosis_project WHERE id=?", (project,)).fetchone()
        if row is None:
            raise FieldworkError("project_not_found", "找不到这个项目。", 404)
        return row

    @staticmethod
    def _material(db, project, identity):
        row = db.execute("SELECT * FROM diagnosis_material WHERE project=? AND id=?",
                         (project, identity)).fetchone()
        if row is None:
            raise FieldworkError("source_not_found", "找不到这个项目的资料版本。", 404)
        return row

    @staticmethod
    def _draft(db, project, revision):
        row = db.execute("SELECT * FROM diagnosis_draft WHERE project=? AND id=?",
                         (project, revision)).fetchone()
        if row is None:
            raise FieldworkError("draft_not_found", "找不到这个项目的工作稿版本。", 404)
        return row

    @staticmethod
    def _run(db, project, identity, *, discovery=False):
        table = _run_table(discovery)
        row = db.execute(f"SELECT * FROM {table} WHERE project=? AND id=?",
                         (project, identity)).fetchone()
        if row is None:
            raise FieldworkError("run_not_found", "找不到这个项目的诊断。", 404)
        return row

    def list_projects(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT id,title FROM diagnosis_project ORDER BY rowid")]

    def create(self, title):
        title = validated_text(title, "项目名", 100).strip()
        with self._connect(write=True) as db:
            project = self._create_project(db, title)
        return self.view(project)

    @staticmethod
    def _create_project(db, title):
        project, draft = _id(), _id()
        db.execute("INSERT INTO diagnosis_project VALUES (?,?,?)", (project, title, draft))
        db.execute("INSERT INTO diagnosis_draft (id,project,text,sources) VALUES (?,?,'','[]')", (draft, project))
        return project

    def cold_intake(self, key, title, notes, materials):
        suggested_title = "待研判的新业务" if title is None else validated_text(title, "项目名", 100).strip()
        if materials is None:
            materials = []
        if not isinstance(materials, list) or len(materials) > MAX_INITIAL_MATERIALS:
            raise FieldworkError("invalid_intake", "请核对首批材料数量。", 422)
        entries = []
        if notes is not None:
            note = validated_text(notes, "现场记录", MAX_TEXT_BYTES, empty=True)
            if note.strip():
                entries.append(("现场收件记录", "text", parse_material("text", note)))
        for item in materials:
            if not isinstance(item, dict) or set(item) != {"title", "kind", "content"}:
                raise FieldworkError("invalid_intake", "请使用带标题和类型的文本或 CSV 材料。", 422)
            material_title = validated_text(item["title"], "资料名", 120).strip()
            entries.append((material_title, item["kind"], parse_material(item["kind"], item["content"])))
        if not 1 <= len(entries) <= MAX_INITIAL_MATERIALS:
            raise FieldworkError("invalid_intake", "请提供一至六份材料，现场记录计作一份。", 422)
        fingerprint = sha256(json_text([suggested_title, entries]).encode()).hexdigest()
        with self._connect(write=True) as db:
            existing = db.execute("SELECT fingerprint,project FROM diagnosis_intake WHERE key=?", (key,)).fetchone()
            if existing is not None:
                if existing["fingerprint"] != fingerprint:
                    raise _conflict("收件编号已用于另一份提交。")
                project = existing["project"]
            else:
                project = self._create_project(db, suggested_title)
                db.executemany("""
                    INSERT INTO diagnosis_material (id,project,title,kind,data,active,version)
                    VALUES (?,?,?,?,?,1,1)
                    """, [(_id(), project, title, kind, json_text(data)) for title, kind, data in entries])
                db.execute("INSERT INTO diagnosis_intake VALUES (?,?,?)", (key, fingerprint, project))
        return {"project": self.view(project), "suggested_title": suggested_title, "initial_world_model": None}

    def _context(self, db, project):
        info = self._project(db, project)
        materials = db.execute("SELECT * FROM diagnosis_material WHERE project=? ORDER BY rowid", (project,)).fetchall()
        runs = db.execute("SELECT * FROM diagnosis_run WHERE project=? ORDER BY rowid DESC LIMIT 50", (project,)).fetchall()
        return info, materials, runs

    def _draft_view(self, db, row):
        historical = db.execute(
            "SELECT 1 FROM diagnosis_draft WHERE project=? AND id!=? AND grant_id IS NOT NULL LIMIT 1",
            (row["project"], row["id"]),
        ).fetchone()
        run_ids = self._draft_proposals(db, row["id"])
        proposal_basis = []
        for identity in run_ids:
            proposal = json.loads(self._run(db, row["project"], identity)["proposal"])
            proposal_basis.append({"id": identity, "citations": proposal["citations"]})
        return {"revision": row["id"], "text": row["text"], "source_material_ids": json.loads(row["sources"]),
                "proposal_basis": proposal_basis,
                "granted": bool(self.destination and row["destination"] == self.destination and row["grant_id"]),
                "grant_destination": row["destination"] if row["grant_id"] else None,
                "historical_grants": historical is not None}

    def _proposal_view(self, db, run):
        basis = json.loads(run["basis"])
        proposal = json.loads(run["proposal"])
        proposal["draft_in_model_context"] = basis["allow_draft"]
        if proposal.get("next_question") and not self._question_current(db, run, basis):
            proposal["next_question"] = None
        return proposal

    def _question_current(self, db, run, basis):
        # Host readback may intentionally reopen without a model configured.
        destination = run["destination"]
        if self.destination is not None and self.destination != destination:
            return False
        for key, grant in basis["materials"].items():
            row = self._material(db, run["project"], key)
            if (row["grant_id"] != grant or row["destination"] != destination
                    or bool(row["active"]) != (key in basis["active_materials"])):
                return False
        return all(self._draft_permission(db, run["project"], key, grant, destination)
                   for key, grant in basis["draft_access"].items())

    def view(self, project):
        with self._connect() as db:
            info, materials, runs = self._context(db, project)
            proposals = [
                self._proposal_view(db, run)
                for run in runs if run["status"] == "ready"
            ]
            return {"id": project, "title": info["title"], "destination": self.destination,
                    "pdf_available": self.mke is not None, "visit_available": True,
                    "materials": [_material_view(row, self.destination) for row in materials],
                    "draft": self._draft_view(db, self._draft(db, project, info["head"])),
                    "latest_proposal": next(iter(proposals), None), "proposals": proposals,
                    "runs": [_run_view(row) for row in runs]}

    def discovery_view(self, project, revision=None, *, interview_only=False):
        with self._connect() as db:
            self._project(db, project)
            confirmed = read_revision(db, project, revision)
            if revision is not None:
                if interview_only:
                    return self._interview_revision(confirmed)
                return confirmed
            current = confirmed["revision"] if confirmed is not None else 0
            runs = db.execute("""
                SELECT * FROM diagnosis_discovery_run WHERE project=? ORDER BY rowid DESC LIMIT 50
                """, (project,)).fetchall()
            latest = db.execute("""
                SELECT * FROM diagnosis_discovery_run WHERE project=? AND status='ready'
                ORDER BY rowid DESC LIMIT 1
                """, (project,)).fetchone()
            candidate = None
            if latest is not None:
                candidate = json.loads(latest["proposal"])
                candidate["stale"] = candidate["base_revision"] != current
                candidate.update(self._discovery_input_changes(db, project, latest))
            if interview_only:
                if confirmed is not None:
                    confirmed = self._interview_revision(confirmed)
                if candidate is not None:
                    candidate = {key: candidate[key] for key in (
                        "run_id", "base_revision", "interview_kit", "stale", "materials_changed", "authorization_changed",
                    )}
            return {"revision": current, "confirmed": confirmed, "candidate": candidate,
                    "runs": [_run_view(row) for row in runs]}

    @staticmethod
    def _interview_revision(confirmed):
        return {key: confirmed[key] for key in ("revision", "interview_kit", "candidate_run_id")}

    def _discovery_input_changes(self, db, project, candidate):
        basis = json.loads(candidate["basis"])
        rows = db.execute("SELECT id,active,grant_id,destination FROM diagnosis_material WHERE project=? ORDER BY rowid",
                          (project,)).fetchall()
        current = {row["id"]: (row["grant_id"], row["destination"]) for row in rows}
        destination = candidate["destination"]
        return {
            "materials_changed": [row["id"] for row in rows if row["active"]] != basis["material_inventory"],
            "authorization_changed": self.destination != destination or any(
                current.get(identity) != (granted, destination) for identity, granted in basis["materials"].items()
            ),
        }

    def save_discovery(self, project, revision, world, kit, candidate_id=None, *,
                       interview_only=False, reviewed_manual_edits=False):
        revision = revision_number(revision)
        if type(reviewed_manual_edits) is not bool:
            raise FieldworkError("invalid_discovery_review", "请明确选择是否核对过已有人工编辑。", 422)
        with self._connect() as db:
            self._project(db, project)
            current = read_revision(db, project)
            check_revision(current, revision)
            if interview_only:
                if current is None:
                    raise FieldworkError("world_model_required", "请先保存访谈提纲对应的业务脉络。", 409)
                world = current["world_model"]
                candidate_id = current["candidate_run_id"]
        bundle = parse_bundle({"world_model": world, "interview_kit": kit})
        content = bundle.model_dump(mode="json")
        refs = bundle.locators()
        # Read resolved anchors outside the write transaction. Old versions are
        # immutable, and the revision is checked again before saving.
        for material_id, anchor in sorted(refs):
            self.source(project, material_id, anchor)
        transcripts = {group.linked_transcript_material_id for group in bundle.interview_kit.groups
                       if group.linked_transcript_material_id is not None}
        with self._connect(write=True) as db:
            current = read_revision(db, project)
            check_revision(current, revision)
            candidate = self._run(db, project, candidate_id, discovery=True) if candidate_id else None
            if candidate is not None and not interview_only:
                if candidate["status"] != "ready":
                    raise FieldworkError("discovery_candidate_unavailable", "所选运行尚无可采纳的候选。", 409)
                if revision != json.loads(candidate["basis"])["discovery_revision"]:
                    raise DiscoveryConflict(revision)
                if any(self._discovery_input_changes(db, project, candidate).values()):
                    raise DiscoveryConflict(revision, code="discovery_candidate_stale",
                                            message="候选的材料版本或授权已变化。请回读证据并重新生成，或人工保存已核对的产物。")
                if current is not None and current.get("has_manual_edits", True) and not reviewed_manual_edits:
                    raise DiscoveryConflict(revision, code="discovery_manual_review_required",
                                            message="已确认的产物含人工编辑。请对照并核对要保留的内容，再明确确认。")
            for identity in transcripts:
                if self._material(db, project, identity)["kind"] != "text":
                    raise FieldworkError("invalid_transcript", "访谈转写须关联本项目的文本版本。", 422)
            model_content = json.loads(candidate["proposal"]) if candidate is not None else {}
            has_manual_edits = any(model_content.get(key) != value for key, value in content.items())
            payload = {**content, "candidate_run_id": candidate_id, "has_manual_edits": has_manual_edits,
                       "based_on_material_ids": sorted(transcripts | {identity for identity, _ in refs})}
            db.execute("INSERT INTO diagnosis_discovery_revision VALUES (?,?,?)",
                       (project, revision + 1, json_text(payload)))
        return {"revision": revision + 1, **payload}

    def _replacement(self, db, project, replaces):
        if replaces is None:
            return 1
        original = self._material(db, project, replaces)
        if not original["active"]:
            raise _conflict("该资料已被新版本替代。请刷新后选择当前版本。")
        return original["version"] + 1

    def _store_material(self, project, title, kind, data, replaces):
        identity = _id()
        payload = json_text(data)
        with self._connect(write=True) as db:
            self._project(db, project)
            retry = db.execute("""
                SELECT * FROM diagnosis_material
                WHERE project=? AND kind=? AND title=? AND data=? AND replaces IS ? AND active=1
                """, (project, kind, title, payload, replaces)).fetchone()
            if retry is not None:
                return _material_view(retry, self.destination)
            version = self._replacement(db, project, replaces)
            if db.execute("SELECT COUNT(*) FROM diagnosis_material WHERE project=?", (project,)).fetchone()[0] >= MAX_PROJECT_MATERIALS:
                raise FieldworkError("material_limit", "此项目已达到资料版本上限。", 409)
            if replaces is not None:
                db.execute("UPDATE diagnosis_material SET active=0 WHERE id=?", (replaces,))
            db.execute("""
                INSERT INTO diagnosis_material (id,project,title,kind,data,active,version,replaces)
                VALUES (?,?,?,?,?,1,?,?)
                """, (identity, project, title, kind, payload, version, replaces))
            return _material_view(self._material(db, project, identity), self.destination)

    def intake(self, project, title, kind, content, replaces):
        title = validated_text(title, "资料名", 120).strip()
        return self._store_material(project, title, kind, parse_material(kind, content), replaces)

    def intake_pdf(self, project, title, content, replaces, authorized):
        if not authorized:
            raise FieldworkError("local_processing_grant_required", "请确认将该 PDF 交给本地 MKE 处理。", 403)
        title = validated_text(title, "资料名", 120).strip()
        with self._connect() as db:
            self._project(db, project)
            if replaces is not None:
                self._material(db, project, replaces)
        data = pdf_material(self.directory / project, self.mke, content)
        return self._store_material(project, title, "pdf", data, replaces)

    def _require_destination(self, destination):
        if self.destination is None:
            raise FieldworkError("diagnosis_unavailable", "未配置诊断模型。你仍可整理和保存工作稿。", 503)
        if destination != self.destination:
            raise _denied()

    def material_grant(self, project, identity, destination, allowed):
        cancelled = []
        allowed = _grant_value(allowed)
        if allowed:
            self._require_destination(destination)
        with self._connect(write=True) as db:
            row = self._material(db, project, identity)
            if allowed and (row["destination"] != destination or not row["grant_id"]):
                db.execute("UPDATE diagnosis_material SET destination=?,grant_id=? WHERE id=?",
                           (destination, _id(), identity))
            if not allowed:
                if row["grant_id"]:
                    db.execute("""INSERT INTO diagnosis_visit_withdrawal(material,generation) VALUES(?,1)
                                  ON CONFLICT(material) DO UPDATE SET generation=generation+1""", (identity,))
                db.execute("UPDATE diagnosis_material SET destination=NULL,grant_id=NULL WHERE id=?", (identity,))
                affected = db.execute(
                    "SELECT id,sources FROM diagnosis_draft WHERE project=? AND grant_id IS NOT NULL", (project,),
                ).fetchall()
                db.executemany("UPDATE diagnosis_draft SET destination=NULL,grant_id=NULL WHERE id=?",
                               [(draft["id"],) for draft in affected if identity in json.loads(draft["sources"])])
                cancelled = self._fence_runs(db, project, material=identity)
            return _material_view(self._material(db, project, identity), self.destination), cancelled

    def source(self, project, identity, anchor, *, consumer_run_id="operator"):
        with self._connect() as db:
            material = self._material(db, project, identity)
        return source_detail(self.directory / project, self.mke, material, json.loads(material["data"]),
                             anchor, consumer_run_id)

    def draft_history(self, project):
        with self._connect() as db:
            head = self._project(db, project)["head"]
            rows = db.execute(
                "SELECT id,substr(text,1,80) AS preview FROM diagnosis_draft WHERE project=? AND id!=? ORDER BY rowid DESC",
                (project, head),
            )
            return [{"revision": row["id"], "preview": row["preview"]} for row in rows]

    def draft_revision(self, project, revision):
        with self._connect() as db:
            return self._draft_view(db, self._draft(db, project, revision))

    @staticmethod
    def _draft_proposals(db, revision):
        return [row["proposal"] for row in db.execute(
            "SELECT proposal FROM diagnosis_draft_basis WHERE draft=? ORDER BY rowid", (revision,),
        )]

    def save_draft(self, project, revision, text, sources, proposals=None):
        text = validated_text(text, "工作稿", MAX_DRAFT, empty=True)
        for references in (sources, proposals):
            if references is not None and (
                not isinstance(references, list) or len(references) > MAX_PROJECT_MATERIALS
                or any(not isinstance(value, str) or len(value) > 220 for value in references)
            ):
                raise FieldworkError("invalid_draft_sources", "无法识别工作稿关联的资料或建议。", 422)
        with self._connect(write=True) as db:
            head = self._project(db, project)["head"]
            current = self._draft(db, project, head)
            if revision != head:
                raise _conflict("另一处已保存新版工作稿。请先核对新版，保留你这次的修改。")
            previous_proposals = self._draft_proposals(db, head)
            previous_sources = json.loads(current["sources"])
            dependencies, linked = set(), []
            if text.strip():
                dependencies.update(previous_sources)
                dependencies.update(sources or [])
                linked = list(dict.fromkeys([*previous_proposals, *(proposals or [])]))
                if len(linked) > MAX_PROJECT_MATERIALS:
                    raise FieldworkError("invalid_draft_sources", "此工作稿关联的建议版本过多。", 422)
                for identity in proposals or []:
                    run = self._run(db, project, identity)
                    if run["status"] != "ready":
                        raise _conflict("该诊断还没有可关联的建议。")
                    dependencies.update(json.loads(run["proposal"])["source_material_ids"])
                for identity in dependencies:
                    self._material(db, project, identity)
            if current["text"] == text and set(previous_sources) == dependencies and previous_proposals == linked:
                return self._draft_view(db, current)
            saved = _id()
            db.execute("INSERT INTO diagnosis_draft (id,project,text,sources) VALUES (?,?,?,?)",
                       (saved, project, text, json_text(sorted(dependencies))))
            db.executemany("INSERT INTO diagnosis_draft_basis VALUES (?,?)",
                           [(saved, identity) for identity in linked])
            db.execute("UPDATE diagnosis_project SET head=? WHERE id=?", (saved, project))
            return self._draft_view(db, self._draft(db, project, saved))

    def draft_grant(self, project, revision, destination, allowed):
        cancelled = []
        allowed = _grant_value(allowed)
        if allowed:
            self._require_destination(destination)
        with self._connect(write=True) as db:
            head = self._project(db, project)["head"]
            if revision != head:
                raise _conflict("请打开当前版本后再修改工作稿授权。")
            row = self._draft(db, project, revision)
            if allowed:
                if not row["text"].strip():
                    raise FieldworkError("empty_draft", "请先保存工作稿。", 422)
                for identity in json.loads(row["sources"]):
                    material = self._material(db, project, identity)
                    if material["destination"] != destination or not material["grant_id"]:
                        raise FieldworkError("draft_source_denied", "工作稿引用了未授权的资料版本。", 409)
                if row["destination"] != destination or not row["grant_id"]:
                    db.execute("UPDATE diagnosis_draft SET destination=?,grant_id=? WHERE id=?",
                               (destination, _id(), revision))
            else:
                db.execute("UPDATE diagnosis_draft SET destination=NULL,grant_id=NULL WHERE project=?", (project,))
                cancelled = self._fence_runs(db, project, draft=True)
            return self._draft_view(db, self._draft(db, project, revision)), cancelled

    def _fence_runs(self, db, project, *, material=None, draft=False):
        cancelled = []
        for table in (_DIAGNOSIS_RUN, _DISCOVERY_RUN):
            for row in db.execute(f"SELECT * FROM {table} WHERE project=? AND status='running'", (project,)):
                basis = json.loads(row["basis"])
                if material in basis["materials"] or (draft and basis["draft_access"]):
                    db.execute(f"UPDATE {table} SET status='cancelled',error='access_revoked' WHERE id=?", (row["id"],))
                    cancelled.append(row["id"])
        return cancelled

    def start_discovery(self, project, key, revision, question, destination):
        return self.start(project, key, DEFAULT_QUESTION if question is None else question, destination,
                          discovery_revision=revision_number(revision))

    def start(self, project, key, question, destination, *, discovery_revision=None):
        question = validated_text(question, "诊断问题", 4096).strip()
        discovery = discovery_revision is not None
        table = _run_table(discovery)
        with self._connect(write=True) as db:
            info = self._project(db, project)
            existing = db.execute(f"SELECT * FROM {table} WHERE project=? AND key=?", (project, key)).fetchone()
            if existing is not None:
                if ((existing["question"], existing["destination"]) != (question, destination)
                        or (discovery and json.loads(existing["basis"])["discovery_revision"] != discovery_revision)):
                    raise _conflict("该请求编号已用于另一条问题、目的地或修订。")
                return RunIntent(existing["id"], _run_view(existing), False)
            self._require_destination(destination)
            if discovery:
                if not callable(getattr(self.runner, "synthesize", None)):
                    raise FieldworkError("discovery_unavailable", "当前本机服务未配置业务脉络生成。", 503)
                check_revision(read_revision(db, project), discovery_revision)
            if any(db.execute(f"SELECT 1 FROM {kind} WHERE project=? AND status='running'", (project,)).fetchone()
                   for kind in (_DIAGNOSIS_RUN, _DISCOVERY_RUN)):
                raise _conflict("此项目已有诊断在运行。")
            materials = db.execute("SELECT * FROM diagnosis_material WHERE project=? ORDER BY rowid", (project,)).fetchall()
            granted = [row for row in materials if row["destination"] == destination and row["grant_id"]]
            if not granted:
                raise FieldworkError("source_grant_required", "请先为至少一份资料授权当前模型目的地。", 422)
            # Prefer recent active versions, then retain explicitly authorized historical versions.
            eligible = [row for row in reversed(granted) if row["active"]]
            eligible.extend(row for row in reversed(granted) if not row["active"])
            selected = eligible[:MAX_RUN_MATERIALS]
            inputs = {row["id"]: row["grant_id"] for row in selected}
            omission = [{"material_id": row["id"], "title": row["title"],
                         "reason": "selection_limit" if row in granted else "not_authorized"}
                        for row in materials if row["id"] not in inputs]
            has_draft = False
            prior_id = None
            draft_access = {}
            if not discovery:
                draft = self._draft(db, project, info["head"])
                has_draft = (bool(draft["grant_id"]) and draft["destination"] == destination
                             and set(json.loads(draft["sources"])).issubset(inputs))
                if has_draft:
                    draft_access[draft["id"]] = draft["grant_id"]
                elif draft["text"].strip():
                    omission.append({"reason": "draft_not_authorized"})
            prior = db.execute(f"""
                SELECT * FROM {table} WHERE project=? AND status='ready' ORDER BY rowid DESC LIMIT 1
                """, (project,)).fetchone()
            if prior is not None:
                # A proposal may contain paraphrases of every input its model was allowed to read.
                former = json.loads(prior["basis"])
                if (prior["destination"] == destination
                        and all(inputs.get(key) == grant for key, grant in former["materials"].items())
                        and all(self._draft_permission(db, project, key, grant, destination)
                                for key, grant in former["draft_access"].items())):
                    prior_id = prior["id"]
                    draft_access.update(former["draft_access"])
                else:
                    omission.append({"reason": "prior_context_not_authorized"})
            identity = _id()
            basis = {"materials": inputs, "order": list(inputs), "draft": info["head"], "allow_draft": has_draft,
                     "active_materials": [row["id"] for row in selected if row["active"]],
                     "draft_access": draft_access, "prior": prior_id, "omitted": omission}
            if discovery:
                basis["discovery_revision"] = discovery_revision
                basis["material_inventory"] = [row["id"] for row in materials if row["active"]]
            db.execute(f"""
                INSERT INTO {table} (id,project,key,question,destination,basis,status)
                VALUES (?,?,?,?,?,?,'running')
                """, (identity, project, key, question, destination, json_text(basis)))
            return RunIntent(identity, _run_view(self._run(db, project, identity, discovery=discovery)), True)

    def _draft_permission(self, db, project, identity, grant, destination):
        draft = self._draft(db, project, identity)
        return draft["grant_id"] == grant and draft["destination"] == destination

    def _assert_access(self, db, project, run, basis):
        if run["status"] != "running":
            raise FieldworkError("run_inactive", "该诊断已停止。", 409)
        self._require_destination(run["destination"])
        for identity, grant in basis["materials"].items():
            material = self._material(db, project, identity)
            if material["grant_id"] != grant or material["destination"] != self.destination:
                raise _denied()
        if not all(self._draft_permission(db, project, identity, grant, self.destination)
                   for identity, grant in basis["draft_access"].items()):
            raise _denied()

    def _check_proposal(self, output, read_log):
        if not isinstance(output, dict):
            raise ValueError("proposal shape")
        checked = {field: validated_text(output.get(field), field, 6000, empty=field == "change_notes")
                   for field in _PROPOSAL_FIELDS}
        citations = output.get("citations")
        if not isinstance(citations, list) or not 1 <= len(citations) <= 40:
            raise ValueError("proposal cites no inspected source")
        known = {(ref["material_id"], ref["anchor"]) for ref in read_log}
        for ref in citations:
            if (not isinstance(ref, dict) or ref.keys() != _CITATION_FIELDS
                    or any(not isinstance(value, str) for value in ref.values())
                    or (ref["material_id"], ref["anchor"]) not in known):
                raise ValueError("proposal cites an uninspected source")
        public_question = output.get("public_question")
        if public_question is not None:
            public_question = validated_text(public_question, "建议研究问题", 4096).strip()
        usage = output.get("runtime")
        return {**checked, "citations": list(citations), "public_question": public_question,
                "next_question": output.get("next_question"),
                "runtime": {field: usage[field] for field in _USAGE_FIELDS
                            if isinstance(usage, dict) and type(usage.get(field)) is int and usage[field] >= 0}}

    async def execute(self, project, identity, *, discovery=False):
        try:
            with self._connect() as db:
                run = self._run(db, project, identity, discovery=discovery)
                basis = json.loads(run["basis"])
                self._assert_access(db, project, run, basis)
                materials = {key: self._material(db, project, key) for key in basis["order"]}
                manifests = [
                    {**_material_view(row, self.destination), "active": key in basis["active_materials"],
                     "replaces": row["replaces"] if row["replaces"] in materials else None}
                    for key, row in materials.items()
                ]
                human = self._draft(db, project, basis["draft"])["text"] if basis["allow_draft"] else None
                prior = None
                if basis["prior"]:
                    earlier = self._run(db, project, basis["prior"], discovery=discovery)
                    prior = json.loads(earlier["proposal"])
                    fields = ("world_model", "interview_kit") if discovery else (*_PROPOSAL_FIELDS, "citations")
                    history = prior.get("next_question")
                    prior = {key: prior[key] for key in fields}
                    if history and not discovery and self._question_current(db, earlier, json.loads(earlier["basis"])):
                        prior["next_question"] = {key: history[key] for key in ("case", "comparison", "opening")}

            def check_access():
                with self._connect() as db:
                    self._assert_access(db, project, self._run(db, project, identity, discovery=discovery), basis)

            read_source = RunReader(
                materials, lambda mid, anchor: self.source(project, mid, anchor, consumer_run_id=identity),
                check_access, MAX_RUN_READS, _MAX_RUN_RESPONSE_BYTES,
            )

            def calculate(material_id, column, operation):
                check_access()
                material = materials.get(material_id)
                if material is None or material["kind"] != "csv":
                    return {"error": "source_denied"}
                try:
                    anchor = calculation_anchor(json.loads(material["data"]), column, operation)
                except FieldworkError as error:
                    return {"error": error.code}
                return read_source(material_id, anchor)

            tools = {"read_source": read_source, "calculate": calculate, "check_access": check_access}
            if discovery:
                result = await self.runner.synthesize(run["question"], manifests, prior, **tools)
            else:
                result = await self.runner.run(run["question"], manifests, human, prior, **tools)
            read_log = read_source.log
            if isinstance(result, dict) and "observed_citations" in result:
                observed = {(ref["material_id"], ref["anchor"]) for ref in result["observed_citations"]}
                read_log = [ref for ref in read_log if (ref["material_id"], ref["anchor"]) in observed]
            proposal = self._check_discovery(result, read_log) if discovery else self._check_proposal(result, read_log)
            self._finish(project, identity, basis, proposal, read_log, manifests, read_source.details,
                         discovery=discovery, prior=prior)
        except Exception as error:
            # External/tool errors can contain private text, request data, or local paths.
            from fieldwork.diagnosis_runtime import DiagnosisFailure

            safe = {"diagnosis_model_limit", "diagnosis_tool_limit", "diagnosis_timeout", "diagnosis_output_limit",
                    "diagnosis_proposal_invalid",
                    "diagnosis_citation_unobserved", "diagnosis_citation_missing", "diagnosis_private_debug_enabled",
                    "invalid_discovery_bundle"}
            code = error.code if isinstance(error, DiagnosisFailure) and error.code in safe else "diagnosis_failed"
            self.fail(project, identity, code, discovery=discovery)

    @staticmethod
    def _check_discovery(output, read_log):
        from fieldwork.diagnosis_runtime import DiagnosisFailure

        if not isinstance(output, dict):
            raise DiagnosisFailure("invalid_discovery_bundle")
        try:
            bundle = parse_bundle({key: output.get(key) for key in ("world_model", "interview_kit")})
        except FieldworkError:
            raise DiagnosisFailure("invalid_discovery_bundle") from None
        if any(group.completed or group.linked_transcript_material_id for group in bundle.interview_kit.groups):
            raise DiagnosisFailure("invalid_discovery_bundle")
        world = bundle.world_model
        if not (world.nodes or world.entities or world.hypotheses or bundle.interview_kit.groups):
            raise DiagnosisFailure("invalid_discovery_bundle")
        inspected = {(ref["material_id"], ref["anchor"]) for ref in read_log}
        if not inspected:
            raise DiagnosisFailure("diagnosis_citation_missing")
        if not bundle.locators() <= inspected:
            raise DiagnosisFailure("diagnosis_citation_unobserved")
        usage = output.get("runtime")
        return {**bundle.model_dump(mode="json"),
                "runtime": {key: usage[key] for key in _USAGE_FIELDS
                            if isinstance(usage, dict) and type(usage.get(key)) is int and usage[key] >= 0}}

    def _finish(self, project, identity, basis, proposal, read_log, manifests, details, *, discovery, prior):
        read_count = {}
        for ref in read_log:
            read_count.setdefault(ref["material_id"], set()).add(ref["anchor"])
        omitted = list(basis["omitted"])
        for row in manifests:
            read = read_count.get(row["id"], set())
            anchors_left = len(set(row["anchors"]) - read)
            summarized = any(anchor.startswith("calc-") for anchor in read)
            if anchors_left:
                reason = "rows_summarized" if row["kind"] == "csv" and summarized else "uninspected"
                omitted.append({"material_id": row["id"], "title": row["title"], "reason": reason,
                                "count": anchors_left})
        table = _run_table(discovery)
        with self._connect(write=True) as db:
            run = self._run(db, project, identity, discovery=discovery)
            self._assert_access(db, project, run, basis)
            if discovery:
                revision = basis["discovery_revision"]
                previous = read_revision(db, project, revision) if revision > 0 else prior
                result = {**proposal, "run_id": identity, "base_revision": revision,
                          "previous_candidate_run_id": basis["prior"], "read_log": read_log,
                          "based_on_material_ids": list(dict.fromkeys(ref["material_id"] for ref in read_log)),
                          "omitted": omitted,
                          "diff": world_diff(previous["world_model"] if previous else None, proposal["world_model"])}
            else:
                question = native_question(project, identity, basis["prior"], proposal.pop("next_question"),
                                           proposal["citations"], manifests, read_count)
                statements = [proposal[key] for key in _PROPOSAL_FIELDS]
                if question:
                    statements.extend(question[key] for key in FIELDS)
                check_scope("\n".join(statements), manifests, read_count, details, question, proposal)
                if question and not self._question_current(db, run, basis):
                    raise _conflict("样本版本已变化。")
                result = {**proposal, "next_question": question,
                          "id": identity, "question": run["question"], "destination": self.destination,
                          "draft_revision": basis["draft"], "previous_proposal_id": basis["prior"],
                          "source_material_ids": basis["order"], "read_log": read_log, "omitted": omitted}
            db.execute(f"UPDATE {table} SET proposal=?,status='ready' WHERE id=? AND status='running'",
                       (json_text(result), identity))

    def fail(self, project, identity, reason, *, status="failed", discovery=False):
        table = _run_table(discovery)
        with self._connect(write=True) as db:
            db.execute(f"UPDATE {table} SET status=?,error=? WHERE project=? AND id=? AND status='running'",
                       (status, reason, project, identity))

    def cancel(self, project, identity, *, discovery=False):
        table = _run_table(discovery)
        with self._connect(write=True) as db:
            self._run(db, project, identity, discovery=discovery)
            db.execute(f"UPDATE {table} SET status='cancelled',error='operator_cancelled' WHERE id=? AND status='running'",
                       (identity,))
            return _run_view(self._run(db, project, identity, discovery=discovery))

    def validate_research_basis(self, project, revision, question):
        def normalize(value):
            value = unicodedata.normalize("NFKC", value).casefold()
            return re.sub(r"[\W_]+", "", value)

        prompt = normalize(validated_text(question, "公开研究问题", 4096))
        fragments = {
            size: {prompt[index:index + size] for index in range(len(prompt) - size + 1)} for size in (8, 16)
        }
        han = re.compile(r"[\u3400-\u9fff]")

        def matches(value):
            value = normalize(value)
            size = 8 if han.search(value) else 16
            return any(value[index:index + size] in fragments[size] for index in range(len(value) - size + 1))

        def known_label(value):
            value = normalize(value)
            return len(value) >= (2 if han.search(value) else 6) and value in prompt

        with self._connect() as db:
            info, materials, _ = self._context(db, project)
            self._draft(db, project, revision)
            labels = [info["title"], *(row["title"] for row in materials)]
            private = [row["text"] for row in db.execute("SELECT text FROM diagnosis_draft WHERE project=?", (project,))]
            for row in materials:
                data = json.loads(row["data"])
                if row["kind"] == "text":
                    private.extend(value["text"] for value in data["passages"].values())
                elif row["kind"] == "csv":
                    private.extend(data["columns"])
                    private.extend(cell for item in data["rows"] for cell in item)
                elif row["kind"] == "pdf":
                    private.extend(data.get("local_text", []))
            if any(map(known_label, labels)) or any(map(matches, private)):
                raise FieldworkError("private_content_detected", "公开问题含有本项目的名称或私有资料原文。请去除细节后重新核对。", 422)
