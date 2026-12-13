"""Fixed offline search sequences. The caller owns isolation, authorization and tracing."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from agent.runtime_context import ResearchRuntimeContext
from api.context import reset_session_context, set_session_context

_CASES = {
    "duplicate": ("sample-a",) * 3,
    "progressing": ("sample-a", "sample-b", "sample-c"),
}


class _LoopModel(FakeMessagesListChatModel):
    """One fresh scripted model shared by coordinator and synchronous researcher."""

    model_name: str = "dra-probe"

    def _get_ls_params(self, **kwargs):
        return {"ls_provider": "synthetic", "ls_model_name": self.model_name}

    def bind_tools(self, tools, **kwargs):
        return self


def _call(name, call_id, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


async def run_case(
    case: str,
    callback: BaseCallbackHandler,
    workspace: Path,
    *,
    run_id: str,
    segment_id: str,
) -> None:
    """Run one delegation with three sequential, local search results."""
    if case not in _CASES:
        raise ValueError("Unsupported synthetic case")
    # The public builder also imports the database tool definitions at module load.
    if any(name.startswith("MYSQL_") for name in os.environ):
        raise RuntimeError("Use an isolated fixture environment")
    from agent.deepagents_harness import build_generic_harness

    queries = _CASES[case]
    model = _LoopModel(cache=False, responses=[
        _call("task", "delegate", description="Check samples", subagent_type="network_search"),
        *(_call("internet_search", f"search-{i}", query=q) for i, q in enumerate(queries)),
        AIMessage(content="Checked"),
        AIMessage(content="Done"),
        # CanonicalReportCompletionMiddleware requests one correction. End without
        # writing a report or cycling back to the initial delegation.
        AIMessage(content="Done"),
    ])
    completed = 0

    def search(query: str, **kwargs) -> str:
        nonlocal completed
        if completed >= len(queries) or query != queries[completed]:
            raise RuntimeError("Unexpected synthetic search")
        completed += 1
        return "one match"

    context = ResearchRuntimeContext(
        thread_id=uuid4().hex, run_id=run_id, segment_id=segment_id, profile_id="generic",
    )
    token = set_session_context(str(workspace))
    try:
        harness = build_generic_harness(
            public_only=True, model=model, network_search_override=search,
        )
        await harness.graph.ainvoke(
            {"messages": [{"role": "user", "content": "Check samples"}]},
            config={"callbacks": [callback], "configurable": {"thread_id": context.thread_id}},
            context=context,
        )
        if completed != len(queries):
            raise RuntimeError("Incomplete synthetic search sequence")
    finally:
        reset_session_context(token)
