import json
import logging
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from fieldwork.bitable import Bitable, BitableError


SETTINGS = {
    "FIELDWORK_FEISHU_APP_ID": "cli_mockApp",
    "FIELDWORK_FEISHU_APP_SECRET": "mockSecret",
    "FIELDWORK_FEISHU_BASE_TOKEN": "mockBase",
    "FIELDWORK_FEISHU_TABLE_ID": "tblMockTable",
}
TOKEN_PATH = "/oauth/v3/token"
TABLE_PATH = "/open-apis/bitable/v1/apps/mockBase/tables/tblMockTable"
FIELDS_PATH = TABLE_PATH + "/fields"
RECORDS_PATH = TABLE_PATH + "/records"
SEARCH_PATH = RECORDS_PATH + "/search"
CLIENT_TOKEN = "5c89135c-4ac4-40ca-9764-0d02e069eb2b"
HEALTH_FIELDS = {"动作ID": "FW-HEALTH-V1", "任务标题": "Fieldwork 合成校验行"}
TASK_FIELDS = {
    "动作ID": "task-12",
    "任务标题": "准备两份样本",
    "负责人角色": "现场工程师",
    "确认版本": "V2",
    "用途": "客户走查",
    "任务状态": "待准备",
}
TEXT_FIELDS = (
    "动作ID", "任务标题", "负责人角色", "确认版本", "用途",
    "样本甲", "样本甲依据", "样本乙", "样本乙依据",
)
READ_FIELDS = (*TEXT_FIELDS, "任务状态")


def ok(data):
    return httpx.Response(200, json={"code": 0, "data": data}, headers={"x-tt-logid": "mock-log-1"})


def page(items, *, total=None, next_page=None):
    return ok({
        "items": items,
        "total": len(items) if total is None else total,
        "has_more": next_page is not None,
        "page_token": next_page,
    })


def schema():
    return [
        *({"field_name": name, "type": 1, "ui_type": "Text"} for name in TEXT_FIELDS),
        {
            "field_name": "任务状态",
            "type": 3,
            "ui_type": "SingleSelect",
            "property": {"options": [{"name": "待准备"}, {"name": "已完成"}]},
        },
    ]


def row(fields, record_id="recExample"):
    return {"record_id": record_id, "fields": fields}


def adapter(respond, *, seen=None, **overrides):
    def handle(request):
        if seen is not None:
            seen.append((request.method, request.url.path))
        assert request.url.scheme == "https"
        assert request.headers["accept-encoding"] == "identity"
        assert "cookie" not in request.headers
        assert request.extensions["timeout"] == {
            "connect": 5.0, "read": 8.0, "write": 5.0, "pool": 5.0,
        }
        if request.url.path == TOKEN_PATH:
            assert request.url.host == "accounts.feishu.cn"
            assert request.method == "POST"
            assert "authorization" not in request.headers
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            assert parse_qs(request.content.decode()) == {
                "grant_type": ["client_credentials"],
                "client_id": ["cli_mockApp"],
                "client_secret": ["mockSecret"],
            }
            return httpx.Response(
                200,
                json={"code": 0, "access_token": "mockTenantToken", "expires_in": 7200, "token_type": "Bearer"},
                headers={"Set-Cookie": "mockAuthCookie=1; Domain=.feishu.cn"},
            )
        assert request.url.host == "open.feishu.cn"
        assert request.headers["authorization"] == "Bearer mockTenantToken"
        if request.method == "POST":
            assert request.headers["content-type"] == "application/json; charset=utf-8"
        return respond(request)

    return Bitable.from_settings(
        SimpleNamespace(**(SETTINGS | overrides)), transport=httpx.MockTransport(handle),
    )


@pytest.mark.parametrize(
    ("setting", "value", "code"),
    [
        ("FIELDWORK_FEISHU_APP_SECRET", "", "configuration_missing"),
        ("FIELDWORK_FEISHU_BASE_TOKEN", "../auth", "configuration_invalid"),
        ("FIELDWORK_FEISHU_TABLE_ID", "https://feishu.cn/table", "configuration_invalid"),
    ],
)
def test_configuration_rejects_missing_credentials_and_url_like_target(setting, value, code):
    with pytest.raises(BitableError) as error:
        adapter(None, **{setting: value})
    assert error.value.code == code
    assert value == "" or value not in str(error.value)


def test_target_fingerprint_identifies_table_without_exposing_raw_configuration():
    first = adapter(None)
    assert first.kind == "feishu"
    assert first.target_key == adapter(None, FIELDWORK_FEISHU_APP_SECRET="changed").target_key
    assert first.target_key != adapter(None, FIELDWORK_FEISHU_TABLE_ID="tblDifferent").target_key
    assert "mockBase" not in first.target_key and "tblMockTable" not in first.target_key


def test_preflight_checks_fixed_schema_and_known_row_through_read_only_calls():
    calls = []

    def respond(request):
        if request.url.path == FIELDS_PATH:
            return page(schema())
        assert request.url.path == SEARCH_PATH
        assert json.loads(request.content)["filter"] == {
            "conjunction": "and",
            "conditions": [{"field_name": "动作ID", "operator": "is", "value": ["FW-HEALTH-V1"]}],
        }
        return page([row(HEALTH_FIELDS)])

    instance = adapter(respond, seen=calls)
    receipt = instance.preflight()
    assert receipt == {"ok": True, "target_key": instance.target_key, "request_id": receipt["request_id"]}
    assert receipt["request_id"] and receipt["request_id"] != "mock-log-1"
    assert calls == [("POST", TOKEN_PATH), ("GET", FIELDS_PATH), ("POST", SEARCH_PATH)]


@pytest.mark.parametrize(
    "broken_schema",
    ["missing", "wrong-type", "barcode", "wrong-options", "duplicate"],
)
def test_preflight_rejects_incompatible_field_before_querying_health_row(broken_schema):
    fields = schema()
    if broken_schema == "missing":
        fields.pop(0)
    elif broken_schema == "wrong-type":
        fields[0]["type"] = 2
    elif broken_schema == "barcode":
        fields[0]["ui_type"] = "Barcode"
    elif broken_schema == "wrong-options":
        fields[-1]["property"]["options"].pop()
    else:
        fields.append(fields[0])

    def respond(request):
        assert request.url.path == FIELDS_PATH
        return page(fields)

    with pytest.raises(BitableError) as error:
        adapter(respond).preflight()
    assert error.value.code == "field_mismatch"


@pytest.mark.parametrize("health_rows", [[], [row({"动作ID": "FW-HEALTH-V1"})], [row(HEALTH_FIELDS), row(HEALTH_FIELDS, "recOther")]])
def test_preflight_requires_unique_known_health_row(health_rows):
    def respond(request):
        if request.url.path == FIELDS_PATH:
            return page(schema())
        return page(health_rows)

    with pytest.raises(BitableError) as error:
        adapter(respond).preflight()
    assert error.value.code == "health_row_mismatch"


def test_create_uses_supplied_uuidv4_and_drops_unneeded_provider_fields(caplog):
    def respond(request):
        assert request.method == "POST"
        assert request.url.path == RECORDS_PATH
        assert dict(request.url.params) == {"client_token": CLIENT_TOKEN}
        assert json.loads(request.content) == {"fields": TASK_FIELDS}
        return ok({"record": row(TASK_FIELDS) | {"created_by": {"email": "hidden"}}})

    with caplog.at_level(logging.INFO, logger="httpx"):
        receipt = adapter(respond).create(CLIENT_TOKEN, TASK_FIELDS)
    assert receipt == {"record_id": "recExample", "request_id": receipt["request_id"]}
    assert receipt["request_id"] != "mock-log-1"
    assert CLIENT_TOKEN not in caplog.text and "mockBase" not in caplog.text


@pytest.mark.parametrize(
    ("token", "changes", "code"),
    [
        ("00000000-0000-0000-0000-000000000000", {}, "invalid_client_token"),
        (CLIENT_TOKEN, {"样本甲": "untested"}, "invalid_fields"),
        (CLIENT_TOKEN, {"任务状态": "已完成"}, "invalid_fields"),
        (CLIENT_TOKEN, {"负责人角色": [{"id": "ou_mock"}]}, "invalid_fields"),
    ],
)
def test_create_rejects_unapproved_payload_before_any_request(token, changes, code):
    seen = []
    with pytest.raises(BitableError) as error:
        adapter(None, seen=seen).create(token, TASK_FIELDS | changes)
    assert error.value.code == code
    assert seen == []


def test_search_queries_exact_action_and_flattens_only_selected_text_fields():
    def respond(request):
        assert request.method == "POST"
        assert request.url.path == SEARCH_PATH
        assert json.loads(request.content) == {
            "field_names": list(READ_FIELDS),
            "filter": {
                "conjunction": "and",
                "conditions": [{"field_name": "动作ID", "operator": "is", "value": ["task-12"]}],
            },
            "automatic_fields": False,
        }
        return page([
            row({
                "动作ID": [{"type": "text", "text": "task-"}, {"type": "text", "text": "12"}],
                "样本甲": "样本甲-01",
                "样本甲依据": [{"type": "text", "text": "A｜"}, {"type": "text", "text": "第2页"}],
                "任务状态": "已完成",
                "private-extra": {"token": "raw provider value"},
            }) | {"created_by": {"email": "hidden"}},
        ])

    receipt = adapter(respond).search("task-12")
    assert receipt["records"] == [
        row({"动作ID": "task-12", "样本甲": "样本甲-01", "样本甲依据": "A｜第2页", "任务状态": "已完成"}),
    ]
    assert set(receipt) == {"records", "request_id"}


def test_search_keeps_zero_and_multiple_results_and_reads_later_pages():
    seen = []

    def respond(request):
        cursor = request.url.params.get("page_token")
        condition = json.loads(request.content)["filter"]["conditions"][0]["value"]
        if condition == ["task-empty"]:
            return page([])
        if cursor is None:
            return page([row({"动作ID": "task-12"})], total=2, next_page="next==")
        assert cursor == "next=="
        return page([row({"动作ID": "task-12"}, "recOther")], total=2)

    instance = adapter(respond, seen=seen)
    assert instance.search("task-empty")["records"] == []
    assert [item["record_id"] for item in instance.search("task-12")["records"]] == ["recExample", "recOther"]
    assert seen == [("POST", TOKEN_PATH), ("POST", SEARCH_PATH), ("POST", SEARCH_PATH), ("POST", SEARCH_PATH)]


@pytest.mark.parametrize(
    "body",
    [
        {"items": [], "has_more": True, "total": 1},
        {"items": [], "has_more": False, "total": 1},
        {"items": [row({"动作ID": "task-12"})], "has_more": True, "total": 2, "page_token": "repeat"},
    ],
)
def test_search_rejects_incomplete_or_repeating_pages(body):
    with pytest.raises(BitableError) as error:
        adapter(lambda _: ok(body)).search("task-12")
    assert error.value.code == "pagination_incomplete"


@pytest.mark.parametrize(
    "fields",
    [
        {"动作ID": "task-other"},
        {"动作ID": "task-12", "负责人角色": [{"type": "mention", "text": "@姓名", "token": "ou_mock"}]},
        {"动作ID": "task-12", "任务状态": ["已完成"]},
    ],
)
def test_search_rejects_mismatching_action_and_wrong_known_field_shapes(fields):
    with pytest.raises(BitableError) as error:
        adapter(lambda _: page([row(fields)])).search("task-12")
    assert error.value.code == "response_invalid"


@pytest.mark.parametrize(
    ("status", "provider_code", "code"),
    [(200, 1254302, "permission_denied"), (403, 99991672, "permission_denied"),
     (200, 1254045, "field_mismatch"), (200, 1254041, "target_invalid"),
     (200, 1255006, "provider_error"), (400, 0, "provider_error"),
     (200, False, "response_invalid"), (200, "0", "response_invalid")],
)
def test_provider_http_and_business_code_both_required_for_success(status, provider_code, code):
    def respond(_):
        return httpx.Response(
            status, json={"code": provider_code, "msg": "private-echo", "data": {"record": row({})}},
            headers={"x-tt-logid": "private-log-id"},
        )

    with pytest.raises(BitableError) as error:
        adapter(respond).create(CLIENT_TOKEN, TASK_FIELDS)
    assert error.value.code == code
    assert error.value.provider_code == (provider_code if type(provider_code) is int else None)
    assert error.value.request_id and error.value.request_id != "private-log-id"
    assert "private-echo" not in str(error.value)


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(307, headers={"Location": "https://redirect.invalid/"}), "provider_error"),
        (httpx.Response(200, content=b"x" * 600_000), "response_too_large"),
        (httpx.Response(200, json={"code": 0}), "response_invalid"),
        (httpx.Response(200, content=b'{"code":123,"code":0}'), "response_invalid"),
        (httpx.Response(200, stream=httpx.ByteStream(b"garbage"), headers={"Content-Encoding": "gzip"}),
         "response_invalid"),
    ],
)
def test_create_does_not_follow_redirect_or_retry_or_accept_bad_response(response, code):
    seen = []
    with pytest.raises(BitableError) as error:
        adapter(lambda _: response, seen=seen).create(CLIENT_TOKEN, TASK_FIELDS)
    assert error.value.code == code
    assert seen == [("POST", TOKEN_PATH), ("POST", RECORDS_PATH)]


def test_create_keeps_timeout_unknown_and_does_not_retry_or_expose_request_url(caplog):
    seen = []

    def respond(request):
        raise httpx.ReadTimeout("private body", request=request)

    with pytest.raises(BitableError) as error:
        adapter(respond, seen=seen).create(CLIENT_TOKEN, TASK_FIELDS)
    assert error.value.code == "timeout"
    assert CLIENT_TOKEN not in str(error.value) + caplog.text
    assert error.value.__suppress_context__
    assert seen == [("POST", TOKEN_PATH), ("POST", RECORDS_PATH)]
