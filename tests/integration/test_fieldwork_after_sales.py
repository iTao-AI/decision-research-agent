"""Authority and recovery through the local Fieldwork API."""
import hashlib

from fastapi.testclient import TestClient

from fieldwork.service import FieldworkService
from fieldwork.web import create_app

BASE = "/api/fieldwork/projects/northstar"


class Evidence:
    def ingest(self, path, digest):
        return dict(source_id=digest, publication_id=digest, revision=1, producer_run_id=digest, total_pages=1)

    def select(self, material, query, consumer):
        text = "Fictional evidence for " + material["title"]
        return [{
            **{key: material[key] for key in ("title", "source_id", "publication_id", "revision", "producer_run_id")},
            "id": "ev_" + material["sha256"], "material_id": material["id"], "consumer_run_id": consumer,
            "text": text, "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "byte_start": 0, "byte_end": len(text.encode()), "page_start": 1, "page_end": 1,
        }]


def browser(root, analyzer, adapter=None):
    service = FieldworkService(root, lambda _: Evidence(), analyzer, "mke-replay")
    return TestClient(create_app(root, service=service, bitable=adapter), base_url="http://127.0.0.1:7195")


def test_paired_analysis_reads_both_materials_before_generation(tmp_path):
    calls = []
    def analysis(project, evidence):
        calls.append((project, evidence))
        raise ValueError("deliberate test stop after recording inputs")

    client = browser(tmp_path, analysis)
    ids = []
    for name in ("customer-letter", "work-order"):
        result = client.post(BASE + "/materials", params={"title": name}, content=b"%PDF-" + name.encode(),
                             headers={"Content-Type": "application/pdf"})
        assert result.status_code == 200, result.text
        ids.append(result.json()["materials"][0]["id"])
    bad = client.post(BASE + "/analysis", json={"material_id": ids[0], "work_order_id": ids[0]})
    assert bad.status_code == 422
    assert calls == []
    response = client.post(BASE + "/analysis", json={"material_id": ids[0], "work_order_id": ids[1]})
    assert response.status_code == 502
    project, evidence = calls[0]
    assert project["work_order"]["id"] == ids[1]
    assert project["prepared_samples"] == []
    assert [row["material_id"] for row in evidence[:2]] == ids
    assert len({row["consumer_run_id"] for row in evidence}) == 1
    assert client.get(BASE).json()["confirmed"]["version"] == 1


def test_external_defaults_to_disabled_without_creating_a_write_intent(tmp_path):
    client = browser(tmp_path, lambda *_: {})
    status = client.get(BASE + "/walkthrough")
    assert status.status_code == 200
    assert status.json()["connection"] == "disabled"
    result = client.post(BASE + "/walkthrough/authorize", json={"preview_id": "preview", "authorized": True})
    assert result.status_code == 409
    assert client.get(BASE + "/walkthrough").json()["action"] is None


def upload(client, title, body, replace=None):
    params = {"title": title}
    if replace:
        params["replace"] = replace
    result = client.post(BASE + "/materials", params=params, content=body, headers={"Content-Type": "application/pdf"})
    assert result.status_code == 200, result.text
    return result.json()["materials"][0]["id"]


def action_post(client, operation, **data):
    return client.post(BASE + "/walkthrough/" + operation, json=data)


def admit_case(root, case="round-02"):
    import json
    from pathlib import Path

    from fieldwork.analysis import ReplayAnalysis
    from fieldwork.bitable_sandbox import SandboxBitable

    facts = json.loads((Path(__file__).resolve().parents[2] / "examples/fieldwork/after-sales/development.json").read_bytes())
    revoked = facts["round-05"]["correspondence"]
    facts["withdrawal-pending"] = {"correspondence": {**revoked, "fields": {**revoked["fields"], "demo_use": "pending"}}}
    previous = facts["round-02"]["correspondence"]
    facts["reformatted"] = {"correspondence": {**previous, "body": [*previous["body"], "存档格式调整。"]}}

    def pdf(round_name, role):
        return f"%PDF-\n{round_name}/{role}".encode()

    sources = {}
    for round_name, documents in facts.items():
        for role, record in documents.items():
            rows = [f"[FW:{key}={value}]" for key, value in record["fields"].items()]
            sources[hashlib.sha256(pdf(round_name, role)).hexdigest()] = "\n".join(record["body"] + rows)

    class PairedEvidence(Evidence):
        def select(self, material, query, consumer):
            row, = super().select(material, query, consumer)
            source = sources[material["sha256"]]
            row.update(text=source, sha256=hashlib.sha256(source.encode()).hexdigest(), byte_end=len(source.encode()))
            return [row]

    class ObservedTable(SandboxBitable):
        def __init__(self, root):
            super().__init__(root, drop_create_receipt=True)
            self.created = []
            self.search_override = None

        def create(self, token, fields):
            from uuid import UUID
            assert UUID(token).version == 4
            with service.store.connect() as db:
                intent = db.execute("SELECT * FROM walkthrough_action").fetchone()
                assert intent["client_token"] == token and intent["record_id"] is None
            self.created.append(fields)
            return super().create(token, fields)

        def search(self, action_id):
            if action_id != "FW-HEALTH-V1" and self.search_override is not None:
                if isinstance(self.search_override, Exception):
                    raise self.search_override
                return {"request_id": "test-search", "records": self.search_override}
            return super().search(action_id)

    table = ObservedTable(root)
    service = FieldworkService(root, lambda _: PairedEvidence(), ReplayAnalysis(), "mke-replay")

    def open_client(adapter=table, analyzer=None):
        current = FieldworkService(root, lambda _: PairedEvidence(), analyzer or ReplayAnalysis(), "mke-replay")
        return TestClient(create_app(root, service=current, bitable=adapter), base_url="http://127.0.0.1:7195")

    client = open_client()
    letter = upload(client, "客户回函", pdf(case, "correspondence"))
    order = upload(client, "售后工单", pdf(case, "work-order"))
    return client, open_client, table, letter, order, pdf


def analyze_pair(client, letter, order):
    response = client.post(BASE + "/analysis", json={"material_id": letter, "work_order_id": order})
    assert response.status_code == 200, response.text
    return response.json()["proposal"]


def apply_review(client, proposal, decision, feedback=""):
    return client.post(BASE + "/review", json={"proposal_id": proposal["id"], "decision": decision, "feedback": feedback})


def test_adopted_local_preview_needs_no_external_target_and_stales_on_new_material(tmp_path):
    _, open_client, table, letter, order, pdf = admit_case(tmp_path)
    client = open_client(None)
    candidate = analyze_pair(client, letter, order)
    assert client.get(BASE + "/walkthrough").json()["local_preview"] is None
    assert apply_review(client, candidate, "accept").status_code == 200
    view = client.get(BASE + "/walkthrough").json()
    assert view["connection"] == "disabled" and view["preview"] is view["action"] is None
    assert view["local_preview"]["samples"] == candidate["case_review"]["samples"]
    original = client.get(BASE + "/exports/2.json").content
    upload(client, "范围更新", pdf("round-05", "correspondence"), replace=letter)
    assert client.get(BASE + "/walkthrough").json()["local_preview"] is None
    assert client.get(BASE + "/exports/2.json").content == original
    history = client.get(BASE + "/proposals/" + candidate["id"]).json()
    assert history["case_review"]["demo_scope"] == candidate["case_review"]["demo_scope"]
    assert table.created == []


def test_correcting_an_incomplete_candidate_for_the_same_documents_recovers_an_applicable_preview(tmp_path):
    from fieldwork.analysis import ReplayAnalysis

    def incomplete(project, evidence):
        draft = ReplayAnalysis()(project, evidence)
        draft["case_review"].update(demo_scope="")
        return draft

    client, open_client, _, letter, order, _ = admit_case(tmp_path)
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    assert client.get(BASE + "/walkthrough").json()["local_preview"]
    pending = open_client(None, incomplete)
    assert apply_review(pending, analyze_pair(pending, letter, order), "accept").status_code == 200
    assert client.get(BASE + "/walkthrough").json()["local_preview"] is None
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    assert client.get(BASE + "/walkthrough").json()["local_preview"]


def test_one_durable_intent_independent_readback_and_second_analysis(tmp_path):
    import concurrent.futures
    from fieldwork.bitable import BitableError

    client, reopen, table, letter, order, pdf = admit_case(tmp_path)
    pending = analyze_pair(client, letter, order)
    assert pending["case_review"]["determination"] == "closable"
    assert client.get(BASE + "/walkthrough").json()["preview"] is None
    assert apply_review(client, pending, "return", "核对回函的授权范围").json()["confirmed"]["version"] == 1
    approved = apply_review(client, analyze_pair(client, letter, order), "accept").json()["confirmed"]
    assert approved["version"] == 2
    original = client.get(BASE + "/exports/2.json").content
    preview = client.get(BASE + "/walkthrough").json()["preview"]
    assert preview["fields"]["用途"].startswith("模拟客户")
    assert action_post(client, "authorize", preview_id=preview["preview_id"], authorized=False).status_code == 422
    assert action_post(client, "authorize", preview_id=preview["preview_id"], authorized=True).status_code == 409
    assert action_post(client, "preflight").json()["preflight"]["ok"]
    assert client.get(BASE + "/walkthrough").json()["action"] is None

    def send():
        return action_post(client, "authorize", preview_id=preview["preview_id"], authorized=True)

    with concurrent.futures.ThreadPoolExecutor(2) as executor:
        first, second = [job.result() for job in [executor.submit(send), executor.submit(send)]]
    assert first.status_code == second.status_code == 200
    action = first.json()["action"]
    assert action == second.json()["action"]
    assert action["state"] == "unknown" and action["create_receipt"]["problem"] == "timeout"
    assert "client_token" not in action and len(table.created) == 1
    action_id = action["action_id"]

    client = reopen()
    assert action_post(client, "authorize", preview_id=preview["preview_id"], authorized=True).json()["action"] == action
    table.search_override = []
    assert action_post(client, "reconcile", action_id=action_id).json()["action"]["search_receipt"]["problem"] == "not_found"
    table.search_override = [{"record_id": "one"}, {"record_id": "two"}]
    assert action_post(client, "reconcile", action_id=action_id).json()["action"]["search_receipt"]["problem"] == "multiple_records"
    table.search_override = BitableError("permission_denied", provider_code=1254302)
    assert action_post(client, "reconcile", action_id=action_id).json()["action"]["search_receipt"]["problem"] == "permission_denied"
    table.search_override = [{"record_id": "wrong", "fields": {}}]
    assert action_post(client, "reconcile", action_id=action_id).json()["action"]["search_receipt"]["problem"] == "record_mismatch"
    table.search_override = None
    matched = action_post(client, "reconcile", action_id=action_id).json()["action"]
    assert matched["state"] == "matched" and matched["record_id"] is not None
    assert client.post(BASE + "/progress", json={"sample_prepared": True}).status_code == 409

    assert table.complete(action_id, "YB-41", "GC-57", "YB-57", "GC-41")
    wrong = action_post(client, "reconcile", action_id=action_id).json()["action"]
    assert wrong["search_receipt"]["problem"] == "sample_mismatch" and wrong["readback_digest"] is None
    assert not wrong["progress_confirmed"]
    assert table.complete(action_id, "YB-41", "GC-41", "YB-57", "GC-57")
    done = action_post(client, "reconcile", action_id=action_id).json()["action"]
    assert done["state"] == "completed" and not done["progress_confirmed"]
    assert analyze_pair(client, letter, order)["items"][0]["action"] != "与售后主管走查两份脱敏样本"
    assert action_post(client, "confirm", action_id=action_id, readback_digest=done["readback_digest"], verified=False).status_code == 422
    confirm = action_post(client, "confirm", action_id=action_id, readback_digest=done["readback_digest"], verified=True)
    assert confirm.status_code == 200 and confirm.json()["action"]["progress_confirmed"]
    assert action_post(client, "confirm", action_id=action_id, readback_digest=done["readback_digest"], verified=True).status_code == 200

    client = reopen()
    again = analyze_pair(client, letter, order)
    items = {item["area"]: item for item in again["items"]}
    assert "走查两份脱敏样本" in items["demo"]["action"]
    assert items["live_access"]["state"] == "waiting"
    assert items["interview"]["state"] == "proceed"
    assert apply_review(client, again, "accept").json()["confirmed"]["version"] == 3
    assert client.get(BASE + "/exports/2.json").content == original
    latest = upload(client, "客户回函", pdf("round-05", "correspondence"), replace=letter)
    stale = client.get(BASE + "/walkthrough").json()
    assert stale["preview"] is None and not stale["action"]["applicable"]
    assert action_post(client, "reconcile", action_id=action_id).json()["action"]["record_id"] == matched["record_id"]
    revised = analyze_pair(client, latest, order)
    assert revised["case_review"]["demo_use"] == "internal"
    assert "走查两份脱敏样本" not in revised["items"][0]["action"]
    assert len(table.created) == 1


def test_waiting_and_internal_permission_never_offer_external_preview(tmp_path):
    for case in ("round-01", "round-03"):
        client, _, table, letter, order, _ = admit_case(tmp_path / case, case)
        assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
        assert action_post(client, "preflight").json()["preflight"]["ok"]
        assert client.get(BASE + "/walkthrough").json()["preview"] is None
        assert action_post(client, "authorize", preview_id="forced", authorized=True).status_code == 409
        assert table.created == []


def test_newer_unreviewed_restriction_cannot_be_bypassed_by_reselecting_original(tmp_path):
    client, _, table, letter, order, pdf = admit_case(tmp_path)
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    preview = action_post(client, "preflight").json()["preview"]
    restriction = upload(client, "最新对客范围", pdf("round-05", "correspondence"))
    for prior in (letter, upload(client, "旧件副本", pdf("round-02", "correspondence"))):
        assert apply_review(client, analyze_pair(client, prior, order), "accept").status_code == 200
        assert client.get(BASE + "/walkthrough").json()["preview"] is None
        assert action_post(client, "authorize", preview_id=preview["preview_id"], authorized=True).status_code == 409
    assert apply_review(client, analyze_pair(client, restriction, order), "accept").status_code == 200
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    assert client.get(BASE + "/walkthrough").json()["preview"] is None
    assert table.created == []


def test_republished_old_scope_cannot_override_reviewed_pending_restriction(tmp_path):
    client, _, table, letter, order, pdf = admit_case(tmp_path)
    assert apply_review(client, analyze_pair(client, letter, order), "accept").status_code == 200
    restriction = upload(client, "对客事项需重新审批", pdf("withdrawal-pending", "correspondence"))
    restricted = apply_review(client, analyze_pair(client, restriction, order), "accept").json()["confirmed"]
    assert restricted["case_review"]["demo_use"] == "pending"
    reformatted = upload(client, "档案重排版", pdf("reformatted", "correspondence"))
    assert apply_review(client, analyze_pair(client, reformatted, order), "accept").status_code == 200
    assert action_post(client, "preflight").json()["preview"] is None
    assert table.created == []
