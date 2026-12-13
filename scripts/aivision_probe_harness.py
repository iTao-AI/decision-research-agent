"""Deterministic offline inputs for the Phase 0 AI Vision compatibility probe.

The caller owns the isolated process environment, tracing context, SDK callback,
segment root and transport. Only public Research graph code is exercised.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
import os
from pathlib import Path
import time
from uuid import UUID, uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from pydantic import Field

from agent.runtime_context import ResearchRuntimeContext
from api.context import reset_session_context, set_session_context

_QUESTION = "What is the public sample's status?"
_ANSWER = "The sample is ready."


class _StreamingCall(BaseCallbackHandler):
    """Track the one in-flight generation in this serial fixture via public callbacks."""

    run_inline = True
    run_id: UUID | None = None

    def on_llm_new_token(self, token, *, run_id, **kwargs):
        self.run_id = run_id

    def on_llm_end(self, response, **kwargs):
        self.run_id = None

    def on_llm_error(self, error, **kwargs):
        self.run_id = None


class _ProbeModel(BaseChatModel):
    """Exercise real streaming callbacks under the graph's default updates mode."""

    model_name: str = "dra-probe"
    zero: bool
    cancel_graph: Callable | None = Field(default=None, exclude=True)

    @property
    def _llm_type(self) -> str:
        return "synthetic"

    def _get_ls_params(self, **kwargs):
        return {"ls_provider": "synthetic", "ls_model_name": self.model_name}

    def bind_tools(self, tools, **kwargs):
        researcher = any(getattr(tool, "name", None) == "internet_search" for tool in tools)
        return self.bind(stream=True, researcher=researcher)

    def _generate(self, *args, **kwargs):
        raise AssertionError("The synthetic probe requires async streaming")

    async def _astream(self, messages, *, researcher, **kwargs) -> AsyncIterator[ChatGenerationChunk]:
        await asyncio.sleep(0.025)
        yield ChatGenerationChunk(message=AIMessageChunk(content="Checking"))
        if self.cancel_graph is not None:
            # Cancel the graph consumer only after the first token callback has run.
            self.cancel_graph("probe-cancel")
            await asyncio.sleep(5)
            raise AssertionError("Graph cancellation did not reach the model")

        previous = {msg.name for msg in messages if isinstance(msg, ToolMessage)}
        calls = []
        if researcher and "internet_search" not in previous:
            calls.append({"name": "internet_search", "args": {"query": _QUESTION}, "id": "search"})
        elif not researcher and "task" not in previous:
            calls.append({
                "name": "task",
                "args": {"description": _QUESTION, "subagent_type": "network_search"},
                "id": "delegate",
            })
        elif not researcher and "write_file" not in previous:
            calls.append({
                "name": "write_file",
                "args": {"file_path": "/workspace/research-report.md", "content": _ANSWER},
                "id": "report",
            })
        yield ChatGenerationChunk(message=AIMessageChunk(
            content="." if calls else ". " + _ANSWER,
            tool_calls=calls,
            usage_metadata={
                "input_tokens": 0 if self.zero else 3,
                "output_tokens": 0 if self.zero else 2,
                "total_tokens": 0 if self.zero else 5,
            },
            chunk_position="last",
        ))


async def run_case(
    case: str,
    callback: BaseCallbackHandler,
    workspace: Path,
    *,
    run_id: str | None = None,
    segment_id: str | None = None,
) -> None:
    """Run one isolated synthetic case, propagating cancellation to the caller."""
    if case not in {"normal", "slow", "cancel", "zero"}:
        raise ValueError("Unknown synthetic case")
    # The builder imports tools.mysql_tools even when no private tools are bound.
    if any(name.startswith("MYSQL_") for name in os.environ):
        raise RuntimeError("Start the probe in an isolated environment")
    from agent.deepagents_harness import build_generic_harness

    def search(query: str, **kwargs) -> str:
        if case == "slow":
            time.sleep(0.8)  # This synchronous tool runs in LangChain's worker thread.
        return _ANSWER

    streaming = _StreamingCall()

    async def consume() -> None:
        model = _ProbeModel(
            zero=case == "zero",
            cancel_graph=asyncio.current_task().cancel if case == "cancel" else None,
        )
        harness = build_generic_harness(
            model=model, network_search_override=search, public_only=True,
        )
        context = ResearchRuntimeContext(
            thread_id=uuid4().hex,
            run_id=run_id or uuid4().hex,
            segment_id=segment_id or uuid4().hex,
            profile_id="generic",
        )
        async for _ in harness.graph.astream(
            {"messages": [{"role": "user", "content": _QUESTION}]},
            config={
                "callbacks": [callback, streaming],
                "configurable": {"thread_id": context.thread_id},
            },
            context=context,
            subgraphs=True,
        ):
            pass

    workspace.mkdir(parents=True, exist_ok=True)
    token = set_session_context(str(workspace))
    try:
        await asyncio.create_task(consume())
    except asyncio.CancelledError as error:
        # langchain-core 1.4.8 may skip on_llm_error when the graph cancels
        # agenerate's gather. Close only a token-producing, unfinished call.
        if streaming.run_id is not None:
            try:
                callback.on_llm_error(error, run_id=streaming.run_id)
            except Exception as cleanup_error:
                raise error from cleanup_error
        raise
    finally:
        reset_session_context(token)
