"""Exercise the fixed public-only graph with no SDK, exporter or provider."""

import asyncio
import os
import socket

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import ToolMessage
from langsmith import tracing_context
import pytest

from api.context import get_session_context
from scripts.aivision_loop_fixture import run_case


class CheckSequence(BaseCallbackHandler):
    """Check synthetic values in place. Retain only counters and call identities."""

    run_inline = True
    raise_error = True

    def __init__(self, expected):
        self.expected = expected
        self.searches = 0
        self.task = None
        self.search = None
        self.finished = False
        self.generations = 0
        self.starts = 0
        self.proposed_calls = 0

    def on_tool_start(self, serialized, input_str, *, inputs, run_id, **kwargs):
        self.starts += 1
        assert not self.finished
        if serialized["name"] == "task":
            assert self.task is None
            assert inputs["subagent_type"] == "network_search"
            self.task = run_id
        else:
            assert serialized["name"] == "internet_search"
            assert self.task is not None and self.search is None
            assert inputs == {"query": self.expected[self.searches]}
            self.search = run_id

    def on_tool_end(self, output, *, run_id, **kwargs):
        if run_id == self.task:
            assert self.search is None and self.searches == 3
            self.finished = True
        else:
            assert run_id == self.search
            assert isinstance(output, ToolMessage)
            assert output.status == "success" and output.content == "one match"
            self.search = None
            self.searches += 1

    def on_llm_end(self, response, **kwargs):
        self.generations += 1
        self.proposed_calls += len(response.generations[0][0].message.tool_calls)


@pytest.mark.parametrize("case,expected", [
    ("duplicate", ("sample-a",) * 3),
    ("progressing", ("sample-a", "sample-b", "sample-c")),
])
def test_serial_public_graph(case, expected, tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        raise AssertionError("unexpected network access")

    for key in tuple(os.environ):
        if key.startswith("MYSQL_"):
            monkeypatch.delenv(key)
    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    callback = CheckSequence(expected)
    previous = get_session_context()
    with tracing_context(enabled=False, parent=False):
        assert asyncio.run(run_case(
            case, callback, tmp_path, run_id="test-run", segment_id="test-segment"
        )) is None
    assert callback.finished and callback.searches == 3
    assert callback.proposed_calls == callback.starts == 4
    # No report is requested. The coordinator gets one report-correction turn.
    assert callback.generations == 7
    assert get_session_context() == previous
    assert not list(tmp_path.iterdir())


def test_unsupported_case_rejected_before_graph(tmp_path):
    with pytest.raises(ValueError, match="Unsupported"):
        asyncio.run(run_case("other", BaseCallbackHandler(), tmp_path,
                             run_id="test-run", segment_id="test-segment"))
    assert not list(tmp_path.iterdir())
