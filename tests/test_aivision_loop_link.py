"""Local protocol tests with no Docker host or AIO data."""
from http.client import HTTPConnection
import json
import re
import socket
import subprocess
import time
from urllib.parse import parse_qsl, urlencode
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from scripts import aivision_loop_link as link
from scripts import aivision_loop as cli
from scripts.aivision_loop_grant import plan, health_plan

CID = "a"*64
HTML = b'<!doctype html><title>AI Vision</title><div id="root"></div>'


def health():
    now = int(time.time())
    return health_plan("9"*32, now, now + 100)["request"]


@pytest.fixture(autouse=True)
def local(monkeypatch):
    # Use a kernel-assigned port for tests, never an approved live endpoint.
    monkeypatch.setattr(link, "BIND", ("127.0.0.1", 0))
    monkeypatch.setattr(link.subprocess, "run", lambda *a, **kw: pytest.fail("Docker invoked"))


def post(server, path="/api/v1/auth/register", auth=True, method="POST"):
    conn = HTTPConnection(*server.server_address, timeout=3)
    headers = {link.HEADER: server.access} if auth else {}
    conn.request(method, path, body=b"{}" if method == "POST" else None, headers=headers)
    r = conn.getresponse()
    r.read()
    conn.close()
    return r.status


def test_health_one_root_only_no_credentials(monkeypatch):
    calls = []
    def exchange(cid, method, path, headers, body):
        calls.append((cid, method, path, headers, body))
        return 200, [("Content-Type","text/html; charset=utf-8")], HTML
    monkeypatch.setattr(link, "_exchange", exchange)
    monkeypatch.setattr(link.secrets, "token_hex", lambda *a: pytest.fail("generated credential"))
    with link.connection(health(), CID, lambda: True) as server:
        assert server.access is None
        assert post(server, auth=False) != 200
        result = link.health(server)
        assert result["web_status"] == 200 and result["ui_matched"]
        with pytest.raises(ValueError):
            link.health(server)
    assert len(calls) == 1 and calls[0] == (CID, "GET", "/", {}, b"")


@pytest.mark.parametrize("failure", ["timeout", "redirect", "wrong_page", "wrong_owner", "interrupt"])
def test_failure_closes_port_and_worker(failure, monkeypatch):
    def exchange(*args):
        if failure == "timeout":
            raise subprocess.TimeoutExpired("fixed", 10)
        if failure == "redirect":
            return 302, [], b""
        return 200, [("Content-Type", "text/html")], b"wrong"
    monkeypatch.setattr(link, "_exchange", exchange)
    with pytest.raises((ValueError, KeyboardInterrupt)):
        with link.connection(health(), CID, lambda: failure != "wrong_owner") as server:
            addr = server.server_address
            if failure == "interrupt":
                raise KeyboardInterrupt
            link.health(server)
    if failure != "wrong_owner":
        assert server.fileno() < 0 and not server.worker.is_alive()
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(addr)


def test_occupied_port_will_not_be_contacted(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setattr(link, "BIND", s.getsockname())
        with pytest.raises(OSError):
            with link.connection(health(), CID, lambda: True):
                pytest.fail()
        s.setblocking(False)
        with pytest.raises(BlockingIOError):
            s.accept()


def test_trials_only_forward_fixed_paths_for_current_owned_target(monkeypatch):
    calls = []
    def exchange(*args):
        calls.append(args)
        return 200, [("Content-Type", "application/json")], b"{}"
    monkeypatch.setattr(link, "_exchange", exchange)
    req = plan("duplicate", "privacy")["request"]
    owned = True
    with link.connection(req, CID, lambda: owned) as server:
        assert post(server, auth=False) != 200
        assert post(server, "/api/v1/auth/logout") != 200
        assert post(server, "http://example.invalid/path") != 200
        assert post(server, "/api/v1/auth/register?url=anything") != 200
        assert post(server) == 200
        owned = False
        assert post(server) != 200
    assert len(calls) == 1 and calls[0][0] == CID
    assert link.HEADER not in calls[0][3]


def test_fixed_child_command_does_not_include_requests(monkeypatch):
    def fake(cmd, **kwargs):
        assert cmd[3:9] == ["exec", "-i", CID, "/usr/local/bin/python3.11", "-IB", "-c"]
        assert "CANARY" not in str(cmd) and b"CANARY" in kwargs["input"]
        assert kwargs["timeout"] < 30 and kwargs["start_new_session"]
        return subprocess.CompletedProcess(cmd, 0, b'[200, []]\n{}')
    monkeypatch.setattr(link.subprocess, "run", fake)
    assert link._exchange(CID, "POST", "/api/v1/auth/login", {}, b"CANARY") == (200, [], b"{}")
    compile(link.CHILD, "test_child", "exec")


@pytest.mark.parametrize("case,verdict", [("duplicate", "bad"), ("progressing", "good")])
def test_exact_client_sequence_through_local_filter(case, verdict, monkeypatch):
    """Exercise all URLs, including the pinned helper's own wait_for_trace order."""
    from test_aivision_loop_job import SPACE, AGENT, TRACE, SPANS, SelectedTrace, loop, receipt
    state = SelectedTrace(verdict)
    seen = []
    base = "/api/v1/spaces/" + SPACE
    native = {"traceId": TRACE, "meta": {"expectedSpanCount": 3, "complete": True},
              "spans": [{"span_id": sid, "trace_id": TRACE} for sid in SPANS]}
    def answer(cid, method, url, headers, body):
        seen.append(url)
        assert link.HEADER not in headers
        path, _, query = url.partition("?")
        if path == base + "/signoz/trace/" + TRACE + "/detail":
            assert query == f"agent_product=langfuse&agent_uuid={AGENT}&detail=1"
            value = native
        elif path.startswith(base + "/diagnose/"):
            value = state.api(path.removeprefix("/api/v1"), params=dict(parse_qsl(query)),
                              body=json.loads(body) if body else None)
        else:
            value = {}
        return 200, [("Content-Type","application/json")], json.dumps({"code":0,"data":value}).encode()
    monkeypatch.setattr(link, "_exchange", answer)
    req = plan(case, "privacy")["request"]
    with link.connection(req, CID, lambda: True) as server:
        class Client:
            def api(self, path, *, params=None, body=None):
                url = "http://%s:%d/api/v1" % server.server_address + path
                if params:
                    url += "?" + urlencode(params)
                request = Request(url, data=json.dumps(body).encode() if body is not None else None,
                                  headers={link.HEADER: server.access})
                with build_opener(ProxyHandler({})).open(request, timeout=3) as response:
                    return json.load(response)["data"]
        def wait(client, space_id, demo):
            params = dict(agent_product=demo["agent_product"], agent_uuid=demo["agent_uuid"], detail="1")
            assert client.api(f"/spaces/{space_id}/signoz/trace/{TRACE}/detail", params=params) == native
        client = Client()
        assert cli._readback({"wait_for_trace": wait}, client, SPACE, AGENT, TRACE, 3) == native
        assert seen[0] == seen[1]
        assert loop.run(client, SPACE, AGENT, receipt(case=case))["verdict"] == verdict
        for path, body in (("/auth/csrf", None), ("/auth/register", {}), ("/auth/login", {}),
                           ("/auth/me", None), (f"/spaces/{SPACE}/agents", None),
                           (f"/spaces/{SPACE}/agents/create", {}), (f"/spaces/{SPACE}/space-keys", {})):
            assert client.api(path, body=body) == {}
        assert post(server, "/api/public/otel/v1/traces") == 200
        assert len(seen) == 15


@pytest.mark.parametrize("query", [
    "agent_product=langfuse&agent_uuid={agent}&detail=1",
    "agent_product=langfuse&agent_uuid={agent}&detail=0",
    "agent_product=langfuse&agent_uuid={agent}",
    "agent_uuid={agent}&detail=1",
    "agent_uuid={agent}&agent_product=langfuse&detail=1",
    "agent_product=langfuse&agent_uuid={agent}&detail=1&detail=1",
    "agent_product=other&agent_uuid={agent}&detail=1",
    "agent_product=langfuse&agent_uuid={agent}&detail=1&extra=1",
    "agent_product=langfuse&agent_uuid={agent}&agent_uuid={agent}&detail=1",
])
def test_native_readback_filter_is_closed(query):
    from test_aivision_loop_job import SPACE, AGENT, TRACE
    url = f"/api/v1/spaces/{SPACE}/signoz/trace/{TRACE}/detail?" + query.format(agent=AGENT)
    expected = query == "agent_product=langfuse&agent_uuid={agent}&detail=1"
    assert any(re.fullmatch(pattern, url) for pattern in link._PATHS["GET"]) == expected
