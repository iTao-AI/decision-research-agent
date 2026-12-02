"""Server-owned transport for the dedicated Fieldwork test table."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Mapping
from contextlib import nullcontext
from uuid import UUID

import httpx


IMMUTABLE_FIELDS = ("动作ID", "任务标题", "负责人角色", "确认版本", "用途")
RESULT_FIELDS = ("样本甲", "样本甲依据", "样本乙", "样本乙依据")
STATUS_FIELD = "任务状态"
INITIAL_STATUS = "待准备"
DONE_STATUS = "已完成"

_TEXT_FIELDS = (*IMMUTABLE_FIELDS, *RESULT_FIELDS)
_READ_FIELDS = (*_TEXT_FIELDS, STATUS_FIELD)
_STATUSES = {INITIAL_STATUS, DONE_STATUS}
_ACTION_FIELD, _TITLE_FIELD = IMMUTABLE_FIELDS[:2]
_HEALTH_ACTION = "FW-HEALTH-V1"
_HEALTH_TITLE = "Fieldwork 合成校验行"
_SETTING_PREFIX = "FIELDWORK_FEISHU_"
_TOKEN_URL = "https://accounts.feishu.cn/oauth/v3/token"
_API_ORIGIN = "https://open.feishu.cn"
_TIMEOUT = httpx.Timeout(connect=5.0, read=8.0, write=5.0, pool=5.0)
_MAX_RESPONSE_BYTES = 512 * 1024
_MAX_PAGES = 5
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")
_APP_SECRET = re.compile(r"[!-~]{1,256}")
_BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/=-]{1,16384}")
_AUTH_CODES = {20002, 20009, 20048, 99991661, 99991663, 99991664, 99991668}
_PERMISSION_CODES = {1254302, 1254304, 99991672}
_TARGET_CODES = {1254003, 1254004, 1254040, 1254041}
_FIELD_CODES = {1254009, 1254015, 1254024, 1254044, 1254045, 1254060, 1254062}


class BitableError(RuntimeError):
    """Safe category and correlated provider metadata for operator diagnostics."""

    def __init__(self, code: str, *, request_id: str = "", provider_code: int | None = None):
        super().__init__(code)
        self.code = code
        self.request_id = request_id
        self.provider_code = provider_code


class Bitable:
    kind = "feishu"

    def __init__(self, app_id: str, app_secret: str, base_token: str, table_id: str, *, transport=None):
        self._app_id = app_id
        self._app_secret = app_secret
        self._table_url = f"{_API_ORIGIN}/open-apis/bitable/v1/apps/{base_token}/tables/{table_id}"
        self.target_key = "feishu-" + _short_hash(f"{base_token}/{table_id}")
        self._transport = transport
        self._token_lock = threading.Lock()
        self._token = ""
        self._token_refresh_at = 0.0

    @classmethod
    def from_settings(cls, settings, *, transport=None) -> Bitable:
        values = []
        for name in ("APP_ID", "APP_SECRET", "BASE_TOKEN", "TABLE_ID"):
            key = _SETTING_PREFIX + name
            value = settings.get(key) if isinstance(settings, Mapping) else getattr(settings, key, None)
            if value is None or value == "":
                raise BitableError("configuration_missing")
            pattern = _APP_SECRET if name == "APP_SECRET" else _IDENTIFIER
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise BitableError("configuration_invalid")
            values.append(value)
        return cls(*values, transport=transport)

    def preflight(self) -> dict:
        fields, request_id = self._pages("GET", "fields")
        by_name = {}
        for field in fields:
            if not isinstance(field, dict) or not isinstance(field.get("field_name"), str):
                raise BitableError("response_invalid", request_id=request_id)
            name = field["field_name"]
            if name in _READ_FIELDS:
                if name in by_name:
                    raise BitableError("field_mismatch", request_id=request_id)
                by_name[name] = field

        if any(not _field_type(by_name.get(name), 1, "Text") for name in _TEXT_FIELDS):
            raise BitableError("field_mismatch", request_id=request_id)
        status = by_name.get(STATUS_FIELD)
        if not _field_type(status, 3, "SingleSelect") or not _has_status_options(status):
            raise BitableError("field_mismatch", request_id=request_id)

        result = self.search(_HEALTH_ACTION)
        records = result["records"]
        if len(records) != 1 or records[0]["fields"].get(_TITLE_FIELD) != _HEALTH_TITLE:
            raise BitableError("health_row_mismatch", request_id=result["request_id"])
        return {"ok": True, "target_key": self.target_key, "request_id": result["request_id"]}

    def create(self, client_token: str, fields: dict) -> dict:
        try:
            token = UUID(client_token)
        except (ValueError, AttributeError, TypeError):
            raise BitableError("invalid_client_token") from None
        if token.version != 4 or str(token) != client_token:
            raise BitableError("invalid_client_token")
        if (
            not isinstance(fields, dict)
            or set(fields) != {*IMMUTABLE_FIELDS, STATUS_FIELD}
            or any(not isinstance(value, str) or not value.strip() for value in fields.values())
            or not _IDENTIFIER.fullmatch(fields[_ACTION_FIELD])
            or fields[STATUS_FIELD] != INITIAL_STATUS
        ):
            raise BitableError("invalid_fields")

        data, request_id = self._api(
            "POST", "records", params={"client_token": client_token}, json={"fields": fields},
        )
        record = data.get("record")
        return {"record_id": _record_id(record, request_id), "request_id": request_id}

    def search(self, action_id: str) -> dict:
        if not isinstance(action_id, str) or not _IDENTIFIER.fullmatch(action_id):
            raise BitableError("invalid_action_id")
        items, request_id = self._pages("POST", "records/search", json={
            "field_names": list(_READ_FIELDS),
            "filter": {
                "conjunction": "and",
                "conditions": [{"field_name": _ACTION_FIELD, "operator": "is", "value": [action_id]}],
            },
            "automatic_fields": False,
        })
        records = [_normalize_row(item, action_id, request_id) for item in items]
        if len({row["record_id"] for row in records}) != len(records):
            raise BitableError("pagination_incomplete", request_id=request_id)
        return {"records": records, "request_id": request_id}

    def _pages(self, method: str, route: str, **kwargs) -> tuple[list, str]:
        params = {"page_size": 100}
        records = []
        cursors = set()
        total = None
        request_id = ""
        for _ in range(_MAX_PAGES):
            data, request_id = self._api(method, route, params=params, **kwargs)
            count, more, items = data.get("total"), data.get("has_more"), data.get("items")
            if type(count) is not int or count < 0 or type(more) is not bool:
                raise BitableError("response_invalid", request_id=request_id)
            if items is None and count == 0 and not more:
                items = []
            if not isinstance(items, list):
                raise BitableError("response_invalid", request_id=request_id)
            if total is not None and total != count:
                raise BitableError("pagination_incomplete", request_id=request_id)
            total = count
            records.extend(items)
            if not more:
                if len(records) != total:
                    raise BitableError("pagination_incomplete", request_id=request_id)
                return records, request_id
            cursor = data.get("page_token")
            if (
                not items or len(records) >= total
                or not isinstance(cursor, str) or not 0 < len(cursor) <= 1024 or cursor in cursors
            ):
                raise BitableError("pagination_incomplete", request_id=request_id)
            cursors.add(cursor)
            params["page_token"] = cursor
        raise BitableError("pagination_incomplete", request_id=request_id)

    def _api(self, method: str, route: str, **kwargs) -> tuple[dict, str]:
        token = self._access_token()
        try:
            payload, request_id = self._request(
                method, f"{self._table_url}/{route}", authorization=f"Bearer {token}", **kwargs,
            )
        except BitableError as exc:
            if exc.code == "authentication_failed":
                with self._token_lock:
                    if self._token == token:
                        self._token_refresh_at = 0.0
            raise
        data = payload.get("data")
        if not isinstance(data, dict):
            raise BitableError("response_invalid", request_id=request_id)
        return data, request_id

    def _access_token(self) -> str:
        with self._token_lock:
            now = time.monotonic()
            if now < self._token_refresh_at:
                return self._token
            payload, request_id = self._request("POST", _TOKEN_URL, data={
                "grant_type": "client_credentials",
                "client_id": self._app_id,
                "client_secret": self._app_secret,
            })
            token = payload.get("access_token")
            ttl = payload.get("expires_in")
            if (
                not isinstance(token, str) or not _BEARER_TOKEN.fullmatch(token)
                or type(ttl) is not int or not 0 < ttl <= 7200
                or payload.get("token_type") != "Bearer"
            ):
                raise BitableError("response_invalid", request_id=request_id)
            self._token = token
            self._token_refresh_at = now + ttl - min(30, ttl / 2)
            return token

    def _request(self, method: str, url: str, *, authorization: str = "", **kwargs) -> tuple[dict, str]:
        headers = {"accept": "application/json", "accept-encoding": "identity"}
        if authorization:
            headers["authorization"] = authorization
        if "json" in kwargs:
            headers["content-type"] = "application/json; charset=utf-8"
        request = httpx.Request(method, url, headers=headers, extensions={"timeout": _TIMEOUT.as_dict()}, **kwargs)

        # Use HTTPX's transport directly to keep cookies, redirects and Client URL logging out of this path.
        transport = (
            nullcontext(self._transport)
            if self._transport is not None
            else httpx.HTTPTransport(retries=0, trust_env=False)
        )
        request_id = ""
        try:
            with transport as sender:
                response = sender.handle_request(request)
                try:
                    response.request = request
                    upstream_id = response.headers.get("x-tt-logid") or response.headers.get("x-request-id")
                    request_id = _short_hash(upstream_id) if upstream_id else ""
                    status = response.status_code
                    if 300 <= status < 400:
                        raise BitableError("provider_error", request_id=request_id)
                    body = _read_response(response, request_id)
                finally:
                    response.close()
        except httpx.TimeoutException:
            raise BitableError("timeout", request_id=request_id) from None
        except httpx.RequestError:
            raise BitableError("transport_error", request_id=request_id) from None

        try:
            payload = json.loads(body, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            payload = None
        code = payload.get("code") if isinstance(payload, dict) else None
        if type(code) is not int:
            if 200 <= status < 300:
                raise BitableError("response_invalid", request_id=request_id)
            code = None
        if status != 200 or code != 0:
            raise BitableError(_error_code(status, code), request_id=request_id, provider_code=code)
        return payload, request_id


def _short_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _field_type(field: dict | None, expected: int, ui_type: str) -> bool:
    return (
        field is not None
        and type(field.get("type")) is int
        and field["type"] == expected
        and field.get("ui_type") == ui_type
    )


def _has_status_options(field: dict) -> bool:
    properties = field.get("property")
    options = properties.get("options") if isinstance(properties, dict) else None
    if not isinstance(options, list):
        return False
    names = {option["name"] for option in options if isinstance(option, dict) and isinstance(option.get("name"), str)}
    return _STATUSES <= names


def _record_id(record, request_id: str) -> str:
    value = record.get("record_id") if isinstance(record, dict) else None
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise BitableError("response_invalid", request_id=request_id)
    return value


def _normalize_row(record, action_id: str, request_id: str) -> dict:
    record_id = _record_id(record, request_id)
    fields = record.get("fields")
    if not isinstance(fields, dict):
        raise BitableError("response_invalid", request_id=request_id)
    normalized = {}
    for name in _READ_FIELDS:
        value = fields.get(name)
        if value is None:
            continue
        if name == STATUS_FIELD:
            if not isinstance(value, str) or value not in _STATUSES:
                raise BitableError("response_invalid", request_id=request_id)
        elif isinstance(value, list) and all(
            isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
            for part in value
        ):
            value = "".join(part["text"] for part in value)
        elif not isinstance(value, str):
            raise BitableError("response_invalid", request_id=request_id)
        normalized[name] = value
    if normalized.get(_ACTION_FIELD) != action_id:
        raise BitableError("response_invalid", request_id=request_id)
    return {"record_id": record_id, "fields": normalized}


def _read_response(response: httpx.Response, request_id: str) -> bytes:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise BitableError("response_invalid", request_id=request_id)
    body = bytearray()
    for chunk in response.iter_bytes():
        if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
            raise BitableError("response_too_large", request_id=request_id)
        body.extend(chunk)
    return bytes(body)


def _unique_object(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _error_code(status: int, code: int | None) -> str:
    if status == 401 or code in _AUTH_CODES:
        return "authentication_failed"
    if status == 403 or code in _PERMISSION_CODES:
        return "permission_denied"
    if code in _TARGET_CODES:
        return "target_invalid"
    if code in _FIELD_CODES:
        return "field_mismatch"
    return "provider_error"
