"""Fresh interpreter for test_aivision_shutdown, including real SDK exit hooks."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import threading
import time

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langfuse import propagate_attributes

from agent import llm
from agent.aivision_tracing import active_runtime
from api.run_execution_writer_lock import RunExecutionWriter

RUN = "run_" + "1" * 32
PROBE = "run_" + "2" * 32


class StreamingModel(BaseChatModel):
    model_name: str = "deepseek-flash"
    streaming_started: asyncio.Event

    @property
    def _llm_type(self):
        return "deepseek"

    def _get_ls_params(self, **kwargs):
        return {"ls_provider": "deepseek", "ls_model_name": self.model_name}

    def bind_tools(self, tools, **kwargs):
        return self.bind(stream=True)

    def _generate(self, *args, **kwargs):
        raise AssertionError("expected async streaming")

    async def _astream(self, messages, **kwargs):
        yield ChatGenerationChunk(message=AIMessageChunk(content="first token"))
        # LangChain has dispatched the token callback before requesting the next chunk.
        self.streaming_started.set()
        await asyncio.Event().wait()


def instrument_business(server, case, events):
    close = server.close_tracked_task_admission
    release = RunExecutionWriter.release

    def admission():
        assert active_runtime() is None
        events["admission"] = time.monotonic()
        close()

    def release_writer(writer):
        release(writer)
        assert not writer.held and "release" not in events
        events["release"] = time.monotonic()

    server.close_tracked_task_admission = admission
    RunExecutionWriter.release = release_writer
    if case in ("worker", "primary"):
        run_forever = server.RunDispatchWorker.run_forever

        async def fail_worker(worker):
            await run_forever(worker)
            events["worker_failure"] = time.monotonic()
            raise ValueError("dispatch failed during shutdown")

        server.RunDispatchWorker.run_forever = fail_worker
    elif case == "drain":
        drain = server.drain_tracked_tasks

        async def fail_drain():
            await drain()
            raise ValueError("drain failed during shutdown")

        server.drain_tracked_tasks = fail_drain


def probe_span(client):
    with propagate_attributes(metadata={
        "run_id": PROBE, "segment_id": PROBE + "_seg_000",
        "profile_id": "generic", "collection_mode": "privacy",
    }):
        return client.start_observation(name="dra.research_segment")


async def occupy_sender(client):
    # Start one real POST *before* shutdown. Its socket timeout is longer than
    # the shutdown budget, so an executor or exit-hook join is observable.
    probe_span(client).end()
    sender = threading.Thread(target=client.flush, daemon=True)
    sender.start()
    async with asyncio.timeout(5):
        while not Path("receiving").exists():
            await asyncio.sleep(0.01)
    return sender


def instrument_cleanup(runtime, fault, events, late):
    def observe(target, method, label):
        original = getattr(target, method)

        def cleanup(*args, **kwargs):
            events[label] = time.monotonic()
            if label == "flush" and late is not None:
                late.end()
            if fault in (label, "all"):
                raise RuntimeError("private-sdk-failure")
            return original(*args, **kwargs)

        setattr(target, method, cleanup)

    observe(runtime.client, "flush", "flush")
    observe(runtime.client, "shutdown", "shutdown")
    observe(runtime.provider, "shutdown", "provider")


async def main(case, fault):
    started = asyncio.Event()
    llm.model = StreamingModel(streaming_started=started)
    from api import server

    server.main_agent_module.project_root = Path.cwd()
    server.output_dir = Path.cwd() / "output"
    outcome = server.OutcomeBox()
    events = {}
    instrument_business(server, case, events)
    owner = asyncio.current_task()
    primary = LookupError("primary business exception")

    async def run():
        try:
            await server.run_deep_agent(
                "synthetic", "shutdown-test", run_id=RUN,
                segment_id=RUN + "_seg_000", outcome_box=outcome,
            )
        except asyncio.CancelledError:
            events["cancelled"] = time.monotonic()
            raise

    try:
        async with server.app.router.lifespan_context(server.app):
            runtime = active_runtime()
            assert runtime is not None
            task = server.create_tracked_task(
                run(), task_id=RUN,
                on_cancel=(lambda _: owner.cancel()) if case == "cancel" else None,
            )
            await asyncio.wait_for(started.wait(), timeout=5)
            assert not task.done()
            if case in ("blocked", "resume"):
                sender = await occupy_sender(runtime.client)
            # The same valid control that reached HTTP above must not enqueue
            # if its span ends inside the SDK flush, after the freeze.
            late = probe_span(runtime.client) if case == "healthy" else None
            instrument_cleanup(runtime, fault, events, late)
            if case == "primary":
                raise primary
    except asyncio.CancelledError:
        assert case == "cancel"
    except LookupError as exc:
        assert case == "primary" and exc is primary
    except RuntimeError as exc:
        assert case in ("worker", "drain") and exc.args == ("run_execution_shutdown_unavailable",)
    else:
        assert case not in ("worker", "drain", "cancel", "primary")
    events["return"] = time.monotonic()
    assert active_runtime() is None and server.tracked_task_registry_is_empty()
    assert task.cancelled()
    assert outcome.latest().failure_kind == "cancelled"
    assert outcome.latest().cancellation_state == "cancelled"
    if case == "resume":
        # Release the first POST after expiry, then let both the SDK and its
        # exit hooks try to flush any remaining batches.
        Path("resume").touch()
        sender.join(timeout=2)
        assert not sender.is_alive()
        runtime.provider.force_flush()
    print(json.dumps(events), flush=True)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
