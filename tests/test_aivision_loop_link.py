"""Local protocol tests with no Docker host or AIO data."""
from http.client import HTTPConnection
import socket
import subprocess
import time

import pytest

from scripts import aivision_loop_link as link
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
