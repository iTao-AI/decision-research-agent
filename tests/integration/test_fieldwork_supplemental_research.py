"""Fieldwork owns the association and talks to Research over its native HTTP routes."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest
from fastapi.testclient import TestClient

from fieldwork.analysis import ReplayAnalysis
from fieldwork.service import FieldworkService
from fieldwork.web import create_app
from .test_fieldwork_after_sales import BASE, Evidence, action_post, admit_case, analyze_pair, apply_review, upload


RESEARCH = BASE + "/research"
STORE = "a" * 32
RUN = "run_" + "2" * 32
QUESTIONS = [
    {"question_id": "q1", "text": "脱敏样本回放能验证哪些跨班交接步骤？"},
    {"question_id": "q2", "text": "哪些结果仍须在现场观察实时告警？"},
]
REQUEST = {"questions": QUESTIONS, "report_language": "zh-CN"}
NATIVE_REQUEST = {"query": QUESTIONS[0]["text"], "profile_id": "generic-evidence-report", "scope": REQUEST}


@pytest.fixture
def prepared(tmp_path):
    client, _, table, letter, order, pdf = admit_case(tmp_path)
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    preview = client.get(BASE + "/walkthrough").json()["preview"]
    assert action_post(client, "preflight").json()["preflight"]["ok"]
    action = action_post(client, "authorize", preview_id=preview["preview_id"], authorized=True).json()["action"]
    identity = action["action_id"]
    assert table.complete(identity, "YB-41", "GC-41", "YB-57", "GC-57")
    done = action_post(client, "reconcile", action_id=identity).json()["action"]
    assert action_post(client, "confirm", action_id=identity, readback_digest=done["readback_digest"], verified=True).status_code == 200
    assert apply_review(client, analyze_pair(client, letter, order), "accept").json()["confirmed"]["version"] == 3
    return client, letter, pdf


class NativeResearch:
    def __init__(self):
        self.store = STORE
        self.available = True
        self.ready = True
        self.failed = False
        self.posts = []
        self.accepted = {}
        self.gets = []
        self.drop_reply = False
        self.redirect = False
        self.before_post = lambda: None
        self.before_findings = lambda: None
        self.serve_findings = True
        self.acceptance = {"run_id": RUN, "status": "started", "thread_id": RUN,
                           "segment_id": RUN + "_seg_000", "idempotent_replay": False}

    def findings(self):
        url = "https://example.org/shift-handover"
        report = {
            "schema_version": "dra.research-findings.v1", "run_id": RUN, "profile_id": "generic-evidence-report",
            "profile_version": "1", "questions": QUESTIONS,
            "findings": [{"finding_id": "f1", "question_id": "q1", "statement": "可用记录核查交接步骤。", "references": [{
                "source_url": url, "source_identity": url, "evidence_id": "ev_shift", "evidence_fingerprint": "0" * 64,
                "snippet": "交接记录", "excerpt": "交接", "excerpt_start": 0, "excerpt_end": 2,
            }]}],
            "dispositions": [{"question_id": "q1", "status": "candidate_findings"},
                             {"question_id": "q2", "status": "unresolved", "reason": "待现场观察。"}],
            "reported_contradictions": [], "limitations": [],
        }
        content = json.dumps(report, ensure_ascii=False)
        return {"run_id": RUN, "execution_status": "completed", "delivery_status": "ready", "report": report,
                "artifact": {"artifact_id": "research-findings.json", "kind": "research_findings_json", "media_type": "application/json",
                             "content": content, "content_hash": hashlib.sha256(content.encode()).hexdigest()}}

    def get(self, path, headers):
        self.gets.append(path)
        if not self.available:
            return 503, {}
        if path == "/health":
            return 200, {"service": "decision-research-agent", "public_research": {"store_id": self.store}}
        if headers.get("X-DRA-Research-Store") != self.store:
            return 409, {"detail": {"code": "research_store_mismatch"}}
        if path == f"/api/runs/{RUN}" and self.accepted:
            accepted = next(iter(self.accepted.values()))
            return 200, {"run_id": RUN, "thread_id": RUN, **accepted,
                         "execution_status": "failed" if self.failed else "completed" if self.ready else "running",
                         "delivery_status": "failed" if self.failed else "ready" if self.ready else "pending",
                         "review_status": "not_required",
                         "state_version": 3, "segments": [], "evidence": []}
        if path == f"/api/runs/{RUN}/findings" and self.serve_findings:
            self.before_findings()
            return 200, self.findings()
        if path == f"/api/runs/{RUN}/result":
            text = "# 走查方法"
            return 200, {"run_id": RUN, "execution_status": "completed", "delivery_status": "ready", "artifact": {
                "artifact_id": "research-report.md", "kind": "research_findings_markdown", "media_type": "text/markdown",
                "content": text, "content_hash": hashlib.sha256(text.encode()).hexdigest()}}
        return 409, {"detail": "result unavailable"}


@pytest.fixture
def native():
    research = NativeResearch()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, payload):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            if code == 307:
                self.send_header("Location", "/should-not-follow")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def do_GET(self):
            self.reply(*research.get(self.path, self.headers))

        def do_POST(self):
            key = self.headers.get("Idempotency-Key")
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            research.posts.append((self.path, key, self.headers.get("X-DRA-Research-Store"), payload))
            research.before_post()
            if research.redirect:
                self.reply(307, {})
                return
            if self.headers.get("X-DRA-Research-Store") != research.store:
                self.reply(409, {"detail": {"code": "research_store_mismatch"}})
                return
            if not key or self.path != "/api/runs":
                self.reply(422, {})
                return
            research.accepted.setdefault(key, payload)
            self.reply(200, {"ignored": RUN} if research.drop_reply else research.acceptance)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}", research
        server.shutdown()
        thread.join()


def client_at(root, origin):
    service = FieldworkService(root, lambda _: Evidence(), ReplayAnalysis(), "mke-replay")
    return TestClient(create_app(root, service=service, research_api=origin), base_url="http://127.0.0.1:7195"), service.store


def active(client):
    index = client.get(RESEARCH)
    assert index.status_code == 200, index.text
    identity = index.json()["active_id"]
    assert identity
    return f"{RESEARCH}/{identity}"


def test_only_current_confirmed_walkthrough_opens_a_read_only_draft(tmp_path, prepared):
    unprepared, _, _, _, _, _ = admit_case(tmp_path / "unprepared")
    assert unprepared.get(RESEARCH).json() == {"active_id": None, "records": []}
    client, _, _ = prepared
    path = active(client)
    draft = client.get(path).json()
    assert draft["status"] == "draft" and draft["connection"] == "unconfigured" and draft["run_id"] is None
    assert draft["version"] == 3 and draft["action"]["action"] == "与售后主管走查两份脱敏样本"
    assert draft["applicable"] and draft["evidence"]
    assert client.get(RESEARCH).json()["records"] == []
    assert client.post(path + "/submit", json=REQUEST).status_code == 409


def test_lost_acceptance_is_durable_and_only_explicit_retry_posts_the_original_request(tmp_path, prepared, native, monkeypatch):
    origin, research = native
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    client, store = client_at(tmp_path, origin)
    path = active(client)
    research.drop_reply = True

    def verify_persisted_intent():
        with store.connect() as db:
            row = db.execute("SELECT * FROM supplemental_research").fetchone()
            assert row["request_key"] == research.posts[0][1] and row["run_id"] is None
            assert json.loads(row["request"]) == NATIVE_REQUEST and row["store_id"] == STORE

    research.before_post = verify_persisted_intent
    first = client.post(path + "/submit", json=REQUEST)
    assert first.status_code == 200 and first.json()["status"] == "uncertain"
    assert research.posts == [("/api/runs", research.posts[0][1], STORE, NATIVE_REQUEST)]
    reopened, _ = client_at(tmp_path, origin)
    assert reopened.get(path).json()["status"] == "uncertain"
    assert reopened.post(path + "/submit", json=REQUEST).json()["status"] == "uncertain"
    assert len(research.posts) == 1

    research.drop_reply = False
    retried = reopened.post(path + "/retry", json={}).json()
    assert retried["status"] == "accepted" and retried["run_id"] == RUN
    assert retried["findings"]["report"]["findings"][0]["finding_id"] == "f1"
    assert retried["result"]["artifact"]["content"] == "# 走查方法"
    assert len(research.accepted) == 1 and research.posts[0] == research.posts[1]
    assert reopened.post(path + "/retry", json={}).json()["run_id"] == RUN
    assert len(research.posts) == 2


def test_target_change_and_offline_recovery_keep_existing_run_bound(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    research.drop_reply = True
    assert client.post(path + "/submit", json=REQUEST).json()["status"] == "uncertain"
    research.store = "b" * 32
    assert client.get(path).json()["connection"] == "changed"
    assert client.post(path + "/retry", json={}).status_code == 409
    assert len(research.posts) == 1
    research.store = STORE
    research.available = False
    assert client.get(path).json()["connection"] == "unavailable"
    assert client.post(path + "/retry", json={}).status_code == 503
    research.available, research.drop_reply = True, False
    assert client.post(path + "/retry", json={}).json()["run_id"] == RUN
    research.serve_findings = False
    detail = client.get(path).json()
    assert detail["run_id"] == RUN and detail["findings"] is None
    assert detail["run"]["delivery_status"] == "ready"
    research.accepted.clear()
    missing = client.get(path).json()
    assert missing["run_id"] == RUN and missing["connection"] == "unavailable"
    assert len(research.posts) == 2


def test_all_five_bounded_unicode_questions_fit_the_submit_route(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    long_scope = {"questions": [{"question_id": f"q{i}", "text": "样" * 4096} for i in range(1, 6)],
                  "report_language": "zh-CN"}
    response = client.post(path + "/submit", json=long_scope)
    assert response.status_code == 200
    assert research.posts[0][3]["scope"] == long_scope


def test_post_rejects_project_identifiers_and_redirects_without_disclosing_data(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    private_question = {"report_language": "en", "questions": [{"question_id": "q1", "text": "核实 YB-41 的交接步骤"}]}
    assert client.post(path + "/submit", json=private_question).status_code == 422
    assert client.post(path + "/submit", json={**REQUEST, "target": "https://example.org"}).status_code == 400
    assert not research.posts
    research.redirect = True
    assert client.post(path + "/submit", json=REQUEST).json()["status"] == "uncertain"
    assert len(research.posts) == 1 and "/should-not-follow" not in research.gets
    with pytest.raises(ValueError):
        client_at(tmp_path, "http://example.org")


def test_concurrent_submit_coalesces_and_changed_questions_require_a_new_confirmation(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: client.post(path + "/submit", json=REQUEST).json(), range(2)))
    assert [response["run_id"] for response in results] == [RUN, RUN]
    assert len(research.posts) == 1
    assert client.post(path + "/submit", json={**REQUEST, "report_language": "en"}).status_code == 409


def test_incomplete_receipt_cannot_bind_a_run(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    research.acceptance = {"run_id": RUN, "status": "started"}
    response = client.post(path + "/submit", json=REQUEST)
    assert response.status_code == 200
    assert response.json()["status"] == "uncertain" and response.json()["run_id"] is None


@pytest.mark.parametrize("wrong_run", [True, False], ids=["wrong-run", "wrong-thread"])
def test_plausible_corrupt_receipt_keeps_intent_recoverable(tmp_path, prepared, native, wrong_run):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    expected = research.acceptance.copy()
    other_id = "run_" + "3" * 32
    if wrong_run:
        research.acceptance.update(run_id=other_id, segment_id=other_id + "_seg_000")
    else:
        research.acceptance["thread_id"] = other_id

    submitted = client.post(path + "/submit", json=REQUEST).json()
    assert submitted["status"] == "uncertain" and submitted["run_id"] is None
    assert client.get(path).json()["status"] == "uncertain" and len(research.posts) == 1
    research.acceptance = {**expected, "idempotent_replay": True}
    recovered = client.post(path + "/retry", json={}).json()
    assert recovered["status"] == "accepted" and recovered["run_id"] == RUN
    assert len(research.posts) == 2 and research.posts[0] == research.posts[1]
    assert len(research.accepted) == 1


def test_store_change_after_health_probe_cannot_accept_create_in_new_store(tmp_path, prepared, native):
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    research.before_post = lambda: setattr(research, "store", "b" * 32)
    submitted = client.post(path + "/submit", json=REQUEST).json()
    assert submitted["status"] == "uncertain" and submitted["connection"] == "changed"
    assert research.accepted == {}
    assert client.post(path + "/retry", json={}).status_code == 409
    assert len(research.posts) == 1


def test_research_failure_leaves_interviews_available(tmp_path, prepared, native):
    base, _, _ = prepared
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    research.failed = True
    submitted = client.post(path + "/submit", json=REQUEST).json()
    assert submitted["run"]["execution_status"] == "failed"
    assert submitted["findings"] is None and submitted["result"] is None
    response = client.post(path + "/follow-up", json={
        "revision": submitted["revision"], "note": "核实走查验收目标。", "owner": "验收负责人",
    })
    assert response.status_code == 200 and response.json()["follow_up"]["owner"] == "验收负责人"
    assert len(research.posts) == 1
    interview = next(item for item in base.get(BASE).json()["confirmed"]["items"] if item["area"] == "interview")
    assert interview["state"] == "proceed"


def test_local_follow_up_precedes_research_and_keeps_its_history(tmp_path, prepared, native):
    base, letter, pdf = prepared
    origin, native_api = native
    native_api.available = False
    client, store = client_at(tmp_path, origin)
    path = active(client)
    draft = client.get(path).json()
    before = base.get(BASE).json()
    before_action = base.get(BASE + "/walkthrough").json()["action"]
    note = {"note": "核实本次走查的验收目标。", "owner": "客户验收负责人"}
    follow_up = {"revision": draft["revision"], **note}
    assert client.post(path + "/follow-up", json={**follow_up, "revision": draft["revision"] - 1}).status_code == 409
    first = client.post(path + "/follow-up", json=follow_up)
    assert first.status_code == 200
    assert first.json()["follow_up"] == note
    assert first.json()["status"] == "draft" and first.json()["run_id"] is None
    assert client.post(path + "/follow-up", json=follow_up).json()["follow_up"] == note
    assert not native_api.posts
    assert base.get(BASE).json() == before
    assert base.get(BASE + "/walkthrough").json()["action"] == before_action
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM supplemental_research").fetchone()[0] == 0

    reopened, _ = client_at(tmp_path, None)
    assert reopened.get(path).json()["follow_up"] == note
    upload(base, "新回函", pdf("round-05", "correspondence"), replace=letter)
    index = reopened.get(RESEARCH).json()
    assert index["active_id"] is None
    assert index["records"] == [{"id": draft["id"], "version": 3, "revision": draft["revision"],
                                 "status": "draft", "applicable": False}]
    historical = reopened.get(path).json()
    assert historical["follow_up"] == note and historical["evidence"] and not historical["applicable"]
    assert reopened.post(path + "/follow-up", json=follow_up).status_code == 409


def test_assessment_binds_native_artifact_and_remains_readable_after_material_change(tmp_path, prepared, native):
    base, letter, pdf = prepared
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    draft = client.get(path).json()
    note = {"note": "核实实时观察项。", "owner": "验收负责人"}
    assert client.post(path + "/follow-up", json={"revision": draft["revision"], **note}).status_code == 200
    assert not research.posts
    submitted = client.post(path + "/submit", json=REQUEST).json()
    before = base.get(BASE).json()
    before_action = base.get(BASE + "/walkthrough").json()["action"]
    report = research.findings()["artifact"]
    assessment = {"revision": submitted["revision"], "artifact_id": report["artifact_id"], "content_hash": report["content_hash"],
                  "finding_ids": ["f1"], "decision": "follow_up", "note": "保留现有安排；核实现场观察的验收目标。", "owner": "验收负责人"}
    assert client.post(path + "/assessment", json={**assessment, "finding_ids": ["f2"]}).status_code == 409
    assert client.post(path + "/assessment", json={**assessment, "content_hash": "1" * 64}).status_code == 409
    saved = client.post(path + "/assessment", json=assessment)
    assert saved.status_code == 200 and saved.json()["assessment"]["note"] == assessment["note"]
    assert saved.json()["follow_up"] == note
    assert len(client.get(RESEARCH).json()["records"]) == 1
    assert client.post(path + "/assessment", json=assessment).json()["assessment"] == saved.json()["assessment"]
    reopened, _ = client_at(tmp_path, origin)
    assert reopened.get(path).json()["assessment"] == saved.json()["assessment"]
    assert base.get(BASE).json() == before
    assert base.get(BASE + "/walkthrough").json()["action"] == before_action

    upload(base, "新回函", pdf("round-05", "correspondence"), replace=letter)
    old = reopened.get(path).json()
    assert base.get(BASE).json()["confirmed"]["version"] == 3
    assert not old["applicable"] and old["assessment"] == saved.json()["assessment"] and old["evidence"]
    assert reopened.get(RESEARCH).json()["active_id"] is None
    assert reopened.post(path + "/assessment", json=assessment).status_code == 409


def test_assessment_rechecks_revision_after_native_read(tmp_path, prepared, native):
    base, letter, pdf = prepared
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    submitted = client.post(path + "/submit", json=REQUEST).json()
    report = research.findings()["artifact"]
    research.before_findings = lambda: upload(base, "新回函", pdf("round-05", "correspondence"), replace=letter)
    response = client.post(path + "/assessment", json={
        "revision": submitted["revision"], "artifact_id": report["artifact_id"], "content_hash": report["content_hash"],
        "finding_ids": ["f1"], "decision": "keep", "note": "先保持走查安排。", "owner": "",
    })
    assert response.status_code == 409
    assert client.get(path).json()["assessment"] is None


def test_assessment_is_fenced_while_replacement_intake_is_pending(tmp_path, prepared, native):
    _, letter, pdf = prepared
    origin, research = native
    client, _ = client_at(tmp_path, origin)
    path = active(client)
    submitted = client.post(path + "/submit", json=REQUEST).json()
    report = research.findings()["artifact"]
    entered, continue_intake = Event(), Event()

    class PausedEvidence(Evidence):
        def ingest(self, path, digest):
            entered.set()
            assert continue_intake.wait(5)
            return super().ingest(path, digest)

    intake = FieldworkService(tmp_path, lambda _: PausedEvidence(), ReplayAnalysis(), "mke-replay")
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(intake.submit_material, "新回函", pdf("round-05", "correspondence"), letter)
        try:
            assert entered.wait(5)
            old = client.get(path).json()
            assert old["revision"] == submitted["revision"] and not old["applicable"]
            response = client.post(path + "/assessment", json={
                "revision": submitted["revision"], "artifact_id": report["artifact_id"], "content_hash": report["content_hash"],
                "finding_ids": ["f1"], "decision": "keep", "note": "先保持走查安排。", "owner": "",
            })
            assert response.status_code == 409
            response = client.post(path + "/follow-up", json={
                "revision": submitted["revision"], "note": "先核实现场条件。", "owner": "验收负责人",
            })
            assert response.status_code == 409
        finally:
            continue_intake.set()
        assert pending.result()["confirmed"]["version"] == 3
