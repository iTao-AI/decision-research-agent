"""Ordinary Research integration through LangGraph, SDK and actual OTLP HTTP."""
import asyncio
from importlib.util import module_from_spec, spec_from_file_location
import json
import logging
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

pytest.importorskip("langfuse")
from langchain_core.tracers.context import tracing_v2_enabled
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from scripts.aivision_probe_harness import _ProbeModel
from test_aivision_sanitizer import META, OBS, ROOT, attributes, decode, receiver


class OfflineModel(_ProbeModel):
    model_name: str = "deepseek-flash"

    def _get_ls_params(self, **kwargs):
        return {"ls_provider": "deepseek", "ls_model_name": self.model_name}


def setup_env(monkeypatch, origin):
    monkeypatch.setenv("DRA_TRACING_BACKEND", "aivision")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "offline-only")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "offline-only")
    monkeypatch.setenv("LANGFUSE_BASE_URL", origin)


def offline_entry(monkeypatch, tmp_path):
    # tests/conftest.py stubs the public module. Load its real source with an
    # offline model and a network-free subagent, keeping that stub untouched.
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    monkeypatch.setenv("DEEPSEEK_API_BASE", "http://127.0.0.1:1")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    from agent import llm
    from agent.deepagents_harness import build_generic_harness

    def search(query, **kwargs):
        return "CANARY_TOOL_RESULT"

    model = OfflineModel(zero=False)
    monkeypatch.setattr(llm, "model", model)
    spec = spec_from_file_location("offline_entry", Path(llm.__file__).with_name("main_agent.py"))
    entry = module_from_spec(spec)
    spec.loader.exec_module(entry)
    entry.project_root = tmp_path
    entry.main_agent = build_generic_harness(
        model=model, network_search_override=search, public_only=True,
    ).graph
    return entry


def spans(hits):
    return [s for hit in hits for scope in decode(hit).scope_spans for s in scope.spans]


def test_real_parallel_runs_ignore_outer_tracers(monkeypatch, tmp_path, caplog):
    from agent.aivision_tracing import aivision_tracing_session, active_runtime

    entry = offline_entry(monkeypatch, tmp_path)
    ids = ["run_" + uuid4().hex for _ in range(2)]
    client = MagicMock()
    client.tracing_queue = None
    outer = TracerProvider(shutdown_on_exit=False)
    original = trace.get_tracer_provider()

    async def execute(run):
        return await entry.run_deep_agent(
            "CANARY_QUESTION", "CANARY_THREAD", run_id=run, segment_id=run + "_seg_000",
        )

    async def parallel():
        return await asyncio.gather(*(execute(run) for run in ids))

    with receiver() as (origin, hits), tracing_v2_enabled(client=client):
        monkeypatch.delenv("DRA_TRACING_BACKEND", raising=False)
        asyncio.run(execute("run_" + uuid4().hex))
        assert client.create_run.called and client.update_run.called
        client.reset_mock()
        monkeypatch.setenv("DRA_TRACING_BACKEND", "none")
        asyncio.run(execute("run_" + uuid4().hex))
        assert not client.create_run.called and not client.update_run.called
        setup_env(monkeypatch, origin)
        caplog.set_level(logging.INFO, logger="agent.aivision_tracing")
        with outer.get_tracer("other").start_as_current_span("outer") as parent:
            with aivision_tracing_session() as runtime:
                assert runtime is not None and active_runtime() is runtime
                results = asyncio.run(parallel())
                assert all(not result.failure_kind for result in results)
            assert trace.get_current_span() is parent
        assert active_runtime() is None and trace.get_tracer_provider() is original
        assert not client.create_run.called and not client.update_run.called
        outer.shutdown()
    wire = spans(hits)
    roots = [s for s in wire if not s.parent_span_id]
    assert len(roots) == 2
    assert len({s.trace_id for s in wire}) == 2
    assert {json.loads(attributes(s)[META + "run_id"]) for s in roots} == set(ids)
    for root in roots:
        assert root.name == ROOT
        run = json.loads(attributes(root)[META + "run_id"])
        tree = [s for s in wire if s.trace_id == root.trace_id]
        assert {s.name for s in tree} >= {"chat.deepseek-flash", "task", "internet_search"}
        assert all(not s.parent_span_id or s.parent_span_id in {p.span_id for p in tree} for s in tree)
        assert all(json.loads(attributes(s)[META + "segment_id"]) == run + "_seg_000" for s in tree)
        assert run in caplog.text and root.trace_id.hex() in caplog.text
        assert any(OBS + "usage_details" in attributes(s) for s in tree)
    assert "CANARY" not in "".join(r.message for r in caplog.records if r.name == "agent.aivision_tracing")


def test_non_lifespan_warns_once_and_never_exports(monkeypatch, tmp_path, caplog):
    from agent import aivision_tracing as tracing

    entry = offline_entry(monkeypatch, tmp_path)
    monkeypatch.setattr(tracing, "_warned", False)
    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        for _ in range(2):
            asyncio.run(entry.run_deep_agent("synthetic", "CANARY_THREAD"))
    warnings = [r.message for r in caplog.records if "aivision_runtime_inactive" in r.message]
    assert len(warnings) == 1 and not hits
    assert set(json.loads(warnings[0])) == {"code", "offending_vars", "why", "fix"}


def test_repeated_lifespan_and_cancel_without_end_callback(monkeypatch, tmp_path):
    from agent.aivision_tracing import aivision_tracing_session
    from agent.deepagents_harness import build_generic_harness
    from agent.run_result import OutcomeBox

    entry = offline_entry(monkeypatch, tmp_path)

    async def cancel():
        model = OfflineModel(zero=False, cancel_graph=asyncio.current_task().cancel)
        entry.main_agent = build_generic_harness(model=model, public_only=True).graph
        box = OutcomeBox()
        with pytest.raises(asyncio.CancelledError, match="probe-cancel"):
            await entry.run_deep_agent("CANARY_QUESTION", "CANARY_THREAD", outcome_box=box)
        assert box.latest().failure_kind == "cancelled"

    for _ in range(2):
        with receiver() as (url, hits):
            setup_env(monkeypatch, url)
            with aivision_tracing_session():
                asyncio.run(cancel())
        tree = spans(hits)
        root, = [s for s in tree if not s.parent_span_id]
        generation, = [s for s in tree if attributes(s)[OBS + "type"] == "generation"]
        attrs = attributes(generation)
        assert attrs[OBS + "level"] == "ERROR"
        assert json.loads(attrs[OBS + "metadata.stream_cancelled"]) is True
        assert json.loads(attrs[OBS + "metadata.stream_complete"]) is False
        assert generation.end_time_unix_nano <= root.end_time_unix_nano


@pytest.mark.parametrize("failure", ["503", "timeout", "refused"])
def test_collector_failure_preserves_persisted_run_and_evidence(failure, monkeypatch, tmp_path):
    from contextlib import ExitStack
    from threading import Event

    from agent import aivision_sanitizer
    from agent.aivision_tracing import aivision_tracing_session
    from agent.research import EvidenceEntry
    from api import server
    from api.research_execution_service import ResearchExecutionService
    from api.run_repository import create_run, get_run
    from tests.integration.test_run_api import _run_v2_with_dispatch

    fault = RuntimeError("CANARY_FAILURE")

    class FailingHarness:
        async def execute(self, request, *, runtime_context, observer):
            observer.accumulator.evidence_entries.append(EvidenceEntry(
                thread_id=request.thread_id, query_text=request.query,
                subagent_name="network_search", tool_name="internet_search",
                source_url="https://example.com/source", source_identity="https://example.com/source",
                snippet="CANARY_PARTIAL", evidence_fingerprint="partial-result",
            ))
            raise fault

    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(tmp_path / "run.sqlite"))
    monkeypatch.setattr(aivision_sanitizer, "_TIMEOUT_SECONDS", 0.15)
    service = ResearchExecutionService(harness=FailingHarness(), project_root=tmp_path)
    monkeypatch.setattr(server, "run_deep_agent", service.execute)
    created = create_run(thread_id="CANARY_THREAD", query="CANARY_QUERY")
    with ExitStack() as stack:
        gate = Event() if failure == "timeout" else None
        origin, hits = stack.enter_context(receiver(status=503, wait=gate))
        if failure == "refused":
            stack.close()
        setup_env(monkeypatch, origin)
        with aivision_tracing_session() as runtime:
            with pytest.raises(RuntimeError) as raised:
                asyncio.run(_run_v2_with_dispatch(
                    server, run_id=created["run_id"], outcome_box=server.OutcomeBox(),
                ))
            assert raised.value is fault
        if gate:
            gate.set()
        assert len(hits) == (0 if failure == "refused" else 1)
        assert runtime.exporter.dropped_count == 1
        if hits:
            assert spans(hits)[0].name == ROOT
    saved = get_run(run_id=created["run_id"])
    assert saved["execution_status"] == "failed"
    assert saved["segments"][0]["status"] == "failed"
    assert [e["evidence_fingerprint"] for e in saved["evidence"]] == ["partial-result"]
    assert saved["failure_cause"]["phase"] == "execution"
    assert saved["failure_cause"]["code"] == "execution_error"
    assert "CANARY" not in str(saved["failure_cause"])


def test_invalid_backend_fails_before_application_startup(monkeypatch):
    from api import server
    from agent.aivision_tracing import AIVisionConfigError

    async def start():
        async with server.app.router.lifespan_context(server.app):
            pytest.fail("invalid tracing settings admitted the application")

    setup_env(monkeypatch, "http://127.0.0.1:1")
    monkeypatch.setenv("LANGSMITH_TRACING_V2", "true")
    with pytest.raises(AIVisionConfigError) as error:
        asyncio.run(start())
    assert json.loads(str(error.value))["offending_vars"] == ["LANGSMITH_TRACING_V2"]


def test_profile_allowlist_and_injected_runtime_stop(monkeypatch, tmp_path):
    from agent.aivision_tracing import aivision_tracing_session
    from api.research_execution_service import ResearchExecutionService

    class InspectHarness:
        async def execute(self, request, *, runtime_context, observer):
            observed.append((request.profile_id, len(observer.callbacks())))
            return observer.snapshot_outcome()

    observed = []
    allowed = {"generic", "generic-strict-citation", "generic-evidence-report", "talent-hiring-signal"}
    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        with aivision_tracing_session() as runtime:
            service = ResearchExecutionService(
                harness=InspectHarness(), project_root=tmp_path, tracing_runtime=runtime,
            )
            for profile in sorted(allowed | {"CANARY_NOT_RESEARCH"}):
                asyncio.run(service.execute("synthetic", "CANARY_THREAD", profile_id=profile))
            runtime.stop_admission()
            asyncio.run(service.execute("synthetic", "CANARY_THREAD"))
    assert observed == [
        (profile, 2 if profile in allowed else 1)
        for profile in sorted(allowed | {"CANARY_NOT_RESEARCH"})
    ] + [("generic", 1)]
    roots = spans(hits)
    assert len(roots) == len(allowed)
    assert {json.loads(attributes(s)[META + "profile_id"]) for s in roots} == allowed


def test_ambient_otel_limits_cannot_truncate_correlation(monkeypatch, tmp_path, caplog):
    from agent.aivision_tracing import aivision_tracing_session

    entry = offline_entry(monkeypatch, tmp_path)
    for key in ("OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT", "OTEL_ATTRIBUTE_COUNT_LIMIT",
                "OTEL_SPAN_ATTRIBUTE_VALUE_LENGTH_LIMIT", "OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT"):
        monkeypatch.setenv(key, "2")
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "CANARY_INVALID_RESOURCE")
    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        with aivision_tracing_session() as runtime:
            asyncio.run(entry.run_deep_agent("synthetic", "synthetic"))
    assert "CANARY_INVALID_RESOURCE" not in caplog.text
    assert runtime.exporter.dropped_count == 0
    assert len([s for s in spans(hits) if not s.parent_span_id]) == 1


@pytest.mark.parametrize("as_manager", [True, False])
def test_ambient_runnable_cannot_observe_or_relabel_research(monkeypatch, tmp_path, as_manager):
    from langchain_core.callbacks import AsyncCallbackManager, BaseCallbackHandler
    from langchain_core.runnables.config import var_child_runnable_config
    from agent.aivision_tracing import aivision_tracing_session

    class Spy(BaseCallbackHandler):
        calls = 0

        def on_chat_model_start(self, *args, **kwargs):
            self.calls += 1

    entry = offline_entry(monkeypatch, tmp_path)
    spy = Spy()
    run = "run_" + uuid4().hex
    foreign = "run_" + "9" * 32
    inherited = {
        "callbacks": AsyncCallbackManager([spy], [spy]) if as_manager else [spy],
        "metadata": {"run_id": foreign, "segment_id": foreign + "_seg_000"},
    }

    async def invoke():
        token = var_child_runnable_config.set(inherited)
        try:
            await entry.run_deep_agent("synthetic", "synthetic", run_id=run, segment_id=run + "_seg_000")
            assert var_child_runnable_config.get() is inherited
        finally:
            var_child_runnable_config.reset(token)

    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        with aivision_tracing_session():
            asyncio.run(invoke())
    assert spy.calls == 0
    assert {json.loads(attributes(s)[META + "run_id"]) for s in spans(hits)} == {run}


def test_busy_sdk_registry_cannot_extend_drain(monkeypatch):
    import threading
    import time
    from langfuse._client.resource_manager import LangfuseResourceManager
    from agent.aivision_tracing import aivision_tracing_session

    held, release, closed = threading.Event(), threading.Event(), threading.Event()

    def occupy_registry():
        with LangfuseResourceManager._lock:
            held.set()
            release.wait(1.5)

    setup_env(monkeypatch, "http://127.0.0.1:1")
    monkeypatch.setenv("DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS", "0.05")
    with aivision_tracing_session() as runtime:
        original = runtime.provider.shutdown

        def shutdown():
            original()
            closed.set()

        monkeypatch.setattr(runtime.provider, "shutdown", shutdown)
        other = threading.Thread(target=occupy_registry, daemon=True)
        other.start()
        assert held.wait(1)
        started = time.monotonic()
    elapsed = time.monotonic() - started
    release.set()
    other.join(2)
    assert closed.wait(2)
    assert elapsed < 0.35


@pytest.mark.parametrize("edge", ["on_chat_model_start", "on_llm_end"])
def test_cancellation_at_sdk_callback_boundary(monkeypatch, tmp_path, edge):
    from threading import get_ident
    from agent._aivision_callback import ResearchCallback
    from agent.aivision_tracing import aivision_tracing_session

    entry = offline_entry(monkeypatch, tmp_path)
    original = getattr(ResearchCallback, edge)
    calls = []

    async def invoke():
        loop, task = asyncio.get_running_loop(), asyncio.current_task()

        def cancel_at_callback(self, *args, **kwargs):
            calls.append(get_ident())
            loop.call_soon_threadsafe(task.cancel, "callback-boundary")
            return original(self, *args, **kwargs)

        monkeypatch.setattr(ResearchCallback, edge, cancel_at_callback)
        with pytest.raises(asyncio.CancelledError, match="callback-boundary"):
            await entry.run_deep_agent("synthetic", "synthetic")

    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        with aivision_tracing_session() as runtime:
            asyncio.run(invoke())
    assert calls == [get_ident()]  # No orphan callback in the default executor.
    tree = spans(hits)
    root, = [s for s in tree if not s.parent_span_id]
    generation, = [s for s in tree if attributes(s)[OBS + "type"] == "generation"]
    assert generation.end_time_unix_nano <= root.end_time_unix_nano
    if edge == "on_chat_model_start":
        assert attributes(generation)[OBS + "metadata.stream_cancelled"] == "true"
    assert runtime.exporter.dropped_count == 0
