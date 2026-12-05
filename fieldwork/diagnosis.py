"""Single-operator Fieldwork authority for versions, model grants, and drafts."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from uuid import uuid4

from fieldwork.diagnosis_evidence import (
    anchors, calculation_anchor, parse_material, pdf_material, source_detail, validated_text,
)
from fieldwork.service import FieldworkError
from fieldwork.store import json_text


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
            db.executescript(_SCHEMA)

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
                db.execute("UPDATE diagnosis_run SET status='interrupted',error='service_restarted' WHERE status='running'")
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
    def _run(db, project, identity):
        row = db.execute("SELECT * FROM diagnosis_run WHERE project=? AND id=?",
                         (project, identity)).fetchone()
        if row is None:
            raise FieldworkError("run_not_found", "找不到这个项目的诊断。", 404)
        return row

    def list_projects(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT id,title FROM diagnosis_project ORDER BY rowid")]

    def create(self, title):
        title = validated_text(title, "项目名", 100).strip()
        project, draft = _id(), _id()
        with self._connect(write=True) as db:
            db.execute("INSERT INTO diagnosis_project VALUES (?,?,?)", (project, title, draft))
            db.execute("INSERT INTO diagnosis_draft (id,project,text,sources) VALUES (?,?,'','[]')", (draft, project))
        return self.view(project)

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

    def view(self, project):
        with self._connect() as db:
            info, materials, runs = self._context(db, project)
            proposals = [
                {**json.loads(run["proposal"]), "draft_in_model_context": json.loads(run["basis"])["allow_draft"]}
                for run in runs if run["status"] == "ready"
            ]
            return {"id": project, "title": info["title"], "destination": self.destination,
                    "pdf_available": self.mke is not None,
                    "materials": [_material_view(row, self.destination) for row in materials],
                    "draft": self._draft_view(db, self._draft(db, project, info["head"])),
                    "latest_proposal": next(iter(proposals), None), "proposals": proposals,
                    "runs": [_run_view(row) for row in runs]}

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
        for row in db.execute("SELECT * FROM diagnosis_run WHERE project=? AND status='running'", (project,)):
            basis = json.loads(row["basis"])
            if material in basis["materials"] or (draft and basis["draft_access"]):
                db.execute("UPDATE diagnosis_run SET status='cancelled',error='access_revoked' WHERE id=?", (row["id"],))
                cancelled.append(row["id"])
        return cancelled

    def start(self, project, key, question, destination):
        question = validated_text(question, "诊断问题", 4096).strip()
        with self._connect(write=True) as db:
            info, materials, runs = self._context(db, project)
            existing = db.execute("SELECT * FROM diagnosis_run WHERE project=? AND key=?", (project, key)).fetchone()
            if existing is not None:
                if (existing["question"], existing["destination"]) != (question, destination):
                    raise _conflict("该诊断请求编号已用于另一条问题或目的地。")
                return RunIntent(existing["id"], _run_view(existing), False)
            self._require_destination(destination)
            if any(row["status"] == "running" for row in runs):
                raise _conflict("此项目已有诊断在运行。")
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
            draft = self._draft(db, project, info["head"])
            has_draft = (bool(draft["grant_id"]) and draft["destination"] == destination
                         and set(json.loads(draft["sources"])).issubset(inputs))
            if draft["text"].strip() and not has_draft:
                omission.append({"reason": "draft_not_authorized"})
            prior = next((row for row in runs if row["status"] == "ready"), None)
            prior_id = None
            draft_access = {}
            if has_draft:
                draft_access[draft["id"]] = draft["grant_id"]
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
            basis = {"materials": inputs, "order": list(inputs), "draft": draft["id"], "allow_draft": has_draft,
                     "active_materials": [row["id"] for row in selected if row["active"]],
                     "draft_access": draft_access, "prior": prior_id, "omitted": omission}
            db.execute("""
                INSERT INTO diagnosis_run (id,project,key,question,destination,basis,status)
                VALUES (?,?,?,?,?,?,'running')
                """, (identity, project, key, question, destination, json_text(basis)))
            return RunIntent(identity, _run_view(self._run(db, project, identity)), True)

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
        return {**checked, "citations": citations, "public_question": public_question,
                "runtime": {field: usage[field] for field in _USAGE_FIELDS
                            if isinstance(usage, dict) and type(usage.get(field)) is int and usage[field] >= 0}}

    async def execute(self, project, identity):
        read_log = []
        tool_bytes = 0
        try:
            with self._connect() as db:
                run = self._run(db, project, identity)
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
                    prior = json.loads(self._run(db, project, basis["prior"])["proposal"])
                    prior = {key: prior[key] for key in (*_PROPOSAL_FIELDS, "citations")}

            def check_access():
                with self._connect() as db:
                    self._assert_access(db, project, self._run(db, project, identity), basis)

            def read_source(material_id, anchor):
                nonlocal tool_bytes
                check_access()
                if material_id not in materials or len(read_log) >= MAX_RUN_READS:
                    return {"error": "source_denied"}
                try:
                    detail = self.source(project, material_id, anchor, consumer_run_id=identity)
                except FieldworkError as error:
                    return {"error": error.code}
                size = len(json_text(detail).encode())
                if tool_bytes + size > _MAX_RUN_RESPONSE_BYTES:
                    return {"error": "source_budget"}
                check_access()
                tool_bytes += size
                read_log.append({"material_id": material_id, "anchor": anchor})
                return detail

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

            result = await self.runner.run(run["question"], manifests, human, prior,
                                           read_source=read_source, calculate=calculate, check_access=check_access)
            if isinstance(result, dict) and "observed_citations" in result:
                observed = {(ref["material_id"], ref["anchor"]) for ref in result["observed_citations"]}
                read_log = [ref for ref in read_log if (ref["material_id"], ref["anchor"]) in observed]
            proposal = self._check_proposal(result, read_log)
            self._finish(project, identity, basis, proposal, read_log, manifests)
        except Exception as error:
            # External/tool errors can contain private text, request data, or local paths.
            from fieldwork.diagnosis_runtime import DiagnosisFailure

            safe = {"diagnosis_model_limit", "diagnosis_tool_limit", "diagnosis_timeout", "diagnosis_output_limit",
                    "diagnosis_proposal_invalid",
                    "diagnosis_citation_unobserved", "diagnosis_citation_missing", "diagnosis_private_debug_enabled"}
            code = error.code if isinstance(error, DiagnosisFailure) and error.code in safe else "diagnosis_failed"
            self.fail(project, identity, code)

    def _finish(self, project, identity, basis, proposal, read_log, manifests):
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
        with self._connect(write=True) as db:
            run = self._run(db, project, identity)
            self._assert_access(db, project, run, basis)
            result = {**proposal, "id": identity, "question": run["question"], "destination": self.destination,
                      "draft_revision": basis["draft"], "previous_proposal_id": basis["prior"],
                      "source_material_ids": basis["order"], "read_log": read_log, "omitted": omitted}
            db.execute("UPDATE diagnosis_run SET proposal=?,status='ready' WHERE id=? AND status='running'",
                       (json_text(result), identity))

    def fail(self, project, identity, reason, *, status="failed"):
        with self._connect(write=True) as db:
            db.execute("UPDATE diagnosis_run SET status=?,error=? WHERE project=? AND id=? AND status='running'",
                       (status, reason, project, identity))

    def cancel(self, project, identity):
        with self._connect(write=True) as db:
            self._run(db, project, identity)
            db.execute("UPDATE diagnosis_run SET status='cancelled',error='operator_cancelled' WHERE id=? AND status='running'",
                       (identity,))
            return _run_view(self._run(db, project, identity))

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
