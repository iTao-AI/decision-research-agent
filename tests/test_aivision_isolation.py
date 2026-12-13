"""Verify Tier 3 against the same real OTLP listener as ordinary Research."""
import asyncio
from pathlib import Path
import subprocess
import sys

import pytest


def _public_process():
    """Fresh interpreter: deployment mode is fixed when agent.llm imports."""
    try:
        from agent import llm
    except RuntimeError as error:
        assert str(error) == "public_research_configuration_invalid"
        assert "langfuse" not in sys.modules
        print("public-rejected-before-sdk")
        return

    from agent.aivision_tracing import aivision_tracing_session
    from agent.deepagents_harness import build_generic_harness
    from langchain_core.callbacks import BaseCallbackHandler
    from langchain_core.runnables.config import set_config_context
    from scripts.aivision_probe_harness import _ProbeModel

    assert llm.PUBLIC_RESEARCH_ENABLED
    llm.model = _ProbeModel(zero=False)
    from agent import main_agent

    main_agent.project_root = Path.cwd()
    main_agent.main_agent = build_generic_harness(
        model=llm.model, public_only=True, network_search_override=lambda query, **kwargs: "synthetic",
    ).graph
    class AmbientCallback(BaseCallbackHandler):
        calls = 0

        def on_chat_model_start(self, *args, **kwargs):
            self.calls += 1

    spy = AmbientCallback()
    with aivision_tracing_session() as runtime, set_config_context({"callbacks": [spy]}) as ctx:
        assert runtime is None
        result = ctx.run(asyncio.run, main_agent.run_deep_agent("Synthetic question", "public"))
        assert not result.failure_kind and result.report_candidate is not None
        assert spy.calls == 0
    assert "langfuse" not in sys.modules
    print("public-completed-without-sdk")


if __name__ == "__main__":
    _public_process()
    sys.exit(0)


pytest.importorskip("langfuse")
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage
from opentelemetry.sdk.trace import SpanProcessor

from agent.aivision_tracing import aivision_tracing_session
from test_aivision_runtime import offline_entry, setup_env, spans
from test_aivision_sanitizer import ROOT, receiver
from test_fieldwork_diagnosis_runtime import SOURCES, ScriptedModel, call, options, proposal


class CountStarts(SpanProcessor):
    """Count even spans which the privacy projection might drop. Retain no content."""
    starts = 0

    def on_start(self, span, parent_context=None):
        self.starts += 1


async def _finalize(control):
    from dataclasses import replace
    from agent.research import EvidenceEntry
    from api.run_result_service import build_generic_result_artifact
    from api.strict_citation_finalization import (
        invoke_prepared_strict_citation, prepare_strict_citation,
    )

    assert control.report_candidate is not None
    outcome = replace(
        control, profile_id="generic-strict-citation",
        evidence_entries=[EvidenceEntry(
            thread_id=control.thread_id, query_text=control.query, subagent_name="network_search",
            tool_name="internet_search", source_url="https://example.com/source", snippet="Fixture",
        )],
    )
    prepared = prepare_strict_citation(
        outcome=outcome, initial_artifact=build_generic_result_artifact(outcome),
    )
    # Use the framework's actual ainvoke and callback dispatch.
    result = await invoke_prepared_strict_citation(
        prepared=prepared, chat_model=FakeListChatModel(
            responses=['{"placements":[{"target_id":"t001","source_id":"s001"}]}'],
        ),
    )
    assert result.evidence_entries[0].citation_status == "cited"
    assert "[Source](<https://example.com/source>)" in result.artifact["content"]


async def _diagnose():
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    reference = {"material_id": "memo-v1", "anchor": "p-1"}
    model = ScriptedModel(steps=[
        lambda _: AIMessage(content="", tool_calls=[call("read_source", reference, "read")]),
        lambda _: proposal([reference]),
    ])
    result = await DiagnosisRunner(model, destination="local:fixture").run(
        "Synthetic question", SOURCES, **options(),
    )
    assert result["citations"] == [reference]
    assert result["runtime"]["model_calls"] == 2 and result["runtime"]["tool_calls"] == 1


def test_finalizer_and_diagnosis_do_not_start_or_export_spans(monkeypatch, tmp_path):
    entry = offline_entry(monkeypatch, tmp_path)
    with receiver() as (origin, hits):
        setup_env(monkeypatch, origin)
        with aivision_tracing_session() as runtime:
            counter = CountStarts()
            runtime.provider.add_span_processor(counter)
            result = asyncio.run(entry.run_deep_agent("Synthetic question", "control"))
            assert not result.failure_kind
            runtime.client.flush()
            roots = [span for span in spans(hits) if not span.parent_span_id]
            assert len(roots) == 1 and roots[0].name == ROOT
            assert counter.starts > 1
            baseline = counter.starts, len(hits)
            for invoke in (lambda: _finalize(result), _diagnose):
                asyncio.run(invoke())
                runtime.client.flush()
                assert (counter.starts, len(hits)) == baseline
        assert (counter.starts, len(hits)) == baseline


def test_public_deployment_checks_before_sdk_and_runs_without_export(tmp_path):
    env = {
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "PYTHON_DOTENV_DISABLED": "1", "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(tmp_path),
        "DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH": "true",
        "DECISION_RESEARCH_AGENT_DB_PATH": str(tmp_path / "public.db"),
        "LLM_MODEL": "synthetic-model", "LLM_FALLBACK_MODEL": "disabled",
        "OPENAI_API_KEY": "fixture", "TAVILY_API_KEY": "fixture",
        "DRA_TRACING_BACKEND": "none", "LANGFUSE_TRACING_ENABLED": "false",
    }
    with receiver() as (origin, hits):
        env["OPENAI_BASE_URL"] = origin + "/v1"
        for extra in (
            {"LANGFUSE_TRACING_ENABLED": "true"},
            {"LANGFUSE_SECRET_KEY": "false"},
            {"DRA_TRACING_BACKEND": "aivision", "LANGFUSE_BASE_URL": origin,
             "LANGFUSE_PUBLIC_KEY": "fixture", "LANGFUSE_SECRET_KEY": "fixture",
             "LANGFUSE_TRACING_ENABLED": "true"},
            {},
        ):
            process = subprocess.run(
                [sys.executable, str(Path(__file__).resolve())],
                cwd=tmp_path, env={**env, **extra}, capture_output=True, text=True, timeout=30,
            )
            assert process.returncode == 0, process.stderr
            expected = "public-rejected-before-sdk" if extra else "public-completed-without-sdk"
            assert expected in process.stdout
            assert hits == []
