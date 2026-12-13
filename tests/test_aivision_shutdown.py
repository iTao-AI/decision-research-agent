"""FastAPI graceful shutdown under real HTTP delivery, SDK faults and business failures."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(
    find_spec("langfuse") is None, reason="requires the optional observability SDK"
)
_CHILD = Path(__file__).resolve().parent / "fixtures" / "aivision_shutdown_child.py"
_BUDGET = 0.30
_RUN = "run_" + "1" * 32
_PROBE = "run_" + "2" * 32


@dataclass
class Receipt:
    spans: list
    posts: list[float]
    events: dict[str, float]
    diagnostics: str
    exited_at: float

    def partial_counts(self):
        matches = re.findall(r"partial_trace run_id=(\w+) count=(\d+)\b", self.diagnostics)
        return sorted((run_id, int(count)) for run_id, count in matches)


@contextmanager
def _receiver(tmp_path, case):
    requests = []
    exited = threading.Event()

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((time.monotonic(), self.path, self.headers.get("Content-Encoding"), body))
            if case in ("blocked", "resume") and len(requests) == 1:
                (tmp_path / "receiving").touch()
                while not exited.wait(0.01) and not (tmp_path / "resume").exists():
                    pass
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-protobuf")
                self.end_headers()
            except OSError:
                pass  # The client may already have exited on its monotonic deadline.

    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            exited.set()
            server.shutdown()
            thread.join()


def _exercise(tmp_path, case, fault="none"):
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
        ExportTraceServiceRequest,
    )

    with _receiver(tmp_path, case) as (url, requests):
        result = subprocess.run(
            [sys.executable, "-B", str(_CHILD), case, fault],
            cwd=tmp_path,
            env={
                "HOME": str(tmp_path),
                "TMPDIR": str(tmp_path),
                "PYTHONPATH": str(_CHILD.parents[2]),
                "PYTHON_DOTENV_DISABLED": "1",
                "DECISION_RESEARCH_AGENT_DB_PATH": str(tmp_path / "test.sqlite"),
                "DEEPSEEK_API_KEY": "offline",
                "DEEPSEEK_API_BASE": url + "/unused-model",
                "DRA_TRACING_BACKEND": "aivision",
                "DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS": (
                    str(_BUDGET) if case in ("blocked", "resume") else "2"
                ),
                "LANGFUSE_BASE_URL": url,
                "LANGFUSE_PUBLIC_KEY": "offline",
                "LANGFUSE_SECRET_KEY": "offline",
            },
            capture_output=True, text=True, timeout=30,
        )
        process_exit = time.monotonic()
        assert result.returncode == 0, result.stderr

    events = json.loads(result.stdout.splitlines()[-1])
    assert "private-sdk-failure" not in result.stderr
    assert events["admission"] <= events["cancelled"] <= events["flush"]
    if case == "drain":
        assert "release" not in events
    else:
        assert events["cancelled"] <= events["release"] <= events["flush"]
    if case in ("worker", "primary"):
        assert events["worker_failure"] <= events["release"]
    if case not in ("blocked", "resume"):
        assert events["flush"] <= events["shutdown"] <= events["provider"] <= events["return"]

    spans = []
    for _, path, encoding, body in requests:
        assert path == "/api/public/otel/v1/traces"
        assert encoding == "gzip"
        batch = ExportTraceServiceRequest.FromString(gzip.decompress(body))
        for resource in batch.resource_spans:
            for scope in resource.scope_spans:
                spans.extend(scope.spans)
    return Receipt(spans, [hit[0] for hit in requests], events, result.stderr, process_exit)


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    return _exercise(tmp_path_factory.mktemp("healthy"), "healthy")


def _attrs(span):
    return {item.key: item.value.string_value for item in span.attributes}


def test_graceful_exit_drains_cancelled_stream_and_single_root(healthy):
    assert healthy.posts
    assert all(healthy.events["flush"] <= t <= healthy.events["return"] for t in healthy.posts)
    spans = healthy.spans
    roots = [span for span in spans if not span.parent_span_id]
    assert len(roots) == 1
    root = roots[0]
    assert root.name == "dra.research_segment"
    assert healthy.partial_counts() == [(_PROBE, 1)]  # The deliberately late span.
    assert all(json.loads(_attrs(s)["langfuse.trace.metadata.run_id"]) == _RUN for s in spans)
    assert {span.trace_id for span in spans} == {root.trace_id}
    by_id = {span.span_id: span for span in spans}
    assert len(by_id) == len(spans)
    for span in spans:
        seen = set()
        while span.parent_span_id:
            assert span.span_id not in seen
            seen.add(span.span_id)
            span = by_id[span.parent_span_id]
    generation, = [
        span for span in spans if _attrs(span).get("langfuse.observation.type") == "generation"
    ]
    assert generation.name == "chat.deepseek-flash"
    assert generation.status.code == generation.status.STATUS_CODE_ERROR
    attrs = _attrs(generation)
    assert attrs["langfuse.observation.level"] == "ERROR"
    assert json.loads(attrs["langfuse.observation.metadata.stream_cancelled"]) is True
    assert json.loads(attrs["langfuse.observation.metadata.stream_complete"]) is False
    assert "langfuse.observation.usage_details" not in attrs
    assert generation.start_time_unix_nano < generation.end_time_unix_nano <= root.end_time_unix_nano


@pytest.mark.parametrize("case", ["blocked", "resume"])
def test_deadline_bounds_process_exit_and_prevents_followup_requests(tmp_path, case, healthy):
    receipt = _exercise(tmp_path, case)
    events = receipt.events
    assert len(receipt.posts) == 1 and receipt.posts[0] <= events["admission"]
    roots = [span for span in receipt.spans if not span.parent_span_id]
    assert len(roots) == 1
    assert json.loads(_attrs(roots[0])["langfuse.trace.metadata.run_id"]) == _PROBE

    # An in-flight POST and the cancelled run's queued spans have no receipt
    # by expiry. The process might exit before the SDK worker can report drops.
    assert receipt.partial_counts() == [(_RUN, len(healthy.spans)), (_PROBE, 1)]
    assert _BUDGET - 0.02 <= events["return"] - events["release"] <= _BUDGET + 0.15
    if case == "blocked":
        # Measure exit through asyncio.run and interpreter hooks, excluding
        # startup. Calibrate teardown with the same imports and healthy SDK.
        teardown = healthy.exited_at - healthy.events["return"]
        assert receipt.exited_at - events["release"] <= _BUDGET + teardown + 0.25


@pytest.mark.parametrize("fault", ["flush", "shutdown", "provider"])
def test_telemetry_cleanup_failure_preserves_settlement(tmp_path, fault):
    _exercise(tmp_path, "sdk", fault)


@pytest.mark.parametrize("case", ["worker", "drain", "primary", "cancel"])
def test_cleanup_faults_preserve_business_exception_and_conditional_release(tmp_path, case):
    _exercise(tmp_path, case, "all")
