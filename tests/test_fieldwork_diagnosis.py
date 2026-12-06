import asyncio
from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient

from fieldwork.web import create_app


BASE = "/api/fieldwork/diagnosis/projects"
DEST = "approved.test / example-model"


class ScriptedRunner:
    destination = DEST

    def __init__(self):
        self.calls = []
        self.started = Event()
        self.release = Event()
        self.cancelled = Event()
        self.release.set()

    async def run(self, question, sources, human_draft, prior_proposal, *, read_source, calculate, check_access):
        self.calls.append((question, sources, human_draft, prior_proposal))
        self.started.set()
        try:
            await asyncio.to_thread(self.release.wait, 3)
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        check_access()
        notes = next(source for source in sources if source["kind"] == "text")
        table = next(source for source in sources if source["kind"] == "csv")
        passage = read_source(notes["id"], notes["anchors"][0])
        result = calculate(table["id"], "minutes", "mean")
        return {
            "recommendation": f"Test screening; measured mean {result['value']} min.",
            "rationale": passage["text"], "alternatives": "Regular shift review",
            "test": "Compare eight comparable cases over one shift.",
            "change_notes": f"Keep human draft: {human_draft or ''}",
            "citations": [
                {"material_id": passage["material_id"], "anchor": passage["anchor"]},
                {"material_id": result["material_id"], "anchor": result["anchor"]},
            ],
            "public_question": None,
        }


def ok(response):
    assert response.is_success, response.text
    return response.json()


def test_desk_preview_is_an_explicit_frontend_route(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<main>DRA frontend</main>", encoding="utf-8")

    with TestClient(create_app(tmp_path / "state", dist=dist), base_url="http://127.0.0.1") as client:
        for route in ("/", "/fieldwork", "/fieldwork/diagnosis", "/desk", "/desk/", "/desk?view=local"):
            response = client.get(route, follow_redirects=False)
            assert response.status_code == 200, route
            assert response.text == "<main>DRA frontend</main>"
        assert client.get("/desk/unknown").status_code == 404
        assert ok(client.get(BASE))["projects"] == []
        assert client.post("/api/desk/intake", json={"text": "demo only"}).status_code in {404, 405}


def project(client, title="Cedar dispatch"):
    return f"{BASE}/{ok(client.post(BASE, json={'title': title}))['id']}"


def intake(client, url, title, kind, content, replaces=None):
    return ok(client.post(f"{url}/materials", json={
        "title": title, "kind": kind, "content": content, "replaces": replaces,
    }))


def grant(client, url, identity, allowed=True):
    return ok(client.put(f"{url}/materials/{identity}/grant", json={
        "destination": DEST, "allowed": allowed,
    }))


def wait_run(client, url, identity):
    deadline = monotonic() + 4
    while monotonic() < deadline:
        run = next(row for row in ok(client.get(url))["runs"] if row["id"] == identity)
        if run["status"] != "running":
            return run
        sleep(.025)
    raise AssertionError("run did not reach a terminal status")


def test_project_draft_and_exact_numeric_source_survive_reopen(tmp_path):
    runner = ScriptedRunner()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url = project(client)
        other = project(client, "Pine dispatch")
        notes = intake(client, url, "Visit", "text", "Items wait before dispatch.\n\nOnly morning observed.")
        table = intake(client, url, "Samples", "csv", "case,minutes\nA,8\nB,12\nC,\n")
        intake(client, url, "Private aside", "text", "Never upload this text.")
        grant(client, url, notes["id"])
        grant(client, url, table["id"])
        draft = ok(client.get(url))["draft"]
        run_input = {"key": "check-1", "question": "What should we test?", "destination": DEST}
        run = ok(client.post(f"{url}/runs", json=run_input))
        assert wait_run(client, url, run["id"])["status"] == "ready"
        assert ok(client.post(f"{url}/runs", json=run_input))["id"] == run["id"]
        assert client.post(f"{url}/runs", json={**run_input, "question": "Different"}).status_code == 409
        assert len(runner.calls) == 1
        proposal = ok(client.get(url))["latest_proposal"]
        assert proposal["draft_revision"] == draft["revision"]
        assert proposal["draft_in_model_context"] is False
        assert "mean 10 min" in proposal["recommendation"]
        assert {row["title"] for row in proposal["omitted"] if "title" in row} == {"Visit", "Samples", "Private aside"}
        numeric = proposal["citations"][1]
        source = ok(client.get(f"{url}/materials/{table['id']}/source", params={"anchor": numeric["anchor"]}))
        assert (source["value"], source["sample_size"], source["total_rows"]) == ("10", 2, 3)
        assert [(row["row"], row["value"]) for row in source["rows"]] == [(2, "8"), (3, "12")]
        assert client.get(f"{other}/materials/{table['id']}/source", params={"anchor": numeric["anchor"]}).status_code == 404
        unrelated = ok(client.get(other))["draft"]
        assert client.put(f"{other}/draft", json={
            "revision": unrelated["revision"], "text": "Stale", "proposal_ids": [proposal["id"]],
        }).status_code == 404
        edited = ok(client.put(f"{url}/draft", json={
            "revision": draft["revision"], "text": "Prefer morning screening; no change to escalation.",
            "proposal_ids": [proposal["id"]],
        }))
        assert edited["proposal_basis"] == [{"id": proposal["id"], "citations": proposal["citations"]}]
        assert set(edited["source_material_ids"]) == {notes["id"], table["id"]}
        assert client.put(f"{url}/draft", json={"revision": draft["revision"], "text": "Stale"}).status_code == 409
        assert edited["revision"] != draft["revision"]
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        view = ok(client.get(url))
        assert view["draft"] == edited
        assert view["latest_proposal"]["id"] == proposal["id"]
        saved = ok(client.put(f"{url}/draft", json={"revision": edited["revision"], "text": "Human follow-up"}))
        assert saved["proposal_basis"] == edited["proposal_basis"]
        assert ok(client.get(f"{url}/drafts"))[0]["revision"] == edited["revision"]
        assert ok(client.get(f"{url}/drafts/{edited['revision']}")) == edited


def test_revocation_fences_running_candidate_and_reassessment_keeps_human_text(tmp_path):
    runner = ScriptedRunner()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url = project(client)
        note = intake(client, url, "Visit", "text", "Wait accumulates before dispatch.")
        table = intake(client, url, "Samples", "csv", "case,minutes\nA,8\nB,12\n")
        grant(client, url, note["id"])
        grant(client, url, table["id"])
        base = ok(client.get(url))["draft"]
        draft = ok(client.put(f"{url}/draft", json={"revision": base["revision"], "text": "Preserve my scope."}))
        ok(client.put(f"{url}/draft/grant", json={"revision": draft["revision"], "destination": DEST, "allowed": True}))
        runner.release.clear()
        attempt = {"key": "attempt", "question": "Choose a check", "destination": DEST}
        run = ok(client.post(f"{url}/runs", json=attempt))
        assert runner.started.wait(3)
        grant(client, url, note["id"], False)
        assert runner.cancelled.wait(1), "revocation must cancel the currently pending send"
        grant(client, url, note["id"])
        runner.release.set()
        assert wait_run(client, url, run["id"])["status"] == "cancelled"
        assert ok(client.get(url))["latest_proposal"] is None
        assert ok(client.get(f"{url}/materials/{note['id']}/source", params={"anchor": note["anchors"][0]}))["text"].startswith("Wait")
        first = ok(client.post(f"{url}/runs", json={**attempt, "key": "proposal-1"}))
        assert wait_run(client, url, first["id"])["status"] == "ready"
        second_table = intake(client, url, "Afternoon correction", "csv", "case,minutes\nA,5\nB,6\n", table["id"])
        grant(client, url, second_table["id"])
        second = ok(client.post(f"{url}/runs", json={**attempt, "key": "proposal-2"}))
        assert wait_run(client, url, second["id"])["status"] == "ready"
        view = ok(client.get(url))
        assert view["draft"]["text"] == "Preserve my scope."
        assert len(view["proposals"]) == 2
        assert view["latest_proposal"]["draft_revision"] == draft["revision"]
        assert view["latest_proposal"]["draft_in_model_context"] is True
        _, sources, human, prior = runner.calls[-1]
        assert human == "Preserve my scope." and prior
        assert {source["id"] for source in sources} == {note["id"], table["id"], second_table["id"]}
        assert next(source for source in sources if source["id"] == table["id"])["active"] is False


def test_loopback_cache_and_degraded_manual_draft(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        url = project(client)
        view = client.get(url)
        assert view.headers["cache-control"] == "no-store"
        assert view.json()["destination"] is None
        assert client.post(f"{url}/runs", json={"key": "attempt", "question": "Choose", "destination": DEST}).status_code == 503
        assert client.post(BASE, json={"title": "Cross-site"}, headers={"Origin": "https://example.com"}).status_code == 403
        draft = view.json()["draft"]
        assert ok(client.put(f"{url}/draft", json={"revision": draft["revision"], "text": "Local notes."}))["text"] == "Local notes."


def test_saved_grants_can_be_withdrawn_with_model_configuration_removed(tmp_path):
    runner = ScriptedRunner()
    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        url = project(client)
        notes = intake(client, url, "Transfer notes", "text", "The early shift marks every case.")
        grant(client, url, notes["id"])
        base = ok(client.get(url))["draft"]
        older = ok(client.put(f"{url}/draft", json={"revision": base["revision"], "text": "First note."}))
        ok(client.put(f"{url}/draft/grant", json={"revision": older["revision"], "destination": DEST, "allowed": True}))
        current = ok(client.put(f"{url}/draft", json={"revision": older["revision"], "text": "Refined note."}))
        ok(client.put(f"{url}/draft/grant", json={"revision": current["revision"], "destination": DEST, "allowed": True}))

    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        view = ok(client.get(url))
        assert view["materials"][0]["grant_destination"] == DEST
        assert view["draft"]["grant_destination"] == DEST and view["draft"]["historical_grants"]
        assert not view["materials"][0]["granted"] and not view["draft"]["granted"]
        ok(client.put(f"{url}/materials/{notes['id']}/grant", json={"destination": None, "allowed": False}))
        ok(client.put(f"{url}/draft/grant", json={"revision": current["revision"], "destination": None, "allowed": False}))

    with TestClient(create_app(tmp_path, diagnosis_runner=runner), base_url="http://127.0.0.1") as client:
        view = ok(client.get(url))
        assert view["materials"][0]["grant_destination"] is None and not view["materials"][0]["granted"]
        assert view["draft"]["grant_destination"] is None and not view["draft"]["historical_grants"]
        assert view["draft"]["text"] == "Refined note."
