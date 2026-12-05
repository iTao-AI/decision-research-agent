"""A confirmed diagnosis question crosses the real isolated Research contract."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest

from agent.deepagents_harness import build_generic_harness
from api import server
from api.public_research_store import load_public_research_store
from api.research_execution_service import ResearchExecutionService
from api.run_repository import get_run
from fieldwork import research
from fieldwork.service import FieldworkError
from fieldwork.web import create_app
from scripts.research_evidence_native_fixture import AUTH_HEADERS, NativeFindingsModel
from tools import tavily_tools


ORIGIN = "http://127.0.0.1:8769"
RECEIPT = "/api/runs/creation/receipt"
QUESTION = "How can a small ferry terminal trial compare two ways to count missed passenger handovers?"
SOURCE = "https://example.org/ferry-handover-trials"
EXCERPT = "Count handovers separately during the two departure windows."


@pytest.fixture
def public_service(monkeypatch, tmp_path, authenticated_runtime_access):
    database = tmp_path / "isolated-research.sqlite3"
    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(database))
    monkeypatch.setattr(server, "output_dir", tmp_path / "research-workspace")
    monkeypatch.setattr(server.app.state, "public_research_enabled", True)
    model = NativeFindingsModel(candidate_payload={
        "schema_version": "dra.research-findings-candidate.v1",
        "findings": [{
            "question_id": "q1",
            "statement": "Compare complete departure windows before aggregating the missed handovers.",
            "references": [{"source_url": SOURCE, "excerpt": EXCERPT}],
        }],
        "dispositions": [{"question_id": "q1", "status": "candidate_findings"}],
        "limitations": ["The fixture source covers this counting method only."],
    })
    service = ResearchExecutionService(
        harness=build_generic_harness(model=model, public_only=True), project_root=tmp_path,
    )
    monkeypatch.setattr(server, "run_deep_agent", service.execute)
    search_calls = []

    def search(query, **_options):
        search_calls.append(query)
        return json.dumps({"results": [{"url": SOURCE, "content": "Pilot handbook. " + EXCERPT}]})

    monkeypatch.setattr(tavily_tools, "_internet_search_impl", search)
    transport = SimpleNamespace(client=None, lose_reply=False, drop_create=False, legacy=False,
                                posts=[], receipts=[], accepted=[], search_calls=search_calls, model=model)

    def forward(request):
        path = request.url.path
        headers = {**dict(request.headers), **AUTH_HEADERS}
        if request.method == "POST":
            transport.posts.append((path, request.headers["Idempotency-Key"],
                                    request.headers["X-DRA-Research-Store"], json.loads(request.content)))
            if transport.drop_create:
                transport.drop_create = False
                raise httpx.ConnectError("synthetic loss before acceptance", request=request)
        if path == RECEIPT:
            transport.receipts.append((request.method, request.content, request.url.query,
                                       request.headers["Idempotency-Key"], request.headers["X-DRA-Research-Store"]))
            if transport.legacy:
                return httpx.Response(404, json={"detail": "Not Found"})
        response = transport.client.request(request.method, path, headers=headers, content=request.content)
        if request.method == "POST" and response.status_code == 200:
            transport.accepted.append(response.json()["run_id"])
            if transport.lose_reply:
                transport.lose_reply = False
                raise httpx.ReadError("synthetic lost acceptance", request=request)
        return httpx.Response(response.status_code, headers=response.headers, stream=httpx.ByteStream(response.content))

    def create_client(**options):
        assert options["trust_env"] is False and options["follow_redirects"] is False
        return httpx.Client(transport=httpx.MockTransport(forward), **options)

    monkeypatch.setattr(research, "httpx", SimpleNamespace(Client=create_client, HTTPError=httpx.HTTPError))
    return transport


def wait_for_delivery(client, run_id, expected):
    async def completed():
        for _ in range(100):
            projected = await asyncio.to_thread(get_run, run_id=run_id)
            if projected["delivery_status"] == expected:
                return
            await asyncio.sleep(0.025)
        pytest.fail(f"The native public graph did not reach delivery {expected}")

    client.portal.call(completed)


def test_approved_question_recovers_lost_acceptance_and_returns_native_findings(tmp_path, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    root = tmp_path / "fieldwork-diagnosis"
    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    public_service.lose_reply = True
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(root, api=ORIGIN, validate_outbound=lambda *_: None)
        assert workbench.index(project) == []
        assert workbench.destination == ORIGIN
        first = workbench.submit(project, key, revision, QUESTION, ORIGIN)
        assert first["status"] == "uncertain" and first["run_id"] is None
        assert first["project_id"] == project and first["revision"] == revision
        assert public_service.posts[0][3] == {
            "query": QUESTION,
            "profile_id": "generic-evidence-report",
            "scope": {"questions": [{"question_id": "q1", "text": QUESTION}], "report_language": "zh-CN"},
        }
        assert public_service.posts[0][1] != key
        wait_for_delivery(client, public_service.accepted[0], "ready")

    with TestClient(server.app) as client:
        public_service.client = client
        reopened = DiagnosisResearch(root, api=ORIGIN, validate_outbound=lambda *_: None)
        assert reopened.index(project)[0]["id"] == first["id"]
        assert reopened.detail(project, first["id"])["status"] == "uncertain"
        assert reopened.submit(project, key, revision, QUESTION, ORIGIN)["id"] == first["id"]
        assert len(public_service.posts) == 1

        result = reopened.retry(project, first["id"])
        assert result["run_id"] and result["run"]["run_id"] == result["run_id"]
        assert result["status"] == "ready" and result["revision"] == revision
        report = result["findings"]["report"]
        assert report["run_id"] == result["run_id"]
        ref = report["findings"][0]["references"][0]
        assert ref["snippet"][ref["excerpt_start"]:ref["excerpt_end"]] == EXCERPT
        assert ref["source_url"] == SOURCE and ref["evidence_id"] and ref["evidence_fingerprint"]
        assert result["findings"]["artifact"]["artifact_id"] == "research-findings.json"
        assert len(result["findings"]["artifact"]["content_hash"]) == 64
        assert reopened.retry(project, result["id"])["run_id"] == result["run_id"]

    assert len(public_service.posts) == 1
    assert public_service.accepted == [result["run_id"]]
    assert len(public_service.search_calls) == 1


def test_reopening_against_a_different_store_cannot_retry_the_approved_intent(tmp_path, monkeypatch, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    public_service.lose_reply = True
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)
        first = workbench.submit(project, key, revision, QUESTION, ORIGIN)

    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(tmp_path / "replacement.sqlite3"))
    with TestClient(server.app) as client:
        public_service.client = client
        assert workbench.detail(project, first["id"])["connection"] == "changed"
        with pytest.raises(FieldworkError) as changed:
            workbench.retry(project, first["id"])
        assert changed.value.code == "research_store_changed"
    assert len(public_service.posts) == 1 and not public_service.receipts


def test_intent_is_scoped_to_its_project_question_draft_and_destination(tmp_path, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)
        with pytest.raises(FieldworkError) as mismatch:
            workbench.submit(project, key, revision, QUESTION, "http://127.0.0.1:9999")
        assert mismatch.value.code == "research_destination_changed"
        assert not public_service.posts

        first = workbench.submit(project, key, revision, QUESTION, ORIGIN)
        with pytest.raises(FieldworkError) as edited:
            workbench.submit(project, key, str(uuid4()), QUESTION, ORIGIN)
        assert edited.value.code == "research_intent_exists"
        with pytest.raises(FieldworkError) as edited:
            workbench.submit(project, key, revision, "A different public question?", ORIGIN)
        assert edited.value.code == "research_intent_exists"
        unrelated = str(uuid4())
        assert workbench.index(unrelated) == []
        for operation in (workbench.detail, workbench.retry):
            with pytest.raises(FieldworkError) as missing:
                operation(unrelated, first["id"])
            assert missing.value.status == 404
    assert len(public_service.posts) == 1


def test_unconfigured_service_keeps_empty_project_research_history_available(tmp_path):
    from fieldwork.diagnosis_research import DiagnosisResearch

    workbench = DiagnosisResearch(tmp_path, validate_outbound=lambda *_: None)
    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    assert workbench.destination is None
    assert workbench.index(project) == []
    with pytest.raises(FieldworkError) as offline:
        workbench.submit(project, key, revision, QUESTION, ORIGIN)
    assert offline.value.code == "research_unconfigured"
    assert workbench.index(project) == []


def test_research_ledger_refuses_a_database_owned_by_the_public_service(tmp_path):
    from fieldwork.diagnosis_research import DiagnosisResearch

    load_public_research_store(tmp_path / "diagnosis-research.sqlite3", enabled=True)
    with pytest.raises(ValueError, match="research_ledger_not_isolated"):
        DiagnosisResearch(tmp_path, api=ORIGIN, validate_outbound=lambda *_: None)


def test_concurrent_confirmations_share_one_native_create(tmp_path, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)

        def confirm(_worker):
            return workbench.submit(project, key, revision, QUESTION, ORIGIN)

        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = workers.map(confirm, range(2))
        assert first["id"] == second["id"]
        wait_for_delivery(client, public_service.accepted[0], "ready")
        assert workbench.detail(project, first["id"])["status"] == "ready"
    assert len(public_service.posts) == 1


def test_undeliverable_native_run_remains_visible_without_starting_a_replacement(tmp_path, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    public_service.model.mode = "missing"
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)
        accepted = workbench.submit(project, key, revision, QUESTION, ORIGIN)
        wait_for_delivery(client, accepted["run_id"], "blocked")
        failed = workbench.detail(project, accepted["id"])
        assert failed["status"] == "failed" and failed["findings"] is None
        assert failed["run"]["delivery_status"] == "blocked"
        assert workbench.retry(project, accepted["id"])["run_id"] == accepted["run_id"]
    assert len(public_service.posts) == 1


def test_fieldwork_http_recovers_native_citations_after_question_enters_private_draft(
    tmp_path, public_service, monkeypatch,
):
    projects = "/api/fieldwork/diagnosis/projects"
    root = tmp_path / "fieldwork"
    local_url = "http://127.0.0.1:7217"

    def checked(response):
        assert response.is_success, response.text
        return response.json()

    with (TestClient(server.app) as native,
          TestClient(create_app(root, research_api=ORIGIN), base_url=local_url) as workbench):
        public_service.client = native
        first = checked(workbench.post(projects, json={"title": "Willow Mooring Dispatch"}))
        project = f"{projects}/{first['id']}"
        blank = checked(workbench.get(project))
        assert blank["draft"]["text"] == "" and not blank["materials"] and not blank["runs"]
        assert not blank["latest_proposal"] and blank["research_destination"] == ORIGIN
        assert checked(workbench.get(f"{project}/research")) == []
        approval = {
            "key": str(uuid4()), "revision": blank["draft"]["revision"],
            "destination": blank["research_destination"], "question": QUESTION, "confirmed": True,
        }
        unconfirmed = workbench.post(f"{project}/research", json={**approval, "confirmed": False})
        assert unconfirmed.status_code == 422
        assert unconfirmed.json()["detail"]["code"] == "research_confirmation_required"
        leaked = workbench.post(f"{project}/research", json={**approval, "question": "Review Willow Mooring Dispatch."})
        assert leaked.status_code == 422 and leaked.json()["detail"]["code"] == "private_content_detected"
        assert not public_service.posts

        public_service.lose_reply = True
        response = workbench.post(f"{project}/research", json=approval)
        assert response.status_code == 202, response.text
        lost = response.json()
        assert lost["status"] == "uncertain" and lost["revision"] == approval["revision"]
        assert public_service.posts[0][3] == {
            "query": QUESTION, "profile_id": "generic-evidence-report",
            "scope": {"questions": [{"question_id": "q1", "text": QUESTION}], "report_language": "zh-CN"},
        }
        private_material = "The saffron feeder sticks before the emergency lever test."
        checked(workbench.post(f"{project}/materials", json={
            "title": "Inspection notebook", "kind": "text", "content": private_material,
        }))
        leaked_note = workbench.post(f"{project}/research", json={
            **approval, "key": str(uuid4()), "question": f"How do others diagnose this? {private_material}",
        })
        assert leaked_note.status_code == 422 and leaked_note.json()["detail"]["code"] == "private_content_detected"
        assert len(public_service.posts) == 1
        changed = checked(workbench.put(f"{project}/draft", json={
            "revision": approval["revision"], "text": f"Retain my local note. {QUESTION}",
        }))
        assert changed["revision"] != approval["revision"]
        alternate = checked(workbench.post(projects, json={"title": "Granite Arrival Desk"}))
        other = f"{projects}/{alternate['id']}"
        wait_for_delivery(native, public_service.accepted[0], "ready")

    with (TestClient(server.app) as native,
          TestClient(create_app(root, research_api=ORIGIN), base_url=local_url) as workbench):
        public_service.client = native
        assert checked(workbench.get(project))["draft"] == changed
        history = checked(workbench.get(f"{project}/research"))
        assert len(history) == 1 and history[0]["id"] == lost["id"]
        research_route = f"{project}/research/{lost['id']}"
        assert checked(workbench.get(research_route))["status"] == "uncertain"
        same = checked(workbench.post(f"{project}/research", json=approval))
        assert same["status"] == "uncertain" and same["id"] == lost["id"]
        mismatched = workbench.post(f"{project}/research", json={**approval, "revision": changed["revision"]})
        assert mismatched.status_code == 409
        assert not public_service.receipts
        assert checked(workbench.get(f"{other}/research")) == []
        assert workbench.get(f"{other}/research/{lost['id']}").status_code == 404
        assert workbench.post(f"{other}/research/{lost['id']}/retry").status_code == 404
        assert len(public_service.posts) == 1

        async def unexpected_dispatch(_run_id):
            pytest.fail("A creation receipt lookup must not dispatch a run")

        def unexpected_wake():
            pytest.fail("A creation receipt lookup must not wake the worker")

        worker = native.app.state.run_dispatch_worker
        monkeypatch.setattr(worker, "dispatch_run", unexpected_dispatch)
        monkeypatch.setattr(worker, "wake", unexpected_wake)
        _, native_key, original_store, _ = public_service.posts[0]
        native_headers = {**AUTH_HEADERS, "Idempotency-Key": native_key, "X-DRA-Research-Store": original_store}
        assert native.get(RECEIPT, headers={**AUTH_HEADERS, "Idempotency-Key": native_key}).status_code == 404
        assert native.get(RECEIPT, headers={**native_headers, "X-DRA-Research-Store": "a" * 32}).status_code == 409
        assert native.get(RECEIPT, headers={**native_headers, "Idempotency-Key": "short"}).status_code == 422
        absent = native.get(RECEIPT, headers={**native_headers, "Idempotency-Key": "unaccepted-creation"})
        assert absent.status_code == 404 and absent.headers["Cache-Control"] == "no-store"
        recovered = checked(workbench.post(f"{research_route}/retry"))
        assert recovered["status"] == "ready" and recovered["revision"] == approval["revision"]
        delivered = checked(workbench.get(research_route))
        assert delivered == recovered
        assert checked(workbench.post(f"{project}/research", json=approval)) == recovered
        assert delivered["findings"]["report"]["run_id"] == delivered["run_id"]
        reference = delivered["findings"]["report"]["findings"][0]["references"][0]
        assert reference["source_url"] == SOURCE and reference["excerpt"] == EXCERPT
        assert reference["snippet"][reference["excerpt_start"]:reference["excerpt_end"]] == EXCERPT
        assert checked(workbench.get(project))["draft"] == changed

    assert len(public_service.posts) == 1
    _, key, store, _ = public_service.posts[0]
    assert public_service.receipts == [("GET", b"", b"", key, store)]
    assert len(public_service.accepted) == 1 and len(public_service.search_calls) == 1


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("private_now", [False, True])
def test_fieldwork_retries_unaccepted_create_only_with_current_privacy_clearance(
    tmp_path, public_service, legacy, private_now,
):
    projects = "/api/fieldwork/diagnosis/projects"
    with (TestClient(server.app) as native,
          TestClient(create_app(tmp_path / "workbench", research_api=ORIGIN), base_url="http://127.0.0.1") as workbench):
        public_service.client = native
        public_service.legacy = legacy
        created = workbench.post(projects, json={"title": "Willow Mooring Dispatch"}).json()
        project = f"{projects}/{created['id']}"
        draft = workbench.get(project).json()["draft"]
        approval = {
            "key": str(uuid4()), "revision": draft["revision"], "destination": ORIGIN,
            "question": QUESTION, "confirmed": True,
        }
        public_service.drop_create = True
        lost = workbench.post(f"{project}/research", json=approval).json()
        assert lost["status"] == "uncertain" and not public_service.accepted
        route = f"{project}/research/{lost['id']}"
        if private_now:
            response = workbench.put(f"{project}/draft", json={
                "revision": draft["revision"], "text": QUESTION,
            })
            assert response.status_code == 200
        same = workbench.post(f"{project}/research", json=approval)
        assert same.status_code == 202, same.text
        assert same.json()["status"] == "uncertain"
        assert len(public_service.posts) == 1 and not public_service.receipts
        retry = workbench.post(f"{route}/retry")
        _, key, store, _ = public_service.posts[0]
        assert public_service.receipts == [("GET", b"", b"", key, store)]
        if private_now:
            assert retry.status_code == 422 and retry.json()["detail"]["code"] == "private_content_detected"
            assert workbench.get(route).json()["status"] == "uncertain"
            assert len(public_service.posts) == 1 and not public_service.accepted
        else:
            assert retry.status_code == 200, retry.text
            assert retry.json()["run_id"] == public_service.accepted[0]
            assert public_service.posts[0] == public_service.posts[1] and len(public_service.accepted) == 1


@pytest.mark.parametrize("field", ["scope", "thread_id"])
def test_unverified_creation_receipt_keeps_fieldwork_uncertain_without_redispatch(
    tmp_path, monkeypatch, public_service, field,
):
    from fieldwork.diagnosis_research import DiagnosisResearch

    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)
        project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
        public_service.lose_reply = True
        lost = workbench.submit(project, key, revision, QUESTION, ORIGIN)
        run_id = public_service.accepted[0]
        native_request = workbench.api.request

        def unverified_request(path, **kwargs):
            response = native_request(path, **kwargs)
            return {**response, field: "does-not-match"} if path == f"/api/runs/{run_id}" else response

        monkeypatch.setattr(workbench.api, "request", unverified_request)
        retry = workbench.retry(project, lost["id"])
        assert retry["status"] == "uncertain" and retry["run_id"] is None
        assert len(public_service.receipts) == len(public_service.posts) == 1


def test_ready_native_run_with_unverified_artifact_surfaces_result_issue(tmp_path, monkeypatch, public_service):
    from fieldwork.diagnosis_research import DiagnosisResearch

    project, revision, key = str(uuid4()), str(uuid4()), str(uuid4())
    with TestClient(server.app) as client:
        public_service.client = client
        workbench = DiagnosisResearch(tmp_path / "diagnosis", api=ORIGIN, validate_outbound=lambda *_: None)
        accepted = workbench.submit(project, key, revision, QUESTION, ORIGIN)
        wait_for_delivery(client, accepted["run_id"], "ready")
        native_request = workbench.api.request

        def unreadable_artifact(path, **kwargs):
            response = native_request(path, **kwargs)
            if path.endswith("/findings"):
                return {**response, "report": {}}
            return response

        monkeypatch.setattr(workbench.api, "request", unreadable_artifact)
        result = workbench.detail(project, accepted["id"])
        assert result["status"] == "failed" and result["findings"] is None
        assert result["run"]["delivery_status"] == "ready"
        assert len(public_service.posts) == 1
