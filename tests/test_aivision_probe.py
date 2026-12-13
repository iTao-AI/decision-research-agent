"""Contract tests for the optional Phase 0 probe. No server or API keys needed."""
import json

import pytest

pytest.importorskip("langfuse")
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import Link, SpanContext, Status, StatusCode, TraceFlags, TraceState


def sample(**extra):
    context = SpanContext(123, 456, False, TraceFlags(1), TraceState([("opaque", "CANARY")]))
    return ReadableSpan(
        "CANARY", context=context, parent=context, start_time=10, end_time=20,
        resource=Resource({"secret": "CANARY"}, schema_url="CANARY"),
        instrumentation_scope=InstrumentationScope("langfuse-sdk", "5.3.0", "CANARY", {"key": "CANARY"}),
        events=[Event("CANARY")], links=[Link(context)],
        status=Status(StatusCode.ERROR, "CANARY"),
        attributes={
            "langfuse.observation.type": "generation",
            "langfuse.observation.model.name": "dra-probe",
            "langfuse.observation.metadata.ls_provider": '"synthetic"',
            "langfuse.observation.input": "CANARY",
            "langfuse.observation.metadata.CANARY": "CANARY",
            "langfuse.observation.cost_details": '{"total": 0}',
            "langfuse.observation.status_message": "CANARY",
            "langfuse.observation.completion_start_time": '"2026-12-12T18:00:00.000123Z"',
            "langfuse.observation.level": "ERROR",
            "langfuse.trace.metadata.collection_mode": '"privacy"',
            "langfuse.trace.metadata.run_id": '"CANARY"',
            **extra,
        },
    )


def test_projection_removes_untrusted_data_from_encoded_wire_and_keeps_parser_fields():
    from scripts.aivision_probe import project

    out = project(sample(), cancelled=True)
    request = encode_spans([out])
    assert b"CANARY" not in request.SerializeToString()
    assert out.name == "chat.dra-probe"
    assert out.status.description == "CancelledError"
    assert out.resource.attributes["telemetry.sdk.language"] == "python"
    assert out.instrumentation_scope.version == "5.3.0"
    assert out.attributes["gen_ai.provider.name"] == "synthetic"
    assert out.attributes["gen_ai.operation.name"] == "chat"
    assert out.attributes["langfuse.observation.metadata.stream_complete"] == "false"
    assert out.attributes["langfuse.observation.metadata.stream_cancelled"] == "true"
    assert out.attributes["langfuse.trace.metadata.collection_mode"] == '"privacy"'
    assert "langfuse.observation.completion_start_time" in out.attributes
    for suffix in ("usage_details", "status_message", "cost_details"):
        assert "langfuse.observation." + suffix not in out.attributes


def test_projection_distinguishes_zero_and_untrusted_usage():
    from scripts.aivision_probe import project

    key = "langfuse.observation.usage_details"
    for value in ('{"input":true}', '{"total":-1}', '{"CANARY":5}', '{"output":"7"}', '[]'):
        assert key not in project(sample(**{key: value})).attributes
    attrs = project(sample(**{key: '{"input":0,"output":0,"total":0}'})).attributes
    assert json.loads(attrs[key]) == {"input": 0, "output": 0, "total": 0}
    assert attrs["gen_ai.usage.input_tokens"] == 0
    assert attrs["gen_ai.usage.output_tokens"] == 0


def test_gen_ai_counts_include_cache_and_reasoning_only_when_proven():
    from scripts.aivision_probe import project

    key = "langfuse.observation.usage_details"
    counts = {"input": 4, "input_cache_read": 2, "output": 2, "output_reasoning": 1, "total": 9}
    attrs = project(sample(**{key: json.dumps(counts)})).attributes
    assert json.loads(attrs[key]) == counts
    assert attrs["gen_ai.usage.input_tokens"] == 6
    assert attrs["gen_ai.usage.output_tokens"] == 3
    counts.pop("input_cache_read")
    partial = project(sample(**{key: json.dumps(counts)})).attributes
    assert "gen_ai.usage.input_tokens" not in partial


def test_projection_never_echoes_unknown_classifier_values():
    from scripts.aivision_probe import project

    out = project(sample(**{
        "langfuse.observation.model.name": "CANARY",
        "langfuse.observation.metadata.ls_provider": '"CANARY"',
        "langfuse.observation.completion_start_time": '"CANARY"',
    }))
    assert b"CANARY" not in encode_spans([out]).SerializeToString()
    assert "gen_ai.provider.name" not in out.attributes


@pytest.mark.parametrize("url", [
    "https://example.org", "http://127.0.0.1:15174@other",
    "http://127.0.0.1:15174/path", "http://127.0.0.1:65536",
])
def test_only_explicit_local_origin_allowed(url):
    from scripts.aivision_probe import check_origin

    with pytest.raises(ValueError):
        check_origin(url)
    check_origin("http://127.0.0.1:15174")


def test_input_text_cannot_claim_a_cancelled_generation():
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from scripts.aivision_probe import SanitizingSpanExporter

    target = InMemorySpanExporter()
    exporter = SanitizingSpanExporter(target)
    exporter.export([sample(**{"langfuse.observation.status_message": "probe-cancel"})])
    span, = target.get_finished_spans()
    assert "langfuse.observation.metadata.stream_cancelled" not in span.attributes
    assert span.status.description == "execution_error"


def test_command_reports_missing_config_names_without_echoing_values(tmp_path):
    import os
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-B", "-m", "scripts.aivision_probe", "--port", "15174",
         "--aiv", str(tmp_path / "absent")],
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path),
             "PYTHON_DOTENV_DISABLED": "1", "AIVISION_SPACE_KEY": "CANARY"},
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode != 0
    assert "AIVISION_AGENT_UUID" in result.stderr and "AIVISION_SPACE_ID" in result.stderr
    assert "CANARY" not in result.stdout + result.stderr
    assert str(tmp_path) not in result.stderr
