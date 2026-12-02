"""Recheck the dedicated Bitable immediately before the first write intent."""

import json
import sqlite3
from contextlib import closing
from uuid import UUID

import httpx
import pytest

from tests.integration.test_fieldwork_after_sales import (
    BASE, action_post, admit_case, analyze_pair, apply_review, browser,
)
from tests.unit.test_fieldwork_bitable import (
    FIELDS_PATH, HEALTH_FIELDS, RECORDS_PATH, SEARCH_PATH, adapter, ok, page, row, schema,
)


def _confirmed_project(root):
    client, _, _, letter, work_order, _ = admit_case(root)
    approved = apply_review(client, analyze_pair(client, letter, work_order), "accept")
    assert approved.status_code == 200
    confirmed = approved.json()["confirmed"]
    assert confirmed["case_review"]["demo_use"] == "customer"
    return confirmed


class RemoteTable:
    def __init__(self, root):
        self.database = root / "northstar" / "fieldwork.sqlite3"
        self.fields = schema()
        self.health_rows = [row(HEALTH_FIELDS)]
        self.calls = []
        self.created = None

    def intents(self):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute("SELECT client_token FROM walkthrough_action").fetchall()

    def respond(self, request):
        path = request.url.path
        self.calls.append(path)
        if path == FIELDS_PATH:
            assert self.intents() == []
            return page(self.fields)
        if path == SEARCH_PATH:
            action, = json.loads(request.content)["filter"]["conditions"][0]["value"]
            if action == "FW-HEALTH-V1":
                assert self.intents() == []
                return page(self.health_rows)
            return page([row(self.created)] if self.created and self.created["动作ID"] == action else [])
        assert path == RECORDS_PATH
        token = request.url.params["client_token"]
        assert UUID(token).version == 4
        assert self.intents() == [(token,)]
        assert self.created is None
        self.created = json.loads(request.content)["fields"]
        raise httpx.ReadTimeout("lost create receipt", request=request)


@pytest.mark.parametrize(
    ("change", "problem", "expected_calls"),
    [
        ("option_renamed", "field_mismatch", [FIELDS_PATH]),
        ("health_row_removed", "health_row_mismatch", [FIELDS_PATH, SEARCH_PATH]),
    ],
)
def test_first_authorization_rechecks_fields_and_known_row(tmp_path, change, problem, expected_calls):
    confirmed = _confirmed_project(tmp_path)
    table = RemoteTable(tmp_path)
    client = browser(tmp_path, None, adapter(table.respond))
    initial = action_post(client, "preflight").json()
    assert initial["preflight"]["ok"]
    preview_id = initial["preview"]["preview_id"]
    assert table.intents() == []
    if change == "option_renamed":
        table.fields[-1]["property"]["options"][0]["name"] = "准备阶段"
    else:
        table.health_rows = []

    failure = action_post(client, "authorize", preview_id=preview_id, authorized=True)
    assert failure.status_code == 409
    assert failure.json()["detail"]["code"] == problem
    assert table.calls == [FIELDS_PATH, SEARCH_PATH, *expected_calls]
    assert table.intents() == [] and table.created is None
    view = client.get(BASE + "/walkthrough").json()
    assert view["action"] is None and view["preflight"]["problem"] == problem
    assert client.get(BASE).json()["confirmed"] == confirmed


def test_unchanged_table_writes_once_and_restart_only_reconciles(tmp_path):
    _confirmed_project(tmp_path)
    table = RemoteTable(tmp_path)
    client = browser(tmp_path, None, adapter(table.respond))
    initial = action_post(client, "preflight").json()
    preview_id = initial["preview"]["preview_id"]
    created = action_post(client, "authorize", preview_id=preview_id, authorized=True)
    assert created.status_code == 200
    action = created.json()["action"]
    assert action["state"] == "unknown" and action["create_receipt"]["problem"] == "timeout"
    checked_calls = [FIELDS_PATH, SEARCH_PATH, FIELDS_PATH, SEARCH_PATH, RECORDS_PATH]
    assert table.calls == checked_calls

    table.fields[-1]["property"]["options"][0]["name"] = "准备阶段"
    fresh = browser(tmp_path, None, adapter(table.respond))
    duplicate = action_post(fresh, "authorize", preview_id=preview_id, authorized=True)
    assert duplicate.json()["action"] == action
    wrong_target = browser(tmp_path, None, adapter(table.respond, FIELDWORK_FEISHU_TABLE_ID="tblWrong"))
    refused = action_post(wrong_target, "authorize", preview_id=preview_id, authorized=True)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "target_changed"
    assert table.calls == checked_calls

    reconciled = action_post(fresh, "reconcile", action_id=action["action_id"])
    assert reconciled.json()["action"]["record_id"] == "recExample"
    assert table.calls == [*checked_calls, SEARCH_PATH]
    assert len(table.intents()) == 1
