from collections.abc import Callable
import json

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tracers.context import collect_runs, tracing_v2_enabled
from langsmith import Client
import pytest


SKILL = "/skills/opportunity-diagnosis/SKILL.md"
SOURCES = [
    {
        "id": "memo-v1",
        "kind": "text",
        "title": "Dispatch observations",
        "anchors": ["p-1"],
        "columns": [],
        "version": 1,
        "active": True,
        "replaces": None,
    },
    {
        "id": "records-v1",
        "kind": "csv",
        "title": "Wait sample",
        "anchors": ["row-1", "row-2"],
        "columns": ["wait_minutes"],
        "version": 1,
        "active": True,
        "replaces": None,
    },
]


class ScriptedModel(BaseChatModel):
    steps: list[Callable]
    rounds: int = 0
    tools: set[str] = set()
    # A deliberately small advertised context exercises the no-summary policy.
    profile: dict = {"max_input_tokens": 480}

    @property
    def _llm_type(self):
        return "scripted-diagnosis-test"

    def bind_tools(self, tools, **kwargs):
        self.tools = {tool.name for tool in tools}
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.rounds += 1
        response = self.steps[self.rounds - 1](messages)
        response.usage_metadata = {
            "input_tokens": 120,
            "output_tokens": 18,
            "total_tokens": 138,
        }
        return ChatResult(generations=[ChatGeneration(message=response)])


def call(name, args, suffix):
    return {"name": name, "args": args, "id": f"call-{suffix}"}


def proposal(citations):
    return AIMessage(
        content="",
        tool_calls=[call("DiagnosisProposal", {
            "recommendation": "Test an earlier pickup cutoff.",
            "rationale": "The sample and dispatch account point to batching.",
            "alternatives": "Add an extra pickup.",
            "test": "Measure both missed and timely dispatches on a pilot shift.",
            "change_notes": "Retain the existing review step.",
            "citations": citations,
            "public_question": None,
        }, "proposal")],
    )


def options(**override):
    return {
        "human_draft": None,
        "prior_proposal": None,
        "check_access": lambda: None,
        "read_source": lambda material_id, anchor: {
            "material_id": material_id, "anchor": anchor, "text": "Pickup waits for a batch.",
        },
        "calculate": lambda material_id, column, operation: {
            "material_id": material_id, "anchor": "calc-mean-0", "rows": [7, 11], "value": 9,
        },
        **override,
    }

@pytest.mark.asyncio
@pytest.mark.parametrize("already_read", [True, False])
async def test_business_discovery_uses_native_structure_and_only_visible_evidence(already_read):
    from fieldwork.diagnosis_runtime import DiagnosisFailure, DiagnosisRunner

    reference = {"material_id": "memo-v1", "anchor": "p-1"}
    read = call("read_source", reference, "source")
    bundle = {
        "world_model": {
            "suggested_title": "Pickup operations", "summary": "Establish where scheduling stops.",
            "entities": [], "edges": [],
            "nodes": [{"id": "pickup", "order": 1, "title": "Late pickup",
                       "status": "verified", "citations": [reference]}],
            "hypotheses": [{"id": "dispatch", "statement": "A cutoff may explain missed pickups.",
                            "disconfirming_check": "Check whether late orders were ready before the cutoff."}],
        },
        "interview_kit": {"groups": [{
            "id": "dispatch", "stakeholder_role": "Shift dispatcher", "target_node_ids": ["pickup"],
            "questions": [{"id": "last-pickup", "text": "Who received the last exception?",
                           "why_it_matters": "Separate missed ownership from late preparation."}],
        }]},
    }

    def first(messages):
        instruction = messages[0].text
        assert "BusinessDiscovery" in instruction
        assert "Lead the summary with the next decision" in instruction
        assert "competing explanations" in instruction
        assert "which earlier judgment changes" in instruction
        data = json.loads(messages[-1].text)
        assert "current_human_draft" not in data
        assert data["question"] == "Prepare a discovery visit."
        brief = data["working_brief"]
        assert "decision" in brief and "what would change" in brief
        assert "node IDs" in brief and "evidence already read" in brief
        assert data["earlier_candidate"] == (bundle if already_read else None)
        assert data["authorized_materials"][0]["id"] == "memo-v1"
        return AIMessage(content="", tool_calls=[read] if already_read else [read, call("BusinessDiscovery", bundle, "combined")])

    def finish(messages):
        assert messages[-1].name == "read_source"
        assert "Pickup waits for a batch." in messages[-1].text
        return AIMessage(content="", tool_calls=[call("BusinessDiscovery", bundle, "result")])

    model = ScriptedModel(steps=[first, finish])
    runner = DiagnosisRunner(model, destination="private.example / test-model")
    available = options()
    evidence_tools = {key: available[key] for key in ("read_source", "calculate", "check_access")}
    if already_read:
        result = await runner.synthesize("Prepare a discovery visit.", SOURCES, bundle, **evidence_tools)
        assert result["observed_citations"] == [reference]
        assert result["interview_kit"]["groups"][0]["completed"] is False
        assert result["runtime"]["model_calls"] == 2
        assert model.tools == {"read_file", "read_source", "calculate", "BusinessDiscovery"}
    else:
        with pytest.raises(DiagnosisFailure, match="diagnosis_citation_unobserved"):
            await runner.synthesize("Prepare a discovery visit.", SOURCES, None, **evidence_tools)


@pytest.mark.asyncio
async def test_discovery_schema_repair_names_invalid_fields_without_echoing_values():
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    reference = {"material_id": "memo-v1", "anchor": "p-1"}
    node = {"id": "pickup", "order": 1, "title": "Pickup timing",
            "status": "verified", "citations": [reference]}
    world = {"suggested_title": "Pickup operations", "summary": "Find the handoff delay.",
             "entities": [], "edges": [], "nodes": [node], "hypotheses": []}
    bundle = {"world_model": world, "interview_kit": {"groups": []}}
    bad_bundle = {**bundle, "world_model": {**world, "nodes": [
        {**node, "summary": "Value that must not be echoed", "unknown-secret-key": "Another private value"},
    ]}}

    def revise(messages):
        feedback = messages[-1]
        assert isinstance(feedback, ToolMessage) and feedback.name == "BusinessDiscovery"
        assert "world_model.nodes.0.summary" in feedback.text
        assert "remove this field" in feedback.text
        assert "world_model.nodes.0.<unexpected key>" in feedback.text
        assert "unknown-secret-key" not in feedback.text
        assert "Value that must not be echoed" not in feedback.text
        assert "Another private value" not in feedback.text
        return AIMessage(content="", tool_calls=[call("BusinessDiscovery", bundle, "corrected")])

    model = ScriptedModel(steps=[
        lambda _: AIMessage(content="", tool_calls=[call("read_source", reference, "source")]),
        lambda _: AIMessage(content="", tool_calls=[call("BusinessDiscovery", bad_bundle, "invalid")]),
        revise,
    ])
    runner = DiagnosisRunner(model, destination="local:scripted")
    available = options()
    evidence_tools = {key: available[key] for key in ("read_source", "calculate", "check_access")}
    output = await runner.synthesize("Prepare a discovery visit.", SOURCES, None, **evidence_tools)
    assert output["world_model"] == {**world, "nodes": [
        {**node, "owner": None, "system_ids": [], "metric_summary": None, "unknowns": []},
    ]}
    assert output["observed_citations"] == [reference]
    assert output["runtime"]["model_calls"] == 3


@pytest.mark.asyncio
async def test_diagnosis_reads_original_skill_and_grounded_evidence_through_native_tools(monkeypatch):
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    # Turn on tracing as an operator might for ordinary DRA. Inject a client
    # factory that records attempted trace creation without making a request.
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    tracer_runs = []
    for method in ("create_run", "update_run"):
        monkeypatch.setattr(Client, method, lambda *args, **kwargs: tracer_runs.append(1))

    def read_skill(messages):
        assert SKILL in messages[0].text
        assert "lead with the next decision" in messages[0].text
        assert "what changes and what still holds" in messages[0].text
        assert "Use when an investigation has produced project records" in messages[0].text
        assert "Personal note for this diagnosis." in messages[-1].text
        assert "Earlier test only counted completed cases." in messages[-1].text
        return AIMessage(content="", tool_calls=[
            call("read_file", {"file_path": SKILL}, "skill"),
        ])

    def read_records(messages):
        skill_response = messages[-1]
        assert isinstance(skill_response, ToolMessage)
        assert "Diagnose the competing explanations" in skill_response.text
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "memo"),
            call("calculate", {
                "material_id": "records-v1",
                "column": "wait_minutes",
                "operation": "mean",
            }, "calculate"),
        ])

    def finish(messages):
        results = {m.name: json.loads(m.text) for m in messages[-2:]}
        assert results["read_source"]["text"] == "Pickup waits for a batch."
        assert results["calculate"] == {
            "material_id": "records-v1",
            "anchor": "calc-mean-0",
            "rows": [7, 11],
            "value": 9,
        }
        return proposal([
            {"material_id": "memo-v1", "anchor": "p-1"},
            {"material_id": "records-v1", "anchor": "calc-mean-0"},
        ])

    model = ScriptedModel(steps=[read_skill, read_records, finish])
    runner = DiagnosisRunner(model, destination="local:scripted")
    client = Client(api_url="http://127.0.0.1:19187", api_key="test-only", auto_batch_tracing=False)
    with tracing_v2_enabled(client=client), collect_runs() as collector:
        result = await runner.run(
            "What should we validate first?",
            SOURCES,
            **options(
                human_draft="Personal note for this diagnosis. " + "Detail. " * 300,
                prior_proposal={"test": "Earlier test only counted completed cases."},
            ),
        )
    assert collector.traced_runs == []

    assert model.tools == {"read_file", "read_source", "calculate", "DiagnosisProposal"}
    assert result["recommendation"] == "Test an earlier pickup cutoff."
    assert result["citations"] == [
        {"material_id": "memo-v1", "anchor": "p-1"},
        {"material_id": "records-v1", "anchor": "calc-mean-0"},
    ]
    assert result["runtime"] == {
        "model_calls": 3,
        "tool_calls": 3,
        "input_tokens": 360,
        "output_tokens": 54,
        "usage_reported_calls": 3,
    }
    assert tracer_runs == []


@pytest.mark.asyncio
async def test_revocation_after_a_tool_prevents_the_next_model_call():
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    class Revoked(RuntimeError):
        pass

    allowed = True

    def check_access():
        if not allowed:
            raise Revoked

    def read_and_revoke(material_id, anchor):
        nonlocal allowed
        allowed = False
        return {"material_id": material_id, "anchor": anchor, "text": "Sensitive observation."}

    model = ScriptedModel(steps=[
        lambda _: AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "memo"),
        ]),
    ])
    runner = DiagnosisRunner(model, destination="local:scripted")

    with pytest.raises(Revoked):
        await runner.run("Diagnose", SOURCES, **options(
            check_access=check_access,
            read_source=read_and_revoke,
        ))

    assert model.rounds == 1


@pytest.mark.asyncio
async def test_declared_but_unread_citation_is_rejected():
    from fieldwork.diagnosis_runtime import DiagnosisFailure, DiagnosisRunner

    model = ScriptedModel(steps=[
        lambda _: proposal([{"material_id": "memo-v1", "anchor": "p-1"}]),
    ])
    runner = DiagnosisRunner(model, destination="local:scripted")

    with pytest.raises(DiagnosisFailure, match="diagnosis_citation_unobserved"):
        await runner.run("Diagnose", SOURCES, **options())


@pytest.mark.asyncio
async def test_schema_invalid_output_terminates_at_model_budget_without_a_draft():
    from fieldwork.diagnosis_runtime import DiagnosisFailure, DiagnosisRunner

    def incomplete(_):
        return AIMessage(content="", tool_calls=[
            call("DiagnosisProposal", {"recommendation": "Not a complete proposal"}, "incomplete"),
        ])

    model = ScriptedModel(steps=[incomplete] * 2)
    runner = DiagnosisRunner(model, destination="local:scripted", model_limit=2)

    with pytest.raises(DiagnosisFailure, match="diagnosis_model_limit"):
        await runner.run("Diagnose", [], **options())

    assert model.rounds == 2


@pytest.mark.asyncio
async def test_model_cannot_dispatch_tools_or_read_sources_outside_the_snapshot():
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    def try_outside(_):
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "other-project", "anchor": "p-1"}, "foreign"),
            call("read_file", {"file_path": "/etc/hosts"}, "host"),
            call("task", {"description": "Delegate access outside the project"}, "task"),
        ])

    def finish(messages):
        for message in messages[-3:]:
            assert isinstance(message, ToolMessage)
            assert message.status == "error"
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "memo"),
        ])

    observed = []
    model = ScriptedModel(steps=[
        try_outside, finish, lambda _: proposal([{"material_id": "memo-v1", "anchor": "p-1"}]),
    ])
    runner = DiagnosisRunner(model, destination="local:scripted")

    def read(material_id, anchor):
        observed.append((material_id, anchor))
        return {"material_id": material_id, "anchor": anchor, "text": "Pickup waits for a batch."}

    result = await runner.run("Diagnose", SOURCES, **options(read_source=read))
    assert observed == [("memo-v1", "p-1")]
    assert result["citations"] == [{"material_id": "memo-v1", "anchor": "p-1"}]


def test_runner_configuration_requires_a_dedicated_route():
    from fieldwork.diagnosis_runtime import DiagnosisFailure, diagnosis_runner_from_environment

    assert diagnosis_runner_from_environment({
        "OPENAI_API_KEY": "example",
        "OPENAI_BASE_URL": "https://example.invalid/v1",
        "LLM_MODEL": "existing-research-model",
    }) is None

    assert diagnosis_runner_from_environment({
        "FIELDWORK_DIAGNOSIS_PROVIDER": None,
        "FIELDWORK_DIAGNOSIS_BASE_URL": None,
        "FIELDWORK_DIAGNOSIS_MODEL": None,
    }) is None

    for base in (
        "http://example.invalid/v1",
        "https://account:password@example.invalid/v1",
        "https://example.invalid/v1?access_key=example",
    ):
        with pytest.raises(DiagnosisFailure, match="diagnosis_configuration_invalid"):
            diagnosis_runner_from_environment({
                "FIELDWORK_DIAGNOSIS_PROVIDER": "openai-compatible",
                "FIELDWORK_DIAGNOSIS_BASE_URL": base,
                "FIELDWORK_DIAGNOSIS_MODEL": "test-model",
            })


@pytest.mark.asyncio
async def test_configured_transport_checks_access_before_each_outbound_send(monkeypatch):
    import fieldwork.diagnosis_runtime as runtime

    class Revoked(RuntimeError):
        pass

    sdk_options = []
    requests = []
    checks = 0

    def check_access():
        nonlocal checks
        checks += 1
        if checks == 2:
            raise Revoked

    async def receive(request):
        requests.append(request)
        return httpx.Response(500)

    class MockClient(httpx.AsyncClient):
        def __init__(self, **kwargs):
            sdk_options.append(kwargs)
            super().__init__(transport=httpx.MockTransport(receive), **kwargs)

    # The real OpenAI client, serializer, and graph run up to the in-memory
    # transport. If authorization moves after the actual send, receive() fires.
    monkeypatch.setattr(runtime.httpx, "AsyncClient", MockClient)
    monkeypatch.setenv("HTTPS_PROXY", "http://example.invalid:3128")
    monkeypatch.setenv("OPENAI_PROXY", "http://example.invalid:3128")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://wrong.invalid/v1")
    monkeypatch.setenv("OPENAI_LOG", "warning")
    runner = runtime.diagnosis_runner_from_environment({
        "FIELDWORK_DIAGNOSIS_PROVIDER": "openai-compatible",
        "FIELDWORK_DIAGNOSIS_BASE_URL": "http://127.0.0.1:19191/v1/",
        "FIELDWORK_DIAGNOSIS_MODEL": "test-model",
    })
    try:
        assert runner.destination == "openai-compatible:test-model@http://127.0.0.1:19191/v1"
        with pytest.raises(Revoked):
            await runner.run("Sensitive observation.", [], **options(check_access=check_access))
        assert sdk_options[0]["trust_env"] is False
        assert sdk_options[0]["follow_redirects"] is False
        assert requests == []
    finally:
        await runner.aclose()


@pytest.mark.parametrize(
    ("provider", "base", "model", "output_limit"),
    [
        ("openai-compatible", "https://model.example.invalid/v1", "test-model", 8192),
        ("deepseek", "https://model.example.invalid/v1", "test-model", 8192),
        ("openai-compatible", "https://api.deepseek.com", "deepseek-flash", 16_384),
    ],
)
@pytest.mark.asyncio
async def test_configured_model_uses_only_the_bound_completion_route_and_auth(
    monkeypatch, provider, base, model, output_limit,
):
    import fieldwork.diagnosis_runtime as runtime

    requests = []

    async def receive(request):
        requests.append(request)
        body = json.loads(request.content)
        assert body["model"] == model
        assert body.get("max_tokens", body.get("max_completion_tokens")) == output_limit
        if len(requests) == 1:
            assert body["messages"][-1]["role"] == "user"
            model_output = call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "read")
        else:
            assert "Pickup waits for a batch." in body["messages"][-1]["content"]
            if provider == "deepseek" or model == "deepseek-flash":
                assert body["messages"][-2]["reasoning_content"] == "Read the matching record."
            model_output = proposal([{"material_id": "memo-v1", "anchor": "p-1"}]).tool_calls[0]

        return httpx.Response(200, json={
            "id": "mock-test-completion",
            "object": "chat.completion",
            "created": 1,
            "model": model,
            "choices": [{
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "reasoning_content": "Read the matching record.",
                    "tool_calls": [{
                        "type": "function",
                        "id": model_output["id"],
                        "function": {
                            "name": model_output["name"],
                            "arguments": json.dumps(model_output["args"]),
                        },
                    }],
                },
            }],
            "usage": {"prompt_tokens": 131, "completion_tokens": 17, "total_tokens": 148},
        })

    class MockClient(httpx.AsyncClient):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(receive), **kwargs)

    monkeypatch.setattr(runtime.httpx, "AsyncClient", MockClient)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://wrong.invalid/v1")
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "X-Unapproved: ambient\nAuthorization: Bearer unrelated")
    monkeypatch.setenv("OPENAI_ORG_ID", "unrelated")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "unrelated")
    runner = runtime.diagnosis_runner_from_environment({
        "FIELDWORK_DIAGNOSIS_PROVIDER": provider,
        "FIELDWORK_DIAGNOSIS_BASE_URL": base,
        "FIELDWORK_DIAGNOSIS_MODEL": model,
        "FIELDWORK_DIAGNOSIS_API_KEY": "configured-test-only",
    })
    try:
        result = await runner.run("Diagnose", SOURCES, **options())
    finally:
        await runner.aclose()

    assert result["runtime"] == {
        "model_calls": 2,
        "tool_calls": 1,
        "input_tokens": 262,
        "output_tokens": 34,
        "usage_reported_calls": 2,
    }
    assert len(requests) == 2
    for request in requests:
        assert str(request.url) == f"{base}/chat/completions"
        assert request.headers["authorization"] == "Bearer configured-test-only"
        assert "x-unapproved" not in request.headers
        assert "openai-organization" not in request.headers
        assert "openai-project" not in request.headers


@pytest.mark.parametrize("status", [302, 502])
@pytest.mark.asyncio
async def test_configured_transport_neither_redirects_nor_retries_private_requests(monkeypatch, status):
    import fieldwork.diagnosis_runtime as runtime

    observed = []

    async def receive(request):
        observed.append(str(request.url))
        assert "Original fixture observation" in request.content.decode()
        return httpx.Response(
            status, headers={"Location": "https://wrong.invalid/v1/chat/completions"},
            json={"error": {"message": "Provider reflected original fixture observation"}},
        )

    class MockClient(httpx.AsyncClient):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(receive), **kwargs)

    monkeypatch.setattr(runtime.httpx, "AsyncClient", MockClient)
    runner = runtime.diagnosis_runner_from_environment({
        "FIELDWORK_DIAGNOSIS_PROVIDER": "openai-compatible",
        "FIELDWORK_DIAGNOSIS_BASE_URL": "https://model.example.invalid/v1",
        "FIELDWORK_DIAGNOSIS_MODEL": "test-model",
        "FIELDWORK_DIAGNOSIS_API_KEY": "configured-test-only",
    })
    try:
        with pytest.raises(runtime.DiagnosisFailure, match="^diagnosis_execution_failed$"):
            await runner.run("Original fixture observation", SOURCES, **options())
    finally:
        await runner.aclose()

    assert observed == ["https://model.example.invalid/v1/chat/completions"]


@pytest.mark.asyncio
async def test_proposal_cannot_cite_a_source_first_requested_in_its_submission_turn():
    from fieldwork.diagnosis_runtime import DiagnosisFailure, DiagnosisRunner

    def submit_without_observing(messages):
        submitted = proposal([{"material_id": "memo-v1", "anchor": "p-1"}])
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "same-turn"),
            *submitted.tool_calls,
        ])

    runner = DiagnosisRunner(ScriptedModel(steps=[submit_without_observing]), destination="local:scripted")
    with pytest.raises(DiagnosisFailure, match="diagnosis_citation_unobserved"):
        await runner.run("What should we test?", SOURCES, **options())


@pytest.mark.asyncio
async def test_run_receipt_reports_only_evidence_seen_before_final_proposal():
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    sources = [{**SOURCES[0], "anchors": ["p-1", "p-2"]}, SOURCES[1]]

    def read_first(messages):
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-1"}, "first-passage"),
        ])

    def submit_and_read_second(messages):
        submitted = proposal([{"material_id": "memo-v1", "anchor": "p-1"}])
        return AIMessage(content="", tool_calls=[
            call("read_source", {"material_id": "memo-v1", "anchor": "p-2"}, "late-passage"),
            *submitted.tool_calls,
        ])

    runner = DiagnosisRunner(ScriptedModel(steps=[read_first, submit_and_read_second]),
                             destination="local:scripted")
    result = await runner.run("What should we test?", sources,
                              **options(read_source=lambda item, anchor: {
                                  "material_id": item, "anchor": anchor, "text": "Observation " + anchor,
                              }))
    assert result["observed_citations"] == [{"material_id": "memo-v1", "anchor": "p-1"}]


@pytest.mark.asyncio
async def test_revocation_after_request_hook_blocks_body_transmission(monkeypatch):
    import asyncio
    import fieldwork.diagnosis_runtime as runtime

    before_connect = asyncio.Event()
    allow_connect = asyncio.Event()
    transmitted = []
    granted = True

    def check_access():
        if not granted:
            raise PermissionError("withdrawn")

    class DelayedTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            before_connect.set()
            await allow_connect.wait()
            async for chunk in request.stream:
                transmitted.append(chunk)
            return httpx.Response(502, request=request, json={"error": {"message": "unexpected send"}})

    class DelayedClient(httpx.AsyncClient):
        def __init__(self, **options):
            super().__init__(transport=DelayedTransport(), **options)

    monkeypatch.setattr(runtime.httpx, "AsyncClient", DelayedClient)
    runner = runtime.diagnosis_runner_from_environment({
        "FIELDWORK_DIAGNOSIS_PROVIDER": "openai-compatible",
        "FIELDWORK_DIAGNOSIS_BASE_URL": "http://127.0.0.1:9214/v1",
        "FIELDWORK_DIAGNOSIS_MODEL": "test-model",
    })
    try:
        running = asyncio.create_task(runner.run("Original fixture observation", SOURCES,
                                                **options(check_access=check_access)))
        await asyncio.wait_for(before_connect.wait(), timeout=2)
        granted = False
        allow_connect.set()
        with pytest.raises(PermissionError, match="withdrawn"):
            await running
        assert not transmitted
    finally:
        await runner.aclose()


@pytest.mark.parametrize("model", ["deepseek-v4-pro", "deepseek-v4-flash", "another-model"])
@pytest.mark.parametrize("provider", ["deepseek", "openai-compatible"])
@pytest.mark.parametrize("host", ["api.deepseek.com", "api.deepseek.com."])
def test_official_deepseek_diagnosis_requires_current_flash(model, provider, host):
    from fieldwork.diagnosis_runtime import DiagnosisFailure, diagnosis_runner_from_environment

    with pytest.raises(DiagnosisFailure, match="diagnosis_deepseek_flash_required"):
        diagnosis_runner_from_environment({
            "FIELDWORK_DIAGNOSIS_PROVIDER": provider,
            "FIELDWORK_DIAGNOSIS_BASE_URL": f"https://{host}",
            "FIELDWORK_DIAGNOSIS_MODEL": model,
            "FIELDWORK_DIAGNOSIS_API_KEY": "locked-offline-fixture",
        })


@pytest.mark.asyncio
async def test_model_output_exhaustion_surfaces_its_own_diagnosis_failure():
    from fieldwork.diagnosis_runtime import DiagnosisFailure, DiagnosisRunner

    model = ScriptedModel(steps=[
        lambda _: AIMessage(content="", response_metadata={"finish_reason": "length"}),
    ])
    runner = DiagnosisRunner(model, destination="local:scripted")
    with pytest.raises(DiagnosisFailure, match="^diagnosis_output_limit$"):
        await runner.run("Diagnose", SOURCES, **options())
    assert model.rounds == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("pending,expected", [
    ({"W2", "W3", "W4"}, "row-3"),
    ({"W3", "W4"}, "row-4"),
    ({"W1", "W3", "W4"}, "row-2"),
    (set(), "row-3"),
])
async def test_native_visit_uses_actual_rows_in_two_calls(tmp_path, pending, expected):
    from fieldwork.diagnosis import DiagnosisWorkspace
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    def read(messages):
        assert "next_question" in messages[0].text
        assert "off limits" not in messages[-1].text
        return AIMessage(content="", tool_calls=[
            call("read_file", {"file_path": SKILL}, "method"),
            call("read_source", {"material_id": mid, "anchor": "row-2"}, "sample"),
            call("calculate", {"material_id": mid, "column": "removed", "operation": "count"}, "total"),
        ])

    def submit(messages):
        results = {m.name: json.loads(m.text) for m in messages if m.type == "tool" and m.name != "read_file"}
        sample = results["read_source"]
        rows = [sample, *sample["peers"]]
        assert len(rows) == 4
        assert float(results["calculate"]["value"]) == 4
        selected = next((row for row in rows if row["cells"][1]["value"] == "pending"), None)
        case = {"material_id": mid, "anchor": (selected or rows[1])["anchor"]}
        other = {"material_id": mid, "anchor": rows[-1 if case["anchor"] == "row-2" else 0]["anchor"]}
        final = proposal([case])
        final.tool_calls[0]["args"]["next_question"] = {
            "case": case, "comparison": other,
            "role": "验收员" if selected else "保管员",
            "opening": "能回放验收第一次可见的时间吗？" if selected else "当时按什么划除，何时划的？",
            "alternative": "人工补救", "keep": "保留手工复核",
            "stop_condition": "未见当次读取就暂停", "gap": "收班记录不能说明当时读到什么",
        }
        return final

    model = ScriptedModel(steps=[read, submit])
    runner = DiagnosisRunner(model, destination="local:scripted", model_limit=2, tool_limit=60)
    ws = DiagnosisWorkspace(tmp_path, runner=runner)
    project = ws.create("Visit")["id"]
    ws.intake(project, "off limits", "text", "not selected", None)
    body = "removed,inspection,code\n" + "\n".join(
        f"{'no' if key == 'W1' else 'yes'},{'pending' if key in pending else 'pass'},{key}"
        for key in ("W1", "W2", "W3", "W4"))
    mid = ws.intake(project, "Returns", "csv", body, None)["id"]
    ws.material_grant(project, mid, runner.destination, True)
    run = ws.start(project, "first", "哪一笔？", runner.destination)
    await ws.execute(project, run.id)
    saved = DiagnosisWorkspace(tmp_path).view(project)["latest_proposal"]
    assert saved, ws.view(project)["runs"]
    question = saved["next_question"]
    assert question["case"] == {"material_id": mid, "anchor": expected, "version": 1}
    assert question["origin"] == "model" and question["version"] == 1
    assert question["role"] == ("验收员" if pending else "保管员")
    assert question["run_id"] == run.id and question["project_id"] == project
    assert question["coverage"] == [{"material_id": mid, "version": 1, "kind": "csv", "total": 4,
                                     "columns": ["removed", "inspection", "code"],
                                     "inspected": ["row-2", "row-3", "row-4", "row-5"],
                                     "calculations": ["calc-count-0"]}]
    assert len(saved["read_log"]) == 5 and len(saved["citations"]) == 2
    for ref in (question["case"], question["comparison"]):
        locator = {key: ref[key] for key in ("material_id", "anchor")}
        assert locator in saved["citations"]
        assert ws.source(project, mid, ref["anchor"])["version"] == ref["version"]
    ws.material_grant(project, mid, runner.destination, False)
    ws.material_grant(project, mid, runner.destination, True)
    assert not ws.view(project)["latest_proposal"].get("next_question")
    await runner.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("overreach", ["", "reference", "aggregate", "prose", "scope"])
async def test_count_is_not_inspection_and_invented_case_is_rejected(tmp_path, overreach):
    from fieldwork.diagnosis import DiagnosisWorkspace
    from fieldwork.diagnosis_runtime import DiagnosisRunner

    def read(_):
        return AIMessage(content="", tool_calls=[
            call("read_source", {**first, "include_peers": False}, "one"),
            call("calculate", {"material_id": mid, "column": "excluded", "operation": "count"}, "total"),
        ])

    def submit(messages):
        assert not json.loads(messages[-2].text).get("peers")
        final = proposal([first])
        args = final.tool_calls[0]["args"]
        if overreach in ("reference", "aggregate"):
            args["next_question"] = {
                "case": {**first, "anchor": "row-4" if overreach == "reference" else "calc-count-1"},
                "role": "值班人", "opening": "如何放行？", "alternative": "人工操作",
                "gap": "当时实读", "stop_condition": "没有日志，先停", "keep": "核查",
            }
        if overreach == "prose":
            args["rationale"] = "row-4 证明都检查过了。"
        if overreach == "scope":
            args["rationale"] = "已读完整张表，所有行均已核实。"
        return final

    runner = DiagnosisRunner(ScriptedModel(steps=[read, submit]), destination="local:test")
    ws = DiagnosisWorkspace(tmp_path, runner=runner)
    project = ws.create("Read scope")["id"]
    mid = ws.intake(project, "Visits", "csv", "id,excluded\nA,no\nB,yes\nC,yes", None)["id"]
    first = {"material_id": mid, "anchor": "row-2"}
    ws.material_grant(project, mid, runner.destination, True)
    run = ws.start(project, "once", "inspect", runner.destination)
    await ws.execute(project, run.id)
    state = ws.view(project)
    if overreach:
        assert state["runs"][0]["status"] == "failed"
    else:
        question = state["latest_proposal"]["next_question"]
        assert question["origin"] == "inspection"
        assert "原始凭据" in question["opening"]
        assert "现行人工复核" not in question["keep"]
        assert question["coverage"][0]["inspected"] == ["row-2"]
        assert question["coverage"][0]["calculations"] == ["calc-count-1"]
        assert question["comparison"] is None
    await runner.aclose()
