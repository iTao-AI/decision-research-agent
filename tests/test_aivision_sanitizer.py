"""Wire contracts for the optional, single-exit AI Vision privacy exporter."""
from __future__ import annotations

import base64
from contextlib import contextmanager
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("langfuse")
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import Link, SpanContext, Status, StatusCode, TraceFlags, TraceState

OBS = "langfuse.observation."
META = "langfuse.trace.metadata."
RUN = "run_" + "a1" * 16
ROOT = "dra.research_segment"
IDENTITY = {
    META + "run_id": json.dumps(RUN),
    META + "segment_id": json.dumps(RUN + "_seg_000"),
    META + "profile_id": '"generic"',
    META + "collection_mode": '"privacy"',
}


@contextmanager
def receiver(*, status=200, redirect=None, wait=None):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            if wait is not None:
                wait.wait(2)
            self.send_response(status, "CANARY_REASON")
            self.send_header("Set-Cookie", "server=CANARY_COOKIE")
            if redirect:
                self.send_header("Location", redirect)
            try:
                self.end_headers()
            except OSError:
                pass  # A budget-expired sender has already disconnected.

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}", hits
        finally:
            http.shutdown()
            worker.join()


def exporter(url):
    from agent.aivision_sanitizer import SanitizingSpanExporter

    return SanitizingSpanExporter(base_url=url, public_key="test-public", secret_key="test-secret")


def context(span_id, trace_id=17):
    return SpanContext(trace_id, span_id, False, TraceFlags(1), TraceState([("state", "CANARY_STATE")]))


def span(name=ROOT, *, span_id=1, parent=None, kind="span", status=None, attrs=None,
         scope="langfuse-sdk", end_time=900):
    return ReadableSpan(
        name, context=context(span_id), parent=parent, start_time=100, end_time=end_time,
        resource=Resource({"region": "CANARY_RESOURCE"}, schema_url="CANARY_RESOURCE_SCHEMA"),
        instrumentation_scope=InstrumentationScope(scope, "5.3.0", "CANARY_SCHEMA", {"k": "CANARY_SCOPE"}),
        events=[Event("CANARY_EVENT", {"exception.message": "CANARY_EVENT_DETAIL"})],
        links=[Link(context(18), {"k": "CANARY_LINK"})], status=status or Status(),
        attributes={
            **IDENTITY, OBS + "type": kind, OBS + "input": "CANARY_PROMPT",
            OBS + "output": "CANARY_COMPLETION", OBS + "cost_details": '{"total":0}',
            OBS + "status_message": "CANARY_STATUS", OBS + "metadata.CANARY_KEY": "private",
            "gen_ai.tool.call.arguments": "CANARY_ARGS", "tool.result": "CANARY_RESULTS",
            "exception.stacktrace": "/home/CANARY_PATH", "langfuse.session.id": "CANARY_THREAD",
            META + "query": "CANARY_QUERY", "langfuse.trace.input": "data:image/png;base64,CANARY_MEDIA",
            **(attrs or {}),
        },
    )


def attributes(message):
    return {a.key: getattr(a.value, a.value.WhichOneof("value")) for a in message.attributes}


def decode(hit):
    payload = gzip.decompress(hit[2])
    assert b"CANARY" not in payload
    resource, = ExportTraceServiceRequest.FromString(payload).resource_spans
    return resource


@pytest.mark.parametrize("case,switch,error_code", [
    ("exporter", "true", None),
    ("exporter", "false", None),
    ("session", " \tTrUe ", "aivision_internal_metrics_conflict"),
    ("session", " False ", None),
    ("runtime", "true", "aivision_internal_metrics_conflict"),
])
def test_host_metrics_stay_isolated_through_drain(tmp_path, case, switch, error_code):
    tests = Path(__file__).resolve().parent
    with receiver() as (url, hits):
        result = subprocess.run(
            [sys.executable, "-B", str(tests / "fixtures/aivision_host_metrics.py"), case],
            env={
                "HOME": str(tmp_path), "PYTHON_DOTENV_DISABLED": "1",
                "PYTHONPATH": os.pathsep.join(map(str, (tests.parent, tests))),
                "DRA_TRACING_BACKEND": "aivision", "LANGFUSE_BASE_URL": url,
                "LANGFUSE_PUBLIC_KEY": "offline", "LANGFUSE_SECRET_KEY": "offline",
                "OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED": switch,
                "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": url + "/unexpected",
            }, cwd=tmp_path, capture_output=True, text=True, timeout=20,
        )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["metrics"] == ["host.operations"], report["metrics"]
    if error_code:
        assert not hits
        assert report["error"] is not None
        assert report["error"]["code"] == error_code
        assert report["error"]["offending_vars"] == ["OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"]
    else:
        assert report["error"] is None
        hit, = hits
        assert hit[0] == "/api/public/otel/v1/traces"
        scope, = decode(hit).scope_spans
        root, = scope.spans
        assert root.name == ROOT and not root.parent_span_id


@pytest.mark.parametrize("ambient_headers", ["OTEL_EXPORTER_OTLP_HEADERS", "OTEL_EXPORTER_OTLP_TRACES_HEADERS"])
def test_only_fixed_http_envelope_and_parser_fields_reach_receiver(monkeypatch, tmp_path, ambient_headers):
    with receiver() as (trap, leaks), receiver() as (url, hits):
        netrc = tmp_path / "synthetic.netrc"
        netrc.write_text("machine 127.0.0.1 login CANARY_LOGIN password CANARY_PASSWORD\n")
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", raising=False)
        for key, value in {
            "NETRC": str(netrc), "HTTP_PROXY": trap, "HTTPS_PROXY": trap,
            "http_proxy": trap, "https_proxy": trap, "NO_PROXY": "", "no_proxy": "",
            "OTEL_EXPORTER_OTLP_ENDPOINT": trap, "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": trap,
            ambient_headers: "x-custom=CANARY_HEADER,user-agent=CANARY_AGENT",
        }.items():
            monkeypatch.setenv(key, value)
        output = exporter(url)
        stamp = '"2026-12-13T01:02:03.000123Z"'
        raw = [
            span(),
            span("CANARY_NAME", span_id=2, parent=context(1), kind="generation", attrs={
                OBS + "model.name": "deepseek-flash", "gen_ai.response.model": "deepseek-flash",
                OBS + "metadata.ls_provider": '"deepseek"', OBS + "completion_start_time": stamp,
                OBS + "level": "DEFAULT", OBS + "usage_details": '{"input":0,"output":0,"total":0}',
            }),
            span("internet_search", span_id=3, parent=context(1), kind="tool",
                 attrs={OBS + "output": '{"content":"CANARY_UNKNOWN"}'}, status=Status(StatusCode.OK)),
            span("CANARY_CHILD", span_id=4, parent=context(3),
                 status=Status(StatusCode.ERROR, "CANARY_EXCEPTION")),
        ]
        try:
            for _ in range(2):  # Collector response cookies must not survive on the next send.
                assert output.export(raw) == SpanExportResult.SUCCESS
        finally:
            output.shutdown()
        assert leaks == [] and len(hits) == 2 and output.dropped_count == 0
        for path, headers, _ in hits:
            assert path == "/api/public/otel/v1/traces"
            assert "CANARY" not in str(headers)
            assert {k.lower() for k in headers} <= {
                "host", "user-agent", "accept", "accept-encoding", "connection",
                "authorization", "content-encoding", "content-type", "content-length",
            }
            assert headers["Authorization"] == "Basic " + base64.b64encode(b"test-public:test-secret").decode()
            assert headers["Content-Type"] == "application/x-protobuf"
            assert headers["Content-Encoding"] == "gzip"
        resource = decode(hits[0])
        scope, = resource.scope_spans
        assert not resource.schema_url and not scope.schema_url and not scope.scope.attributes
        assert (scope.scope.name, scope.scope.version) == ("langfuse-sdk", "5.3.0")
        assert attributes(resource.resource) == {
            "service.name": "decision-research-agent",
            "service.version": Path("VERSION").read_text().strip(),
            "telemetry.sdk.language": "python", "agentic.collection.mode": "privacy",
        }
        root, generation, tool, unknown = scope.spans
        assert [s.name for s in scope.spans if not s.parent_span_id] == [ROOT]
        assert generation.parent_span_id == tool.parent_span_id == root.span_id
        assert unknown.parent_span_id == tool.span_id
        assert len({s.trace_id for s in scope.spans}) == 1
        for s in scope.spans:
            assert not s.trace_state and not s.events and not s.links
            assert IDENTITY.items() <= attributes(s).items()
            assert OBS + "cost_details" not in attributes(s)
            assert OBS + "status_message" not in attributes(s)
        assert unknown.name == "unknown_span" and unknown.status.message == "execution_error"
        assert tool.name == "internet_search" and tool.status.code == StatusCode.UNSET.value
        assert attributes(tool)["gen_ai.operation.name"] == "execute_tool"
        assert generation.name == "chat.deepseek-flash"
        fields = attributes(generation)
        assert fields[OBS + "type"] == "generation" and fields[OBS + "level"] == "DEFAULT"
        assert fields["gen_ai.operation.name"] == "chat"
        assert fields["gen_ai.request.model"] == fields["gen_ai.response.model"] == "deepseek-flash"
        assert fields[OBS + "model.name"] == "deepseek-flash"
        assert fields["gen_ai.provider.name"] == fields["gen_ai.system"] == "deepseek"
        assert fields[OBS + "completion_start_time"] == stamp
        assert json.loads(fields[OBS + "usage_details"]) == {"input": 0, "output": 0, "total": 0}
        assert fields["gen_ai.usage.input_tokens"] == fields["gen_ai.usage.output_tokens"] == 0


def test_invalid_usage_values_classifier_strings_and_false_cancellation_never_cross_wire():
    invalid = (
        '{"input":true}', '{"input":-1}', '{"total":1.0}', '{"input":"CANARY_COUNT"}',
        '{"input":9223372036854775808}', '{"CANARY_KEY":5}', '{"total":1,"total":2}',
        '{"output":NaN}', '{"input":[]}', 'null', '[]', '[' * 1200 + ']' * 1200,
    )
    with receiver() as (url, hits):
        output = exporter(url)
        batch = [span()] + [
            span("CANARY_NAME", span_id=i, parent=context(1), kind="generation", attrs={
                OBS + "usage_details": raw, OBS + "model.name": "deepseek-flash-CANARY",
                OBS + "metadata.ls_provider": '"CANARY"', OBS + "level": "CANARY",
                OBS + "completion_start_time": '"2026-02-31T00:00:00Z"',
                "gen_ai.operation.name": "CANARY", "gen_ai.system": "CANARY",
                "gen_ai.provider.name": "CANARY", "gen_ai.request.model": "CANARY",
                "gen_ai.response.model": "CANARY", "gen_ai.usage.CANARY": 10,
                "gen_ai.usage.input_tokens": -1, "gen_ai.usage.output_tokens": True,
                OBS + "metadata.stream_cancelled": "true",
            })
            for i, raw in enumerate(invalid, 2)
        ]
        try:
            assert output.export(batch) == SpanExportResult.SUCCESS
        finally:
            output.shutdown()
        spans = decode(hits[0]).scope_spans[0].spans
        assert len(spans) == len(batch)
        for child in spans[1:]:
            assert child.name == "unknown_span"
            assert attributes(child) == {**IDENTITY, OBS + "type": "generation", "gen_ai.operation.name": "chat"}


def test_cancelled_generation_has_fixed_error_and_no_imputed_usage():
    with receiver() as (url, hits):
        output = exporter(url)
        try:
            result = output.export([span(), span(
                "unknown", span_id=2, parent=context(1), kind="generation",
                attrs={OBS + "level": "ERROR", OBS + "metadata.stream_cancelled": "true",
                       OBS + "metadata.stream_complete": "false"},
            )])
        finally:
            output.shutdown()
        assert result == SpanExportResult.SUCCESS
        child = decode(hits[0]).scope_spans[0].spans[1]
        assert child.status.code == StatusCode.ERROR.value and child.status.message == "stream_cancelled"
        assert attributes(child) == {
            **IDENTITY, OBS + "level": "ERROR", OBS + "type": "generation", "gen_ai.operation.name": "chat",
            OBS + "metadata.stream_cancelled": "true", OBS + "metadata.stream_complete": "false",
        }


def test_preserve_valid_partial_counts_without_inventing_totals():
    with receiver() as (url, hits):
        output = exporter(url)
        usage = {"input": 7, "output": None}
        try:
            result = output.export([span(), span(
                "unknown", span_id=2, parent=context(1), kind="generation", attrs={
                    "gen_ai.usage.input_tokens": 8, "gen_ai.usage.cache_read.input_tokens": 1,
                    OBS + "usage_details": json.dumps(usage),
                    "gen_ai.provider.name": "openai", "gen_ai.request.model": "gpt-4.1-mini",
                },
            )])
        finally:
            output.shutdown()
        assert result == SpanExportResult.SUCCESS
        attrs = attributes(decode(hits[0]).scope_spans[0].spans[1])
        assert attrs["gen_ai.usage.input_tokens"] == 8 and attrs["gen_ai.usage.cache_read.input_tokens"] == 1
        assert "gen_ai.usage.output_tokens" not in attrs and "gen_ai.usage.total_tokens" not in attrs
        assert json.loads(attrs[OBS + "usage_details"]) == usage
        assert attrs["gen_ai.request.model"] == "gpt-4.1-mini" and attrs["gen_ai.provider.name"] == "openai"


def test_bad_spans_drop_individually_and_only_safe_correlation_is_logged(caplog):
    with receiver() as (url, hits):
        output = exporter(url)
        batch = [
            span(), span("extra root"), span(scope="CANARY_OTHER"),
            span("child", span_id=4, parent=context(1, 22)),
            span("child", span_id=5, parent=context(5)),
            span(attrs={META + "run_id": '"CANARY_RUN"'}),
            span(attrs={META + "segment_id": '"run_' + "b" * 32 + '_seg_000"'}),
            span(attrs={META + "profile_id": '"CANARY_PROFILE"'}),
            span(attrs={META + "collection_mode": '"full-local"'}),
        ]
        try:
            assert output.export(batch) == SpanExportResult.FAILURE
        finally:
            output.shutdown()
        root, = decode(hits[0]).scope_spans[0].spans
        assert root.name == ROOT and output.dropped_count == len(batch) - 1
        assert "CANARY" not in caplog.text and RUN in caplog.text and "count=" in caplog.text


@pytest.mark.parametrize("status", [307, 401, 403, 429, 503])
def test_no_redirect_retry_or_raw_diagnostic_on_collector_error(status, caplog):
    with receiver() as (trap, leaks), receiver(status=status, redirect=trap) as (url, hits):
        output = exporter(url)
        try:
            assert output.export([span()]) == SpanExportResult.FAILURE
        finally:
            output.shutdown()
        assert leaks == [] and len(hits) == 1 and output.dropped_count == 1
        assert RUN in caplog.text and "CANARY" not in caplog.text and "test-secret" not in caplog.text


def test_monotonic_budget_bounds_blocked_collector_and_prevents_later_sends(caplog):
    release = threading.Event()
    with receiver(wait=release) as (url, hits):
        output = exporter(url)
        try:
            start = time.monotonic()
            output.set_deadline(start + 0.15)
            assert output.export([span()]) == SpanExportResult.FAILURE
            assert time.monotonic() - start < 1
            output.set_deadline(time.monotonic() + 10)  # A second freeze cannot reopen an expired exit.
            assert output.export([span()]) == SpanExportResult.FAILURE
        finally:
            release.set()
            output.shutdown()
            output.shutdown()
        assert output.export([span()]) == SpanExportResult.FAILURE
        assert output.dropped_count == 3 and len(hits) == 1
        assert RUN in caplog.text and "CANARY" not in caplog.text


def test_real_sdk_propagates_private_trace_identity_to_each_child(monkeypatch):
    import asyncio
    from uuid import uuid4

    from langfuse import Langfuse, propagate_attributes
    from langfuse._client.resource_manager import LangfuseResourceManager
    from opentelemetry import context as otel_context
    from opentelemetry.sdk.trace import TracerProvider

    from agent._aivision_callback import ResearchCallback

    monkeypatch.setenv("LANGFUSE_MEDIA_UPLOAD_ENABLED", "false")
    with receiver() as (url, hits):
        output = exporter(url)
        provider = TracerProvider(shutdown_on_exit=False)
        key = "test-privacy-sanitizer"
        client = Langfuse(
            public_key=key, secret_key="test-secret", base_url=url,
            tracer_provider=provider, span_exporter=output, should_export_span=output.admit, flush_at=16,
        )
        token = otel_context.attach(otel_context.Context())
        try:
            with propagate_attributes(metadata={
                "run_id": RUN, "segment_id": RUN + "_seg_000",
                "profile_id": "generic", "collection_mode": "privacy",
            }), client.start_as_current_observation(name=ROOT, input="CANARY_ROOT"):
                with client.start_as_current_observation(
                    name="CANARY_MODEL", as_type="generation", model="deepseek-flash",
                    input="data:image/png;base64,Q0FOQVJZ", metadata={"ls_provider": "deepseek"},
                    usage_details={"input": 3, "input_cache_read": 2, "output": 4, "total": 9},
                ) as generation:
                    generation.update(output="CANARY_RESPONSE")
                with client.start_as_current_observation(name="internet_search", as_type="tool",
                                                         input="CANARY_TOOL_ARGUMENT") as tool:
                    tool.update(output="CANARY_TOOL_RESPONSE")

                callback = ResearchCallback(public_key=key)
                for error in (asyncio.CancelledError("CANARY_CANCEL"), TimeoutError("CANARY_TIMEOUT")):
                    call = uuid4()
                    callback.on_llm_start(
                        {"name": "deepseek-flash"}, ["CANARY_PROMPT"], run_id=call,
                        invocation_params={"model": "deepseek-flash"},
                        metadata={"ls_provider": "deepseek", "ls_model_name": "deepseek-flash"},
                    )
                    if isinstance(error, TimeoutError):
                        callback.close_pending(error)
                    else:
                        callback.on_llm_error(error, run_id=call)
        finally:
            otel_context.detach(token)
            client.shutdown()
            provider.shutdown()
            output.finish()
            LangfuseResourceManager._instances.pop(key, None)
        assert output.dropped_count == 0
        assert hits and all(h[0] == "/api/public/otel/v1/traces" for h in hits)
        spans = [s for h in hits for s in decode(h).scope_spans[0].spans]
        assert sorted(s.name for s in spans) == ["chat.deepseek-flash"] * 3 + [ROOT, "internet_search"]
        root, = [s for s in spans if not s.parent_span_id]
        assert root.name == ROOT and all(s.trace_id == root.trace_id for s in spans)
        assert all(IDENTITY.items() <= attributes(s).items() for s in spans)
        chats = [s for s in spans if s.name == "chat.deepseek-flash"]
        chat, = [s for s in chats if s.status.code != StatusCode.ERROR.value]
        assert attributes(chat)["gen_ai.usage.input_tokens"] == 5
        for interrupted in (s for s in chats if s.status.code == StatusCode.ERROR.value):
            fields = attributes(interrupted)
            assert fields["gen_ai.provider.name"] == "deepseek"
            assert fields[OBS + "metadata.stream_cancelled"] == "true"
            assert fields[OBS + "metadata.stream_complete"] == "false"
            assert OBS + "usage_details" not in fields and OBS + "cost_details" not in fields
            assert interrupted.status.message == "stream_cancelled"


def test_duplicate_segment_root_and_noncanonical_segment_are_counted_once_each(caplog):
    with receiver() as (url, hits):
        output = exporter(url)
        try:
            result = output.export([
                span(), span(span_id=2),
                span("task", span_id=3, parent=context(1),
                     attrs={META + "segment_id": json.dumps(RUN + "_seg_999")}),
            ])
        finally:
            output.shutdown()
        assert result == SpanExportResult.FAILURE
        assert output.dropped_count == 2 and "count=2" in caplog.text
        root, = decode(hits[0]).scope_spans[0].spans
        assert root.name == ROOT


def test_invalid_span_timing_cannot_poison_a_good_batch_or_leak_through_otlp_logs(caplog):
    with receiver() as (url, hits):
        output = exporter(url)
        malformed = span("task", span_id=2, parent=context(1), end_time="CANARY_TIME")
        try:
            result = output.export([malformed, span()])
        finally:
            output.shutdown()
        assert result == SpanExportResult.FAILURE and "CANARY" not in caplog.text
        assert output.dropped_count == 1
        root, = decode(hits[0]).scope_spans[0].spans
        assert root.name == ROOT


def test_expiry_during_preparation_guards_final_http_attempt(monkeypatch):
    import requests

    with receiver() as (url, hits):
        output = exporter(url)
        prepare = requests.Request.prepare

        def freeze_after_projection(request):
            prepared = prepare(request)
            output.set_deadline(time.monotonic())
            return prepared

        monkeypatch.setattr(requests.Request, "prepare", freeze_after_projection)
        try:
            assert output.export([span()]) == SpanExportResult.FAILURE
        finally:
            output.shutdown()
        assert hits == [] and output.dropped_count == 1


def test_closed_loopback_socket_drops_safely_and_reports_run_only(caplog):
    import socket

    # Keep the port reserved without a listener so an unrelated process
    # cannot acquire it during the refusal check.
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{reserved.getsockname()[1]}"
        output = exporter(url)
        try:
            assert output.export([span()]) == SpanExportResult.FAILURE
        finally:
            output.shutdown()
        assert output.dropped_count == 1 and RUN in caplog.text
        assert "test-secret" not in caplog.text and "127.0.0.1" not in caplog.text


def test_freeze_stops_admission_but_drains_previous_batch_once(caplog):
    with receiver() as (url, hits):
        output = exporter(url)
        try:
            queued = span()
            assert output.admit(queued)
            output.set_deadline(time.monotonic() + 2)
            assert not output.admit(span(span_id=2, parent=context(1)))
            assert output.export([queued]) == SpanExportResult.SUCCESS
            output.finish()
            output.finish()
        finally:
            output.shutdown()
        assert len(hits) == 1 and output.dropped_count == 1
        assert RUN in caplog.text and "count=1" in caplog.text


def test_finished_exit_reports_pending_and_inflight_without_waiting_or_double_charging(caplog):
    release = threading.Event()
    other = "run_" + "bb" * 16
    with receiver(wait=release) as (url, hits):
        output = exporter(url)
        active = span()
        queued = span("task", span_id=2, parent=context(1))
        another = span(span_id=3, attrs={
            META + "run_id": json.dumps(other), META + "segment_id": json.dumps(other + "_seg_000"),
        })
        for item in (active, queued, another):
            assert output.admit(item)
        thread = threading.Thread(target=output.export, args=([active],), daemon=True)
        thread.start()
        try:
            until = time.monotonic() + 1
            while not hits and time.monotonic() < until:
                time.sleep(0.005)
            assert len(hits) == 1 and thread.is_alive()
            output.set_deadline(time.monotonic())
            output.finish()
            assert thread.is_alive() and output.dropped_count == 3
            assert f"run_id={RUN} count=2" in caplog.text and f"run_id={other} count=1" in caplog.text
        finally:
            release.set()
            thread.join(2)
        try:
            assert output.export([queued, another]) == SpanExportResult.FAILURE
            output.finish()
            assert not thread.is_alive() and len(hits) == 1 and output.dropped_count == 3
        finally:
            output.shutdown()


def test_admission_cap_counts_ended_spans_only_and_releases_after_failure(caplog):
    with receiver(status=503) as (url, hits):
        output = exporter(url)
        try:
            assert output.admit(span(end_time=None))  # SDK also probes should_export_span at start.
            for index in range(2048):
                assert output.admit(span(span_id=index + 1))
            assert not output.admit(span(span_id=2049, attrs={META + "run_id": '"CANARY_INVALID"'}))
            assert output.dropped_count == 1 and "CANARY" not in caplog.text
            assert output.export([span()]) == SpanExportResult.FAILURE
            assert output.admit(span(span_id=2050))
            output.finish()
        finally:
            output.shutdown()
        assert len(hits) == 1 and output.dropped_count == 2050
        assert f"run_id={RUN} count=2048" in caplog.text


_TOOL_ERROR = "[tool_error code=timeout error_type=TimeoutError] CANARY_PRIVATE"
_SEARCH_TEXT = "CANARY_SEARCH body quotes [tool_error code=timeout]"
_RESULTS = {"results": [{"url": "https://example.com/CANARY", "content": _TOOL_ERROR,
                         "title": "CANARY_TITLE", "score": 0.75, "raw_content": None}]}


def wrapped(content, **extra):
    return json.dumps({
        "content": content, "additional_kwargs": {}, "response_metadata": {},
        "type": "tool", "name": "internet_search", "id": None,
        "tool_call_id": "CANARY_CALL", "artifact": None, "status": "success", **extra,
    })


@pytest.mark.parametrize(("name", "output", "expected"), [
    ("internet_search", _TOOL_ERROR, StatusCode.ERROR),
    ("internet_search", wrapped(_TOOL_ERROR), StatusCode.ERROR),
    ("internet_search", _SEARCH_TEXT, StatusCode.OK),
    ("internet_search", wrapped(_SEARCH_TEXT), StatusCode.OK),
    ("get_assistant_list", _TOOL_ERROR, StatusCode.ERROR),
    ("task", "We cannot invoke subagent missing because it does not exist", StatusCode.UNSET),
    ("task", wrapped("We cannot invoke subagent missing", name="task"), StatusCode.UNSET),
    ("task", wrapped(_TOOL_ERROR, name="task"), StatusCode.ERROR),
    ("write_file", "Error: permission denied", StatusCode.UNSET),
    ("write_file", wrapped("Error: denied", name="write_file", status="error"), StatusCode.ERROR),
    ("write_file", wrapped("Updated file /workspace/research-report.md", name="write_file"), StatusCode.OK),
    ("write_file", wrapped("Unexpected reply", name="write_file"), StatusCode.UNSET),
    ("glob", "Error: glob timed out", StatusCode.UNSET),
    ("read_file", wrapped("Error: permission denied", name="read_file"), StatusCode.UNSET),
    ("execute_sql_query", wrapped("CANARY_CSV", name="execute_sql_query"), StatusCode.OK),
    pytest.param("internet_search", "x" * 65535, StatusCode.OK, id="below-size-limit"),
    ("internet_search", wrapped(json.dumps(_RESULTS)), StatusCode.OK),
    ("internet_search", wrapped('{"results":[]}'), StatusCode.OK),
])
def test_closed_tool_result_shapes(name, output, expected):
    from agent.aivision_sanitizer import _tool_outcome

    assert _tool_outcome(name, output) == expected


_UNRECOGNIZED = [
    None, True, 42, {}, [], "", "\n ", "null", "true", "3.4", "NaN",
    " " + _TOOL_ERROR, "[tool_error]", _TOOL_ERROR + "x" * 65536,
    "x" * 65536, "汉" * 22000, "\ud800", " {bad", "   [", '"unterminated',
    json.dumps(_TOOL_ERROR), json.dumps([{"type": "text", "text": _TOOL_ERROR}]),
    json.dumps({"content": _TOOL_ERROR, "status": "success"}),
    json.dumps({"message": json.loads(wrapped(_TOOL_ERROR))}),
    json.dumps(_RESULTS), wrapped('{"results": [null]}'), wrapped('{"results": [0]}'),
    wrapped('{"results": [true]}'), wrapped('{"results": ["CANARY"]}'),
    wrapped('{"results": {}, "status": "success"}'), wrapped('{"results": [], "extra": []}'),
    wrapped('{"results": [{"url":"http://localhost/"}]}'), wrapped('{"results": [{}]}'),
    wrapped('{"results": [{"url":"https://example.com","content":[{"text":"CANARY"}]}]}'),
    wrapped('{"results": [{"url":"https://example.com","score":NaN}]}'),
    wrapped('{"results": [{"url":"https://example.com","score":1e999}]}'),
    wrapped('{"results": [{"url":"https://example.com","score":false}]}'),
    wrapped('{"results": [{"url":"https://example.com","nested":{"content":"CANARY"}}]}'),
    wrapped('{"results":[],"results":[]}'), wrapped('{"results":['),
    wrapped(json.dumps({"results": [{"url": "https://example.com"}] * 101})),
    wrapped("ok")[:-1], wrapped("ok") + " trailing", wrapped("ok", status=None),
    wrapped("ok", status="unknown"), wrapped("ok", type="ai"), wrapped("ok", name="task"),
    wrapped("ok", tool_call_id=""), wrapped("ok", tool_call_id=42), wrapped("ok", id=True),
    wrapped("ok", artifact={"content": _TOOL_ERROR}), wrapped("ok", unknown="CANARY"),
    wrapped("ok", additional_kwargs={"nested": "CANARY"}), wrapped("ok", response_metadata=[]),
    wrapped([]), wrapped(None), wrapped({"content": _TOOL_ERROR}), wrapped(""), wrapped("  "),
    wrapped([{"type": "text", "text": _TOOL_ERROR}]), wrapped(wrapped(_TOOL_ERROR)),
    wrapped("ok").replace("{", '{"content":"CANARY",', 1),
    wrapped("ok").replace("{", '{"st\\u0061tus":"error",', 1),
    wrapped("ok", response_metadata={"key": "value"}).replace('"key":', '"key":"CANARY","key":'),
    '{"content":' + "[" * 1600 + "]" * 1600 + "}",
]


@pytest.mark.parametrize("output", _UNRECOGNIZED, ids=[f"shape-{n}" for n in range(len(_UNRECOGNIZED))])
def test_unrecognized_tool_result_does_not_count_as_success_or_failure(output):
    from agent.aivision_sanitizer import _tool_outcome

    assert _tool_outcome("internet_search", output) == StatusCode.UNSET


def test_unknown_and_exception_tool_results_on_the_wire(caplog):
    batch = [span()]
    for raw in _UNRECOGNIZED:
        batch.append(span("internet_search", span_id=len(batch) + 1, parent=context(1), kind="tool",
                          attrs={OBS + "output": raw}, status=Status(StatusCode.OK)))
    for name in ("CANARY_UNKNOWN", "network_search"):
        batch.append(span(name, span_id=len(batch) + 1, parent=context(1), kind="tool",
                          attrs={OBS + "output": _TOOL_ERROR}, status=Status(StatusCode.OK)))
    batch.extend([
        span("internet_search", span_id=301, parent=context(1), kind="tool",
             attrs={OBS + "output": "CANARY_GOOD"}, status=Status(StatusCode.ERROR, "CANARY_EXCEPTION")),
        span("internet_search", span_id=302, parent=context(1), kind="tool",
             attrs={OBS + "output": wrapped("CANARY_GOOD"), OBS + "level": "ERROR"}),
    ])
    with receiver() as (url, hits):
        output = exporter(url)
        try:
            assert output.export(batch) == SpanExportResult.SUCCESS
        finally:
            output.shutdown()
        received = decode(hits[0]).scope_spans[0].spans
        assert len(received) == len(batch) and output.dropped_count == 0
        for s in received[1:-2]:
            assert s.status.code == StatusCode.UNSET.value and not s.status.message
            assert OBS + "output" not in attributes(s) and OBS + "level" not in attributes(s)
        for s in received[-2:]:
            assert s.status.code == StatusCode.ERROR.value and s.status.message == "execution_error"
            assert attributes(s)[OBS + "level"] == "ERROR"
        assert "CANARY" not in caplog.text


def test_real_sdk_direct_and_tool_call_shapes_on_the_wire(monkeypatch):
    from langchain_core.messages import ToolMessage
    from langfuse import Langfuse, propagate_attributes
    from langfuse._client.resource_manager import LangfuseResourceManager
    from opentelemetry import context as otel_context
    from opentelemetry.sdk.trace import SpanLimits, TracerProvider

    from agent._aivision_callback import ResearchCallback
    from tools import tavily_tools

    monkeypatch.setenv("LANGFUSE_MEDIA_UPLOAD_ENABLED", "false")
    responses = {"valid": _RESULTS, "invalid": {"results": [None]}, "huge": _TOOL_ERROR + "x" * 65536}

    def offline_search(query, **kwargs):
        if query == "exception":
            raise RuntimeError("CANARY_EXCEPTION")
        return responses.get(query, query)

    monkeypatch.setattr(tavily_tools, "search_with_dedup", offline_search)
    with receiver() as (url, hits):
        output = exporter(url)
        provider = TracerProvider(shutdown_on_exit=False, span_limits=SpanLimits(max_span_attribute_length=65536))
        key = "test-privacy-tool-results"
        client = Langfuse(
            public_key=key, secret_key="test-secret", base_url=url, tracer_provider=provider,
            span_exporter=output, should_export_span=output.admit, flush_at=16,
        )
        token = otel_context.attach(otel_context.Context())
        try:
            with propagate_attributes(metadata={
                "run_id": RUN, "segment_id": RUN + "_seg_000",
                "profile_id": "generic", "collection_mode": "privacy",
            }), client.start_as_current_observation(name=ROOT):
                for text in (_TOOL_ERROR, _SEARCH_TEXT, "valid", "invalid", "huge"):
                    for use_message in (False, True):
                        arg = {"query": text}
                        if use_message:
                            arg = {"type": "tool_call", "name": "internet_search", "id": "CANARY_CALL", "args": arg}
                        result = tavily_tools.internet_search.invoke(
                            arg, config={"callbacks": [ResearchCallback(public_key=key)]},
                        )
                        if use_message:
                            assert isinstance(result, ToolMessage)
                            if isinstance(responses.get(text), dict):
                                assert json.loads(result.content) == responses[text]
                            else:
                                assert result.content == responses.get(text, text)
                            assert result.status == "success"
                        else:
                            assert result == responses.get(text, text)
                with pytest.raises(RuntimeError, match="CANARY_EXCEPTION"):
                    tavily_tools.internet_search.invoke(
                        {"query": "exception"}, config={"callbacks": [ResearchCallback(public_key=key)]},
                    )
        finally:
            otel_context.detach(token)
            client.shutdown()
            provider.shutdown()
            output.finish()
            LangfuseResourceManager._instances.pop(key, None)
        assert output.dropped_count == 0
        tools = [s for hit in hits for s in decode(hit).scope_spans[0].spans if s.parent_span_id]
        expected = [StatusCode.ERROR, StatusCode.ERROR, StatusCode.OK, StatusCode.OK,
                    StatusCode.UNSET, StatusCode.OK, StatusCode.UNSET, StatusCode.UNSET,
                    StatusCode.UNSET, StatusCode.UNSET, StatusCode.ERROR]
        assert [s.status.code for s in tools] == [code.value for code in expected]
        for index, item in enumerate(tools):
            fields = attributes(item)
            assert item.name == "internet_search" and fields[OBS + "type"] == "tool"
            assert not fields.keys() & {OBS + "output", OBS + "input", OBS + "status_message"}
            if item.status.code == StatusCode.ERROR.value:
                assert item.status.message == ("execution_error" if index == len(tools) - 1 else "tool_error")
                assert fields[OBS + "level"] == "ERROR"
            else:
                assert not item.status.message and fields.get(OBS + "level") != "ERROR"
