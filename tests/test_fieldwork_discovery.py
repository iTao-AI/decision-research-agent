import asyncio
from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient
import pytest

from fieldwork.web import create_app


ROOT = "/api/fieldwork/diagnosis"
DESTINATION = "127.0.0.1 / acceptance-model"


def ok(response):
    assert response.is_success, response.text
    return response.json()


def intake(client, key="intake", notes="台面观察：复核完成后才可入库。", **options):
    return client.post(f"{ROOT}/intake", json={"key": key, "notes": notes, **options})


def urls(client, **options):
    project = ok(intake(client, **options))["project"]
    return f"{ROOT}/projects/{project['id']}", project["materials"][0]


def grant(client, url, material, allowed=True):
    return ok(client.put(f"{url}/materials/{material['id']}/grant",
                         json={"allowed": allowed, "destination": DESTINATION}))


def synthesize(client, url, revision=0, key="first", **options):
    return client.post(f"{url}/world-model/synthesize", json={
        "key": key, "revision": revision, "destination": DESTINATION, **options,
    })


def wait_for_run(client, url, run_id):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        view = ok(client.get(f"{url}/world-model"))
        state = next(run for run in view["runs"] if run["id"] == run_id)
        if state["status"] != "running":
            return view, state
        sleep(0.025)
    pytest.fail("Discovery did not reach a terminal state")


def sample_bundle(reference, *, follow_up=False):
    node = {"id": "intake", "order": 1, "title": "收件复核", "owner": None,
            "status": "verified", "citations": [reference]}
    gap = {"id": "exception", "order": 2, "title": "例外处理",
           "status": "verified" if follow_up else "fog",
           "unknowns": [] if follow_up else ["谁能决定等待审批的例外如何处理？"],
           "citations": [reference] if follow_up else []}
    return {
        "world_model": {
            "suggested_title": "物料收件复核", "summary": "先确认例外的处理责任。",
            "nodes": [node, gap], "entities": [],
            "edges": [{"from_node_id": "intake", "to_node_id": "exception", "label": "有例外时",
                       "status": "hypothesis"}],
            "hypotheses": [{"id": "handoff", "statement": "延迟或由例外职责不清造成。",
                            "target_node_ids": ["exception"],
                            "disconfirming_check": "抽查两个等待审批的时段是否已有具名接手人。"}],
        },
        "interview_kit": {"groups": [{
            "id": "shift-leads", "stakeholder_role": "复核班组负责人",
            "target_node_ids": ["exception"],
            "questions": [{"id": "owner", "text": "最近一次等待审批的例外由谁接手？",
                           "why_it_matters": "厘清是审批时长还是无主等待。", "citations": [reference]}],
        }]},
    }


class ScriptedDiscovery:
    destination = DESTINATION

    def __init__(self):
        self.calls = []
        self.pause = False
        self.entered = Event()
        self.cancelled = Event()
        self.output = lambda reference, update: sample_bundle(reference, follow_up=update)

    async def synthesize(self, question, sources, prior_candidate, *, read_source, calculate, check_access):
        self.calls.append((question, sources, prior_candidate))
        self.entered.set()
        if self.pause:
            try:
                await asyncio.sleep(20)
            except asyncio.CancelledError:
                self.cancelled.set()
                raise
        source = next(item for item in sources if item["kind"] == "text")
        selected = {"material_id": source["id"], "anchor": source["anchors"][0]}
        assert read_source(**selected)["text"]
        return self.output(selected, len(self.calls) > 1)


def test_cold_intake_is_atomic_idempotent_and_local(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        invalid = intake(client, materials=[{"title": "样本", "kind": "csv", "content": "a,b\n1"}])
        assert invalid.status_code == 422
        assert ok(client.get(f"{ROOT}/projects"))["projects"] == []
        records = [{"title": "样本", "kind": "csv", "content": "单号,分钟\n示例,7"}]
        first = ok(intake(client, notes="内部资料 · 需要询问入库负责人", materials=records))
        again = ok(intake(client, notes="内部资料 · 需要询问入库负责人", materials=records))
        assert first["project"]["id"] == again["project"]["id"]
        assert first["initial_world_model"] is None
        assert first["suggested_title"] == first["project"]["title"]
        assert "内部资料" not in first["project"]["title"]
        assert [row["kind"] for row in first["project"]["materials"]] == ["text", "csv"]
        assert all(row["granted"] is False for row in first["project"]["materials"])
        assert intake(client, notes="另一条记录", materials=records).status_code == 409
        url = f"{ROOT}/projects/{first['project']['id']}"
        assert ok(client.get(f"{url}/world-model")) == {
            "revision": 0, "confirmed": None, "candidate": None, "runs": [],
        }
        assert synthesize(client, url).status_code == 503


def test_candidates_and_manual_snapshots_follow_evidence_across_reopen(tmp_path):
    runner = ScriptedDiscovery()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url, first = urls(client)
        assert synthesize(client, url).status_code == 422
        grant(client, url, first)
        initial = ok(synthesize(client, url))
        view, run = wait_for_run(client, url, initial["id"])
        assert run["status"] == "ready"
        assert ok(synthesize(client, url))["id"] == initial["id"]
        assert len(runner.calls) == 1
        candidate = view["candidate"]
        assert candidate["read_log"] == [{"material_id": first["id"], "anchor": "p-1"}]
        assert candidate["world_model"]["nodes"][1]["status"] == "fog"
        assert candidate["interview_kit"]["groups"][0]["completed"] is False
        assert view["confirmed"] is None
        decision = {"revision": 0, "candidate_run_id": initial["id"],
                    "world_model": candidate["world_model"], "interview_kit": candidate["interview_kit"]}
        saved = ok(client.put(f"{url}/world-model", json=decision))
        assert saved["revision"] == 1
        conflict = client.put(f"{url}/world-model", json=decision)
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["latest_revision"] == 1

        new = ok(client.post(f"{url}/materials", json={
            "title": "访谈转写", "kind": "text", "content": "班组负责人确认例外由当班主管具名接手。"}))
        grant(client, url, new)
        follow_up = ok(synthesize(client, url, revision=1, key="second"))
        current, run = wait_for_run(client, url, follow_up["id"])
        assert run["status"] == "ready"
        assert runner.calls[1][2]["world_model"]["nodes"][1]["status"] == "fog"
        update = current["candidate"]
        assert update["diff"]["status_changes"] == [{"node_id": "exception", "from": "fog", "to": "verified"}]
        assert update["read_log"][0]["material_id"] == new["id"]
        assert current["confirmed"] == saved
        adopt = {"revision": 1, "candidate_run_id": follow_up["id"],
                 "world_model": update["world_model"], "interview_kit": update["interview_kit"]}
        assert ok(client.put(f"{url}/world-model", json=adopt))["revision"] == 2
        kit = update["interview_kit"]
        kit["groups"][0].update(completed=True, linked_transcript_material_id=new["id"])
        saved = ok(client.put(f"{url}/interview-kit", json={"revision": 2, "interview_kit": kit}))
        assert saved["revision"] == 3
        assert ok(client.get(f"{url}/interview-kit?revision=2"))["interview_kit"]["groups"][0]["completed"] is False
        project = ok(client.get(url))
        assert project["runs"] == [] and project["latest_proposal"] is None

    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as reopened:
        assert ok(reopened.get(f"{url}/world-model"))["confirmed"] == saved
        assert ok(reopened.get(f"{url}/world-model?revision=1"))["world_model"]["nodes"][1]["status"] == "fog"
        assert len(runner.calls) == 2


def test_unknown_or_unread_citations_and_invalid_links_cannot_become_candidates(tmp_path):
    runner = ScriptedDiscovery()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url, first = urls(client, notes="样本在排队。\n\n尚无负责人确认。")
        other_url, other = urls(client, key="other")
        grant(client, url, first)
        runner.output = lambda reference, update: sample_bundle({**reference, "anchor": "p-2"})
        initial = ok(synthesize(client, url))
        view, run = wait_for_run(client, url, initial["id"])
        assert run["status"] == "failed" and view["candidate"] is None
        assert ok(client.get(f"{other_url}/world-model"))["candidate"] is None
        bad = sample_bundle({"material_id": other["id"], "anchor": "p-1"})
        assert client.put(f"{url}/world-model", json={"revision": 0, **bad}).status_code == 404
        bad = sample_bundle({"material_id": first["id"], "anchor": "p-1"})
        bad["interview_kit"]["groups"][0]["target_node_ids"] = ["elsewhere"]
        assert client.put(f"{url}/world-model", json={"revision": 0, **bad}).status_code == 422
        assert ok(client.get(f"{url}/world-model"))["confirmed"] is None


def test_active_synthesis_shares_project_lock_and_is_fenced_by_revocation(tmp_path):
    runner = ScriptedDiscovery()
    runner.pause = True
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url, first = urls(client)
        grant(client, url, first)
        run = ok(synthesize(client, url))
        assert runner.entered.wait(3)
        competing = client.post(f"{url}/runs", json={
            "key": "diagnosis", "question": "先验证什么？", "destination": DESTINATION,
        })
        assert competing.status_code == 409
        grant(client, url, first, False)
        assert runner.cancelled.wait(3)
        view, final = wait_for_run(client, url, run["id"])
        assert (final["status"], final["error"]) == ("cancelled", "access_revoked")
        assert view["candidate"] is None


def test_candidate_adoption_fences_changed_inputs_and_unreviewed_human_edits(tmp_path):
    runner = ScriptedDiscovery()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url, first = urls(client)
        grant(client, url, first)
        run = ok(synthesize(client, url))
        view, _ = wait_for_run(client, url, run["id"])
        candidate = view["candidate"]
        candidate["world_model"]["nodes"][0]["title"] = "本项目的人工作业名称"
        candidate["interview_kit"]["groups"][0].update(completed=True, linked_transcript_material_id=first["id"])
        original = ok(client.put(f"{url}/world-model", json={
            "revision": 0, "candidate_run_id": run["id"],
            "world_model": candidate["world_model"], "interview_kit": candidate["interview_kit"],
        }))
        assert original["has_manual_edits"]

        follow = ok(synthesize(client, url, 1, "follow-up"))
        view, _ = wait_for_run(client, url, follow["id"])
        update = view["candidate"]
        submission = {"revision": 1, "candidate_run_id": follow["id"],
                      "world_model": update["world_model"], "interview_kit": update["interview_kit"]}
        conflict = client.put(f"{url}/world-model", json=submission)
        assert (conflict.status_code, conflict.json()["detail"]["code"]) == (409, "discovery_manual_review_required")
        assert ok(client.get(f"{url}/world-model"))["confirmed"] == original
        submission["world_model"]["nodes"][0]["title"] = original["world_model"]["nodes"][0]["title"]
        submission["interview_kit"] = original["interview_kit"]
        kept = ok(client.put(f"{url}/world-model", json={**submission, "reviewed_manual_edits": True}))
        assert kept["revision"] == 2 and kept["interview_kit"]["groups"][0]["completed"] is True

        later = ok(synthesize(client, url, 2, "later"))
        view, _ = wait_for_run(client, url, later["id"])
        update = view["candidate"]
        grant(client, url, first, False)
        response = client.put(f"{url}/world-model", json={
            "revision": 2, "candidate_run_id": later["id"], "reviewed_manual_edits": True,
            "world_model": update["world_model"], "interview_kit": update["interview_kit"],
        })
        assert (response.status_code, response.json()["detail"]["code"]) == (409, "discovery_candidate_stale")
        assert ok(client.get(f"{url}/world-model"))["confirmed"] == kept


def test_empty_generated_artifact_does_not_publish_a_candidate(tmp_path):
    runner = ScriptedDiscovery()

    def empty(reference, update):
        data = sample_bundle(reference, follow_up=update)
        data["world_model"].update(nodes=[], hypotheses=[], edges=[])
        data["interview_kit"]["groups"] = []
        return data

    runner.output = empty
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url, first = urls(client)
        grant(client, url, first)
        job = ok(synthesize(client, url))
        view, final = wait_for_run(client, url, job["id"])
        assert (final["status"], final["error"]) == ("failed", "invalid_discovery_bundle")
        assert view["candidate"] is None
