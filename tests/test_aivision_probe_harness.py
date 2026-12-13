"""Provider-free Phase 0 checks against the optional SDK, without OTLP transport."""
import asyncio
from datetime import datetime
import json
import os
from uuid import uuid4

from langsmith import tracing_context
import pytest


@pytest.fixture(scope="module")
def sdk():
    langfuse = pytest.importorskip("langfuse")
    from langfuse._client.resource_manager import LangfuseResourceManager
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from scripts.aivision_probe_harness import run_case

    exporter = InMemorySpanExporter()
    key = f"pk-probe-{uuid4().hex}"
    provider = TracerProvider(shutdown_on_exit=False)
    client = langfuse.Langfuse(
        base_url="http://127.0.0.1:1",
        public_key=key,
        secret_key="test-only",
        tracer_provider=provider,
        span_exporter=exporter,
    )
    try:
        yield run_case, client, key, exporter
    finally:
        client.shutdown()
        provider.shutdown()
        # shutdown() leaves the singleton registered in 5.3.0.
        LangfuseResourceManager._instances.pop(key, None)


@pytest.mark.parametrize("case", ["normal", "slow", "cancel", "zero"])
def test_synthetic_graph_callbacks(sdk, case, tmp_path, monkeypatch):
    from langfuse.langchain import CallbackHandler

    for name in tuple(os.environ):
        if name.startswith("MYSQL_"):
            monkeypatch.delenv(name)
    run_case, client, key, exporter = sdk
    callback = CallbackHandler(public_key=key)
    errors = []
    original_error = callback.on_llm_error

    def record_error(error, **kwargs):
        errors.append(error)
        original_error(error, **kwargs)

    monkeypatch.setattr(callback, "on_llm_error", record_error)
    exporter.clear()
    execution = run_case(case, callback, tmp_path, run_id="probe-run", segment_id="probe-segment")
    with tracing_context(enabled=False, parent=False), client.start_as_current_observation(
        name="dra.research_segment", as_type="span"
    ):
        if case == "cancel":
            with pytest.raises(asyncio.CancelledError, match="probe-cancel") as cancelled:
                asyncio.run(execution)
            assert errors == [cancelled.value]
        else:
            asyncio.run(execution)
            assert not errors
    client.flush()
    spans = exporter.get_finished_spans()
    assert [s.name for s in spans if s.parent is None] == ["dra.research_segment"]
    ids = {span.context.span_id for span in spans}
    assert all(s.parent is None or s.parent.span_id in ids for s in spans)
    assert not callback._runs
    generations = [
        s for s in spans if s.attributes.get("langfuse.observation.type") == "generation"
    ]
    assert len(generations) == (1 if case == "cancel" else 5)
    for span in generations:
        attrs = span.attributes
        assert attrs["langfuse.observation.model.name"] == "dra-probe"
        assert json.loads(attrs["langfuse.observation.metadata.ls_provider"]) == "synthetic"
        first_token = datetime.fromisoformat(json.loads(
            attrs["langfuse.observation.completion_start_time"]
        )).timestamp()
        assert span.start_time / 1e9 < first_token <= span.end_time / 1e9
        if case == "cancel":
            assert attrs["langfuse.observation.level"] == "ERROR"
            assert "langfuse.observation.usage_details" not in attrs
        else:
            usage = json.loads(attrs["langfuse.observation.usage_details"])
            assert usage == (
                {"input": 0, "output": 0, "total": 0}
                if case == "zero" else {"input": 3, "output": 2, "total": 5}
            )
    if case != "cancel":
        tools = [s for s in spans if s.attributes.get("langfuse.observation.type") == "tool"]
        assert sorted(s.name for s in tools) == ["internet_search", "task", "write_file"]
        searches = [s for s in tools if s.name == "internet_search"]
        assert len(searches) == 1
        if case == "slow":
            assert searches[0].end_time - searches[0].start_time >= 790_000_000
