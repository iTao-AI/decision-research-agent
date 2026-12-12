"""One process, one owned AIO, no Docker port publication or network change."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time

from scripts.aivision_privacy_job import require

BIND = ("127.0.0.1", 25174)
HEADER = "X-DRA-Contrast"
_ID = r"(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
_SPACE = "/api/v1/spaces/" + _ID
_AGENT = r"\?agent_uuid=" + _ID
_PATHS = {
    "GET": (
        "/api/v1/auth/(?:csrf|me)", _SPACE + "/agents",
        # Pinned v0.6.1 sample_trace.wait_for_trace emits product first.
        _SPACE + r"/signoz/trace/[0-9a-f]{32}/detail\?agent_product=langfuse&agent_uuid=" + _ID + "&detail=1",
        _SPACE + "/diagnose/(?:runs/options|tasks/[0-9a-f]{32}|records/r-[0-9a-f]{16})" + _AGENT,
        _SPACE + "/diagnose/records" + _AGENT + "&job_uuid=[0-9a-f]{32}&task_uuid=[0-9a-f]{32}",
    ),
    "POST": (
        "/api/v1/auth/(?:register|login)", _SPACE + "/(?:agents/create|space-keys)",
        _SPACE + "/diagnose/runs" + _AGENT, "/api/public/otel/v1/traces",
    ),
}
_HEADERS = ("Content-Type", "Content-Encoding", "Authorization", "Cookie",
            "Origin", "Referer", "X-CSRFToken", "Accept", "User-Agent")

# This short program runs in the owned image. HTTP data travels through
# stdin/stdout only. The destination, time limit and response cap are fixed.
CHILD = r"""
from http.client import HTTPConnection
import json, signal, sys
signal.alarm(15)
method, path, headers = json.loads(sys.stdin.buffer.readline())
data = sys.stdin.buffer.read()
headers["Host"] = "127.0.0.1:25174"
headers["Connection"] = "close"
conn = HTTPConnection("127.0.0.1", 5174, timeout=12)
try:
    conn.request(method, path, data if method == "POST" else None, headers)
    r = conn.getresponse()
    keep = [(k, v) for k, v in r.getheaders() if k.lower() in ("content-type", "set-cookie")]
    body = r.read(4 * 1024 * 1024 + 1)
    if len(body) > 4 * 1024 * 1024:
        sys.exit(2)
    sys.stdout.buffer.write(json.dumps([r.status, keep]).encode() + b"\n" + body)
finally:
    conn.close()
"""


def _exchange(cid, method, path, headers, body):
    data = json.dumps([method, path, headers]).encode() + b"\n" + body
    result = subprocess.run(
        ["/usr/local/bin/docker", "--host", "unix:///var/run/docker.sock", "exec", "-i",
         cid, "/usr/local/bin/python3.11", "-IB", "-c", CHILD],
        input=data, capture_output=True, timeout=20, check=True, start_new_session=True,
        env={"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin"},
    )
    status_line, payload = result.stdout.split(b"\n", 1)
    status, selected = json.loads(status_line)
    return status, selected, payload


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _read(self):
        s = self.server
        require(self.headers.get_all("Host") == ["%s:%d" % s.server_address]
                and not self.headers.get_all("Transfer-Encoding"), "invalid request")
        sizes = self.headers.get_all("Content-Length", [])
        length = int(sizes[0]) if sizes else 0
        require(len(sizes) <= 1 and 0 <= length <= 1024 * 1024, "invalid size")
        if s.access is None:
            require(self.command == "GET" and self.path == "/" and not length
                    and self.client_address == s.health_peer and not s.used, "unexpected health read")
            s.used = True
            headers = {}
        else:
            require(self.headers.get_all(HEADER) == [s.access]
                    and any(re.fullmatch(p, self.path) for p in _PATHS[self.command]),
                    "not a current experiment request")
            headers = {k: self.headers[k] for k in _HEADERS if k in self.headers}
        body = self.rfile.read(length)
        require(len(body) == length and s.owned()
                and s.request_scope["issued_at"] <= time.time() < s.request_scope["expires_at"],
                "inactive target")
        return _exchange(s.cid, self.command, self.path, headers, body)

    def do_GET(self):
        try:
            status, headers, data = self._read()
        except Exception:
            status, headers, data = 502, [], b""
        self.send_response_only(status)
        for name, value in headers:
            if name.lower() in ("content-type", "set-cookie") and "\r" not in value and "\n" not in value:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET


class _Loopback(HTTPServer):
    # Avoid HTTPServer's getfqdn call. No name resolution is needed.
    def server_bind(self):
        from socketserver import TCPServer
        TCPServer.server_bind(self)

    def get_request(self):
        client, addr = super().get_request()
        client.settimeout(3)
        return client, addr

    def handle_error(self, request, client_address):
        pass  # No HTTP error details or request data on stderr.


def released(address):
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(address)
        check.listen(1)


@contextmanager
def connection(request, cid, owned):
    require(re.fullmatch("[0-9a-f]{64}", cid) and owned(), "wrong container")
    server = _Loopback(BIND, _Handler)
    try:
        server.request_scope, server.cid, server.owned = request, cid, owned
        server.access = None if request["case"] == "health" else secrets.token_hex(32)
        server.used, server.health_peer = False, None
        server.worker = threading.Thread(target=server.serve_forever, args=(0.04,))
        server.worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            server.worker.join()
    finally:
        server.server_close()
        released(server.server_address)


def health(server):
    """Only the exact local socket opened below can trigger one unauthenticated GET."""
    require(server.access is None and not server.used, "invalid health scope")
    client = HTTPConnection(*server.server_address, timeout=25)
    try:
        client.connect()
        server.health_peer = client.sock.getsockname()
        client.request("GET", "/")
        response = client.getresponse()
        body = response.read(1024 * 1024 + 1)
        require(server.used and response.status == 200
                and response.headers.get_content_type() == "text/html"
                and len(body) <= 1024 * 1024 and b"<title>AI Vision</title>" in body
                and b'id="root"' in body, "unexpected web root")
        return dict(web_status=200, ui_matched=True, root_reads=1)
    finally:
        client.close()
