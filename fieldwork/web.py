"""Opt-in, single-operator loopback browser entry point for Fieldwork."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from fieldwork.analysis import DeepSeekAnalysis, ReplayAnalysis
from fieldwork.diagnosis_discovery import DiscoveryConflict, MAX_BUNDLE_BYTES, MAX_INITIAL_MATERIALS
from fieldwork.mke import MkeEvidence
from fieldwork.replay import FrozenEvidence
from fieldwork.service import FieldworkError, FieldworkService

_BASE = "/api/fieldwork/projects/northstar"
_DIAGNOSIS = "/api/fieldwork/diagnosis"
_MAX_PDF = 8 * 1024 * 1024
_MAX_JSON = 16 * 1024
_MAX_RESEARCH_JSON = 128 * 1024  # Five 4096-code-point questions, including JSON escaping.
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,220}")
_EXPORT_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'self'"


def _local_target(value: str):
    try:
        parts = urlsplit(value)
        if parts.hostname in _LOOPBACK and parts.username is None and parts.password is None:
            return parts.scheme, parts.hostname, parts.port
    except ValueError:
        pass
    return None


def _fail(code: str, message: str, status: int, **context):
    return JSONResponse({"detail": {"code": code, "message": message, **context}}, status_code=status)


async def _bounded_body(request: Request, limit: int) -> bytes:
    claimed = request.headers.get("content-length")
    if claimed is not None and (not claimed.isascii() or not claimed.isdecimal() or len(claimed) > 20):
        raise FieldworkError("invalid_length", "无法读取提交内容。", 400)
    if claimed and int(claimed) > limit:
        raise FieldworkError("body_too_large", "提交内容超过允许大小。", 413)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > limit:
            raise FieldworkError("body_too_large", "提交内容超过允许大小。", 413)
        content.extend(chunk)
    return bytes(content)


def _has_media(request: Request, media: str) -> bool:
    return request.headers.get("content-type", "").split(";", 1)[0].strip().lower() == media


async def _json(request: Request, allowed: set[str], *, limit=_MAX_JSON) -> dict:
    if not _has_media(request, "application/json"):
        raise FieldworkError("unsupported_media", "需要 JSON 请求。", 415)
    try:
        payload = json.loads(await _bounded_body(request, limit))
    except (UnicodeError, ValueError):
        raise FieldworkError("invalid_request", "请求内容格式有误。", 400) from None
    if not isinstance(payload, dict) or not set(payload) <= allowed:
        raise FieldworkError("invalid_request", "请求字段有误。", 400)
    return payload


def _identifier(value):
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value) or value in {".", ".."}:
        raise FieldworkError("invalid_id", "无法识别这条记录。", 400)
    return value


def _markdown(snapshot: dict) -> str:
    def literal(text):
        return re.sub(r"([\\`*_{}\[\]()#!|])", r"\\\1", escape(text)).replace("\n", " ")

    lines = [f"# {literal(snapshot['headline'])}", "", f"已确认版本 V{snapshot['version']}", "",
             literal(snapshot["summary"]), "", "## 事项", ""]
    refs = {row["id"]: index for index, row in enumerate(snapshot["evidence"], start=1)}
    for item in snapshot["items"]:
        ids = "、".join(f"E{refs[identity]:02d}" for identity in item["evidence_ids"])
        lines.extend([f"- {literal(item['action'])}（{literal(item['owner'])}，{ids}）",
                      f"  - {literal(item['reason'])}"])
        if item["question"]:
            lines.append(f"  - 待确认：{literal(item['question'])}")
    case = snapshot.get("case_review")
    if case:
        citations = "、".join(f"E{refs[identity]:02d}" for identity in case["evidence_ids"])
        lines.extend(["", "## 工单判断", "", f"{literal(case['reason'])}（{citations}）"])
        if case["next_check"]:
            lines.extend(["", f"- {literal(case['next_owner'])}：{literal(case['next_check'])}"])
    lines.extend(["", "## 冻结依据", ""])
    used = {identity for item in snapshot["items"] for identity in item["evidence_ids"]}
    if case:
        used.update(case["evidence_ids"])
        used.update(case["demo_evidence_ids"])
    for row in snapshot["evidence"]:
        if row["id"] in used:
            lines.extend([
                f"- E{refs[row['id']]:02d} · {literal(row['title'])} · 第 {row['page_start']} 页",
                f"  - {literal(row['text'])}",
            ])
    return "\n".join(lines) + "\n"


def create_app(
    root: Path, *, mode="replay", mke=None, model=None, dist=None, service=None,
    bitable=None, research_api=None, diagnosis_runner=None,
):
    if service is None:
        if mode == "replay":
            frozen = FrozenEvidence.load()

            def factory(_project_dir):
                return frozen
        elif mode in {"mke-replay", "live"} and mke is not None:
            def factory(project_dir):
                return MkeEvidence(mke, project_dir)
        else:
            raise ValueError("Fieldwork requires a configured MKE executable")
        if mode == "live" and model is None:
            raise ValueError("Fieldwork live requires a configured model")
        service = FieldworkService(Path(root), factory, model or ReplayAnalysis(), mode)

    from fieldwork.diagnosis import DiagnosisWorkspace
    from fieldwork.diagnosis_research import DiagnosisResearch
    from fieldwork.research import SupplementalResearch
    from fieldwork.walkthrough import Walkthrough
    research = SupplementalResearch(service, research_api)
    walkthrough = Walkthrough(service, bitable)
    diagnosis = DiagnosisWorkspace(Path(root) / "diagnosis", runner=diagnosis_runner, mke=mke)
    public_research = DiagnosisResearch(
        diagnosis.directory, api=research_api, validate_outbound=diagnosis.validate_research_basis,
    )
    jobs: dict[str, asyncio.Task] = {}

    @asynccontextmanager
    async def lifespan(_app):
        with diagnosis.own_worker():
            try:
                yield
            finally:
                for job in tuple(jobs.values()):
                    job.cancel()
                if jobs:
                    await asyncio.gather(*tuple(jobs.values()), return_exceptions=True)
                close = getattr(diagnosis_runner, "aclose", None)
                if close is not None:
                    await close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def local_only(request, call_next):
        target = _local_target(f"{request.url.scheme}://{request.headers.get('host', '')}")
        if target is None:
            return _fail("not_local", "此工作台仅允许本机操作。", 403)
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            (origin is not None and _local_target(origin) != target)
            or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}
        ):
            return _fail("origin_denied", "请在本机工作台提交。", 403)
        result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith((_BASE, _DIAGNOSIS)):
            result.headers["Cache-Control"] = "no-store"
        return result

    @app.exception_handler(FieldworkError)
    async def fieldwork_error(_request, error):
        if isinstance(error, DiscoveryConflict):
            return _fail(error.code, error.message, error.status, latest_revision=error.latest_revision)
        return _fail(error.code, error.message, error.status)

    @app.get(_BASE)
    def project():
        return service.project()

    @app.get(_BASE + "/health")
    def health():
        service.project()
        return {"service": "fieldwork", "status": "ready", "mode": service.mode,
                "connection": bitable.kind if bitable else "disabled"}

    @app.post(_BASE + "/materials")
    async def materials(request: Request, title: str = "", replace: str | None = None):
        if not _has_media(request, "application/pdf"):
            raise FieldworkError("unsupported_media", "请选择文本层 PDF。", 415)
        content = await _bounded_body(request, _MAX_PDF)
        return await run_in_threadpool(service.submit_material, title, content,
                                       _identifier(replace) if replace is not None else None)

    @app.post(_BASE + "/analysis")
    async def analysis(request: Request):
        data = await _json(request, {"material_id", "work_order_id"})
        order = _identifier(data["work_order_id"]) if "work_order_id" in data else None
        return await run_in_threadpool(service.analyze, _identifier(data.get("material_id")), order)

    @app.post(_BASE + "/review")
    async def review(request: Request):
        data = await _json(request, {"proposal_id", "decision", "feedback"})
        decision, feedback = data.get("decision"), data.get("feedback", "")
        if decision not in ("accept", "return") or not isinstance(feedback, str):
            raise FieldworkError("invalid_request", "请选择采纳或填写退回意见。", 400)
        return await run_in_threadpool(service.review, _identifier(data.get("proposal_id")), decision, feedback)

    @app.post(_BASE + "/progress")
    async def progress(request: Request):
        data = await _json(request, {"sample_prepared"})
        if data.get("sample_prepared") is not True:
            raise FieldworkError("invalid_request", "只能记录已完成的样本准备。", 400)
        return await run_in_threadpool(service.progress, True)

    @app.get(_BASE + "/history")
    def history():
        return service.history()

    @app.get(_BASE + "/research")
    def research_index():
        return research.index()

    @app.get(_BASE + "/research/{research_id}")
    def research_detail(research_id: str):
        return research.detail(_identifier(research_id))

    @app.post(_BASE + "/research/{research_id}/submit")
    async def research_submit(research_id: str, request: Request):
        data = await _json(request, {"questions", "report_language"}, limit=_MAX_RESEARCH_JSON)
        return await run_in_threadpool(research.submit, _identifier(research_id), data)

    @app.post(_BASE + "/research/{research_id}/retry")
    async def research_retry(research_id: str, request: Request):
        await _json(request, set())
        return await run_in_threadpool(research.retry, _identifier(research_id))

    @app.post(_BASE + "/research/{research_id}/assessment")
    async def research_assessment(research_id: str, request: Request):
        data = await _json(request, {"revision", "artifact_id", "content_hash", "finding_ids", "decision", "note", "owner"})
        return await run_in_threadpool(research.assess, _identifier(research_id), data)

    @app.post(_BASE + "/research/{research_id}/follow-up")
    async def research_follow_up(research_id: str, request: Request):
        data = await _json(request, {"revision", "note", "owner"})
        return await run_in_threadpool(research.follow_up, _identifier(research_id), data)

    @app.get(_BASE + "/walkthrough")
    def walkthrough_state():
        return walkthrough.view()

    @app.post(_BASE + "/walkthrough/preflight")
    async def walkthrough_preflight(request: Request):
        await _json(request, set())
        return await run_in_threadpool(walkthrough.preflight)

    @app.post(_BASE + "/walkthrough/authorize")
    async def walkthrough_authorize(request: Request):
        data = await _json(request, {"preview_id", "authorized"})
        if data.get("authorized") is not True:
            raise FieldworkError("authorization_required", "请在核对用途和字段后明确授权。", 422)
        return await run_in_threadpool(walkthrough.authorize, _identifier(data.get("preview_id")))

    @app.post(_BASE + "/walkthrough/reconcile")
    async def walkthrough_reconcile(request: Request):
        data = await _json(request, {"action_id"})
        return await run_in_threadpool(walkthrough.reconcile, _identifier(data.get("action_id")))

    @app.post(_BASE + "/walkthrough/confirm")
    async def walkthrough_confirm(request: Request):
        data = await _json(request, {"action_id", "readback_digest", "verified"})
        if data.get("verified") is not True:
            raise FieldworkError("sample_review_required", "请先核对两份样本和各自的依据。", 422)
        return await run_in_threadpool(walkthrough.confirm, _identifier(data.get("action_id")),
                                       _identifier(data.get("readback_digest")))

    @app.get(_BASE + "/proposals/{proposal_id}")
    def proposal(proposal_id: str):
        return service.proposal(_identifier(proposal_id))

    @app.get(_BASE + "/proposals/{proposal_id}/evidence/{evidence_id}/live")
    def evidence(proposal_id: str, evidence_id: str):
        return service.live_evidence(_identifier(proposal_id), _identifier(evidence_id))

    @app.get(_BASE + "/exports/{version}.{format}")
    def export(version: int, format: str, download: bool = False):
        headers = {}
        if format == "html":
            headers.update({"Content-Security-Policy": _EXPORT_CSP, "Referrer-Policy": "no-referrer"})
            body, media = service.html(version), "text/html"
        elif format == "json":
            body = json.dumps(service.export(version), ensure_ascii=False, indent=2).encode() + b"\n"
            media = "application/json"
        elif format == "md":
            body, media = _markdown(service.export(version)), "text/markdown"
        else:
            raise FieldworkError("unknown_format", "没有此格式的交付物。", 404)
        if format != "html" or download:
            headers["Content-Disposition"] = f'attachment; filename="fieldwork-v{version}.{format}"'
        return Response(body, media_type=media, headers=headers)

    _mount_diagnosis(app, diagnosis, public_research, jobs)

    if dist is not None:
        dist = Path(dist).resolve()
        if not (dist / "index.html").is_file():
            raise ValueError("Build the frontend before serving Fieldwork")

        @app.get("/desk", include_in_schema=False)
        @app.get("/desk/", include_in_schema=False)
        @app.get("/fieldwork", include_in_schema=False)
        @app.get("/fieldwork/", include_in_schema=False)
        @app.get("/fieldwork/diagnosis", include_in_schema=False)
        @app.get("/fieldwork/diagnosis/", include_in_schema=False)
        def workbench():
            return FileResponse(dist / "index.html")

        app.mount("/", StaticFiles(directory=dist, html=True))

    return app


def _mount_diagnosis(app, diagnosis, research, jobs):
    from fieldwork.diagnosis import MAX_DRAFT
    from fieldwork.diagnosis_evidence import MAX_TEXT_BYTES

    projects = _DIAGNOSIS + "/projects"
    base = projects + "/{project_id}"

    def with_research_destination(view):
        return {**view, "research_destination": research.destination}

    def cancel_jobs(identities):
        for identity in identities:
            if (job := jobs.get(identity)) is not None:
                job.cancel()

    @app.get(projects)
    def list_projects():
        return with_research_destination({"projects": diagnosis.list_projects(), "destination": diagnosis.destination})

    @app.post(projects, status_code=201)
    async def create_project(request: Request):
        data = await _json(request, {"title"})
        return with_research_destination(diagnosis.create(data.get("title")))

    @app.post(_DIAGNOSIS + "/intake", status_code=201)
    async def cold_intake(request: Request):
        data = await _json(request, {"key", "title", "notes", "materials"},
                           limit=MAX_INITIAL_MATERIALS * MAX_TEXT_BYTES * 6 + 8192)
        result = await run_in_threadpool(diagnosis.cold_intake, _identifier(data.get("key")),
                                         data.get("title"), data.get("notes"), data.get("materials"))
        return {**result, "project": with_research_destination(result["project"])}

    @app.get(base)
    def get_project(project_id: str):
        return with_research_destination(diagnosis.view(_identifier(project_id)))

    @app.get(base + "/visit")
    def read_visit(project_id: str, request: Request):
        return diagnosis.visits.read(_identifier(project_id), dict(request.query_params))

    @app.put(base + "/visit")
    async def save_visit(project_id: str, request: Request):
        data = await _json(request, {"revision", "key", "selection", "words", "decision", "reason", "observation", "scope"},
                           limit=64 * 1024)
        return await run_in_threadpool(diagnosis.visits.save, _identifier(project_id), _identifier(data.get("key")), data)

    @app.post(base + "/visit/preview")
    async def preview_visit(project_id: str, request: Request):
        data = await _json(request, {"revision", "selection", "observation"})
        return await run_in_threadpool(diagnosis.visits.check, _identifier(project_id),
                                       data.get("revision"), data.get("selection"), data.get("observation") or "")

    @app.post(base + "/visit/check")
    async def check_visit(project_id: str, request: Request):
        data = await _json(request, {"revision", "selection"})
        return await run_in_threadpool(diagnosis.visits.check, _identifier(project_id),
                                       data.get("revision"), data.get("selection"))

    @app.post(base + "/materials", status_code=201)
    async def import_material(project_id: str, request: Request):
        data = await _json(request, {"title", "kind", "content", "replaces"}, limit=MAX_TEXT_BYTES * 6 + 4096)
        replaces = data.get("replaces")
        return await run_in_threadpool(diagnosis.intake, _identifier(project_id), data.get("title"), data.get("kind"),
                                       data.get("content"), _identifier(replaces) if replaces is not None else None)

    @app.post(base + "/pdf", status_code=201)
    async def import_pdf(project_id: str, request: Request, title: str, authorized: bool = False, replaces: str | None = None):
        if not _has_media(request, "application/pdf"):
            raise FieldworkError("unsupported_media", "请选择文本层 PDF。", 415)
        content = await _bounded_body(request, _MAX_PDF)
        return await run_in_threadpool(diagnosis.intake_pdf, _identifier(project_id), title, content,
                                       _identifier(replaces) if replaces is not None else None, authorized)

    @app.put(base + "/materials/{identity}/grant")
    async def material_grant(project_id: str, identity: str, request: Request):
        data = await _json(request, {"destination", "allowed"})
        view, cancelled = diagnosis.material_grant(_identifier(project_id), _identifier(identity),
                                                  data.get("destination"), data.get("allowed"))
        cancel_jobs(cancelled)
        return view

    @app.get(base + "/materials/{identity}/source")
    def get_source(project_id: str, identity: str, anchor: str):
        return diagnosis.source(_identifier(project_id), _identifier(identity), _identifier(anchor))

    @app.get(base + "/drafts")
    def draft_history(project_id: str):
        return diagnosis.draft_history(_identifier(project_id))

    @app.get(base + "/drafts/{revision}")
    def draft_revision(project_id: str, revision: str):
        return diagnosis.draft_revision(_identifier(project_id), _identifier(revision))

    @app.put(base + "/draft")
    async def save_draft(project_id: str, request: Request):
        data = await _json(request, {"revision", "text", "source_material_ids", "proposal_ids"}, limit=MAX_DRAFT * 6 + 16_384)
        return diagnosis.save_draft(_identifier(project_id), _identifier(data.get("revision")),
                                    data.get("text"), data.get("source_material_ids"), data.get("proposal_ids"))

    @app.put(base + "/draft/grant")
    async def draft_grant(project_id: str, request: Request):
        data = await _json(request, {"revision", "destination", "allowed"})
        view, cancelled = diagnosis.draft_grant(_identifier(project_id), _identifier(data.get("revision")),
                                               data.get("destination"), data.get("allowed"))
        cancel_jobs(cancelled)
        return view

    async def execute(project, identity, *, discovery):
        try:
            await asyncio.wait_for(diagnosis.execute(project, identity, discovery=discovery), timeout=300)
        except TimeoutError:
            diagnosis.fail(project, identity, "diagnosis_timeout", discovery=discovery)
        except asyncio.CancelledError:
            diagnosis.fail(project, identity, "service_interrupted", status="interrupted", discovery=discovery)
            raise

    def dispatch(project_id, intent, *, discovery=False):
        if intent.created:
            job = asyncio.create_task(execute(project_id, intent.id, discovery=discovery))
            jobs[intent.id] = job
            job.add_done_callback(lambda _job: jobs.pop(intent.id, None))
        return intent.response

    @app.post(base + "/runs", status_code=202)
    async def start(project_id: str, request: Request):
        data = await _json(request, {"key", "question", "destination"}, limit=32 * 1024)
        project_id = _identifier(project_id)
        intent = diagnosis.start(project_id, _identifier(data.get("key")), data.get("question"), data.get("destination"))
        return dispatch(project_id, intent)

    @app.post(base + "/runs/{identity}/cancel")
    async def cancel(project_id: str, identity: str):
        run = diagnosis.cancel(_identifier(project_id), _identifier(identity))
        if run["status"] == "cancelled":
            cancel_jobs((run["id"],))
        return run

    @app.get(base + "/world-model")
    def get_world_model(project_id: str, revision: int | None = None):
        return diagnosis.discovery_view(_identifier(project_id), revision)

    @app.put(base + "/world-model")
    async def save_world_model(project_id: str, request: Request):
        data = await _json(request, {"revision", "world_model", "interview_kit", "candidate_run_id", "reviewed_manual_edits"},
                           limit=MAX_BUNDLE_BYTES * 6 + 4096)
        candidate = data.get("candidate_run_id")
        return await run_in_threadpool(
            diagnosis.save_discovery, _identifier(project_id), data.get("revision"), data.get("world_model"),
            data.get("interview_kit"), _identifier(candidate) if candidate is not None else None,
            reviewed_manual_edits=data.get("reviewed_manual_edits", False),
        )

    @app.post(base + "/world-model/synthesize", status_code=202)
    async def synthesize(project_id: str, request: Request):
        data = await _json(request, {"key", "question", "revision", "destination"}, limit=32 * 1024)
        project_id = _identifier(project_id)
        intent = diagnosis.start_discovery(project_id, _identifier(data.get("key")), data.get("revision"),
                                           data.get("question"), data.get("destination"))
        return dispatch(project_id, intent, discovery=True)

    @app.post(base + "/world-model/runs/{identity}/cancel")
    async def cancel_discovery(project_id: str, identity: str):
        run = diagnosis.cancel(_identifier(project_id), _identifier(identity), discovery=True)
        if run["status"] == "cancelled":
            cancel_jobs((run["id"],))
        return run

    @app.get(base + "/interview-kit")
    def get_interview_kit(project_id: str, revision: int | None = None):
        return diagnosis.discovery_view(_identifier(project_id), revision, interview_only=True)

    @app.put(base + "/interview-kit")
    async def save_interview_kit(project_id: str, request: Request):
        data = await _json(request, {"revision", "interview_kit"}, limit=MAX_BUNDLE_BYTES * 6 + 4096)
        return await run_in_threadpool(diagnosis.save_discovery, _identifier(project_id), data.get("revision"),
                                       None, data.get("interview_kit"), interview_only=True)

    @app.get(base + "/research")
    def research_history(project_id: str):
        project_id = _identifier(project_id)
        diagnosis.view(project_id)
        return research.index(project_id)

    @app.get(base + "/research/{identity}")
    def research_detail(project_id: str, identity: str):
        return research.detail(_identifier(project_id), _identifier(identity))

    @app.post(base + "/research", status_code=202)
    async def research_submit(project_id: str, request: Request):
        data = await _json(request, {"key", "revision", "question", "destination", "confirmed"}, limit=32 * 1024)
        if data.get("confirmed") is not True:
            raise FieldworkError("research_confirmation_required", "请核对并确认实际外发问题与目的地。", 422)
        project, revision = _identifier(project_id), _identifier(data.get("revision"))
        return await run_in_threadpool(research.submit, project, _identifier(data.get("key")), revision,
                                       data.get("question"), data.get("destination"))

    @app.post(base + "/research/{identity}/retry")
    def research_retry(project_id: str, identity: str):
        return research.retry(_identifier(project_id), _identifier(identity))


def _deepseek_key(settings):
    deepseek_base = (settings.get("DEEPSEEK_API_BASE") or "").rstrip("/")
    openai_base = (settings.get("OPENAI_BASE_URL") or "").rstrip("/")
    official = {"https://api.deepseek.com", "https://api.deepseek.com/v1"}
    if deepseek_base and deepseek_base not in official:
        raise ValueError("model_configuration_invalid")
    key = settings.get("DEEPSEEK_API_KEY")
    if not key and (deepseek_base in official or openai_base in official):
        if not openai_base or openai_base in official:
            key = settings.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("model_configuration_invalid")
    return key


def main():
    import uvicorn
    from dotenv import dotenv_values

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Local state directory")
    parser.add_argument("--mode", choices=("replay", "mke-replay", "live"), default="replay")
    parser.add_argument("--mke", type=Path)
    parser.add_argument("--dist", type=Path, default=Path("frontend/dist"))
    parser.add_argument("--port", type=int, default=7195)
    parser.add_argument("--research-api", help="Loopback HTTP origin of an isolated public Research API")
    parser.add_argument("--diagnosis-model-env", type=Path,
                        help="Explicit operator-only fieldwork diagnosis destination configuration")
    parser.add_argument("--max-model-calls", type=int, default=1)
    parser.add_argument("--env-file", type=Path, help="Operator-managed provider configuration for live mode")
    connector = parser.add_mutually_exclusive_group()
    connector.add_argument("--feishu-env-file", type=Path, help="Enable the dedicated Feishu test table")
    connector.add_argument("--sandbox-bitable", action="store_true", help="Use a local simulated test table")
    parser.add_argument("--sandbox-drop-create-receipt", action="store_true", help="Simulate a lost reply after the local create")
    parser.add_argument("--sandbox-complete", nargs=5, metavar=("ACTION", "SAMPLE_A", "EVIDENCE_A", "SAMPLE_B", "EVIDENCE_B"))
    parser.add_argument("--register-html", nargs=2, metavar=("VERSION", "FILE"))
    args = parser.parse_args()
    if (args.sandbox_drop_create_receipt or args.sandbox_complete) and not args.sandbox_bitable:
        parser.error("Sandbox controls require --sandbox-bitable.")
    bitable = None
    if args.feishu_env_file:
        from fieldwork.bitable import Bitable, BitableError
        try:
            bitable = Bitable.from_settings(dotenv_values(args.feishu_env_file, interpolate=False, verbose=False))
        except (BitableError, OSError, ValueError) as error:
            parser.exit(1, f"Test-table configuration failed ({getattr(error, 'code', 'configuration_invalid')}).\n")
    elif args.sandbox_bitable:
        from fieldwork.bitable_sandbox import SandboxBitable
        bitable = SandboxBitable(args.root, drop_create_receipt=args.sandbox_drop_create_receipt)
        if args.sandbox_complete:
            if not bitable.complete(*args.sandbox_complete):
                parser.exit(1, "No matching sandbox action.\n")
            print("Sandbox task marked completed.")
            return
    if args.register_html:
        version, file = args.register_html
        try:
            service = FieldworkService(args.root, lambda _: None, ReplayAnalysis(), args.mode)
            path = Path(file)
            with path.open("rb") as source:
                content = source.read(256 * 1024 + 1)
            receipt = service.register_html(int(version), content)
        except (FieldworkError, OSError, ValueError) as error:
            parser.exit(1, f"Registration failed ({getattr(error, 'code', 'invalid_artifact')}).\n")
        print(json.dumps(receipt, ensure_ascii=False))
        return
    model = None
    if args.mode == "live":
        config = dotenv_values(args.env_file, interpolate=False) if args.env_file else {}
        settings = {
            name: os.environ.get(name) or config.get(name)
            for name in ("DEEPSEEK_API_BASE", "DEEPSEEK_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_KEY")
        }
        try:
            model = DeepSeekAnalysis(_deepseek_key(settings), max_calls=args.max_model_calls)
        except ValueError:
            parser.exit(1, "Fieldwork live needs an official DeepSeek configuration and a valid request limit.\n")
    diagnosis_runner = None
    if args.diagnosis_model_env is not None:
        from fieldwork.diagnosis_runtime import DiagnosisFailure, diagnosis_runner_from_environment
        try:
            settings = dotenv_values(args.diagnosis_model_env, interpolate=False)
            diagnosis_runner = diagnosis_runner_from_environment(settings)
            if diagnosis_runner is None:
                raise ValueError
        except (OSError, ValueError, DiagnosisFailure):
            parser.exit(1, "Invalid Fieldwork diagnosis model destination configuration.\n")
    app = create_app(args.root, mode=args.mode, mke=args.mke, model=model, dist=args.dist,
                     bitable=bitable, research_api=args.research_api, diagnosis_runner=diagnosis_runner)
    # PDF intake carries the private display title in its local request URL.
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
