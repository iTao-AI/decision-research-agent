"""Wire contracts for the optional, single-exit AI Vision privacy exporter."""
from __future__ import annotations

import base64
from contextlib import contextmanager
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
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
                 status=Status(StatusCode.OK)),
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
