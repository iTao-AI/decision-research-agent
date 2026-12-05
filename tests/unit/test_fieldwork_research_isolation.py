"""Dedicated public research service boundaries, with synthetic configuration."""
import asyncio
import json
import re
from shutil import copyfile
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pytest

from api.server import app
from scripts.research_evidence_native_fixture import AUTH_HEADERS, NativeFindingsModel


PROFILE = "generic-evidence-report"
STORE_HEADER = "X-DRA-Research-Store"
REQUEST = {"query": "Public method only", "profile_id": PROFILE}


def test_default_api_rejects_a_store_bound_request_before_body_parsing(
    authenticated_runtime_access,
):
    client = TestClient(app)
    assert client.get("/health").json() == {
        "status": "ok",
        "service": "decision-research-agent",
    }
    result = client.post(
        "/api/runs",
        content=b"not JSON",
        headers={**AUTH_HEADERS, STORE_HEADER: "a" * 32},
    )
    assert result.status_code == 409
    assert result.json()["detail"]["code"] == "research_store_mismatch"
    assert client.get("/api/runs/unrelated-run/findings", headers={
        **AUTH_HEADERS, STORE_HEADER: "a" * 32,
    }).status_code == 409


def _enable_public_service(monkeypatch, tmp_path):
    import api.server as server

    monkeypatch.setattr(app.state, "public_research_enabled", True, raising=False)
    monkeypatch.setattr(server, "output_dir", tmp_path / "output")

    def reject_mysql():
        raise AssertionError("public research must never initialize MySQL")

    monkeypatch.setattr(server, "initialize_mysql_runtime", reject_mysql)


def test_public_store_identity_survives_restart_and_fences_creation(
    monkeypatch, tmp_path, authenticated_runtime_access,
):
    import api.server as server

    _enable_public_service(monkeypatch, tmp_path)
    db_path = tmp_path / "research.db"
    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(db_path))

    async def run(*args, **kwargs):
        raise RuntimeError("synthetic provider failure")

    monkeypatch.setattr(server, "run_deep_agent", run)
    with TestClient(app) as client:
        store_id = client.get("/health").json()["public_research"]["store_id"]
        assert re.fullmatch(r"[0-9a-f]{32}", store_id)
        mismatch = client.post(
            "/api/runs",
            content=b"not JSON",
            headers={**AUTH_HEADERS, STORE_HEADER: "0" * 32},
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["detail"]["code"] == "research_store_mismatch"
        restricted = client.post(
            "/api/runs",
            json={**REQUEST, "profile_id": "talent-hiring-signal"},
            headers={**AUTH_HEADERS, STORE_HEADER: store_id},
        )
        assert restricted.status_code == 400
        assert restricted.json()["detail"]["code"] == "unknown_profile"
        manifest = client.get(f"/api/profiles/{PROFILE}", headers=AUTH_HEADERS).json()
        assert manifest["harness_policy"]["subagents"] == ["network_search"]

        headers = {
            **AUTH_HEADERS,
            STORE_HEADER: store_id,
            "Idempotency-Key": "synthetic-public-research",
        }
        created = client.post("/api/runs", json=REQUEST, headers=headers)
        assert created.status_code == 200
        assert created.json()["idempotent_replay"] is False

    with TestClient(app) as client:
        assert client.get("/health").json()["public_research"]["store_id"] == store_id
        replay = client.post("/api/runs", json=REQUEST, headers=headers)
        assert replay.status_code == 200
        assert replay.json()["run_id"] == created.json()["run_id"]
        assert replay.json()["idempotent_replay"] is True
        run_path = "/api/runs/" + created.json()["run_id"]
        assert client.get(run_path, headers=headers).status_code == 200
        independent = client.post(
            "/api/runs", json={"query": "Independent"}, headers=AUTH_HEADERS,
        )
        assert independent.status_code == 200

    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(tmp_path / "replacement.db"))
    with TestClient(app) as client:
        assert client.get("/health").json()["public_research"]["store_id"] != store_id
        assert client.post("/api/runs", json=REQUEST, headers=headers).status_code == 409
        for suffix in ("", "/findings", "/result", "/artifacts/report.md"):
            assert client.get(run_path + suffix, headers=headers).status_code == 409

    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(db_path))
    monkeypatch.setattr(app.state, "public_research_enabled", False)
    with pytest.raises(RuntimeError, match="public_research_store_requires_isolated_mode"):
        with TestClient(app):
            pass


def test_public_service_refuses_to_relabel_existing_application_database(
    monkeypatch, tmp_path, authenticated_runtime_access,
):
    _enable_public_service(monkeypatch, tmp_path)
    db_path = tmp_path / "existing.db"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE prior_data (value TEXT)")
    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(db_path))
    with pytest.raises(RuntimeError, match="public_research_store_not_isolated"):
        with TestClient(app):
            pass


def test_public_store_affinity_changes_for_a_database_copy_or_file_replacement(tmp_path):
    from api.public_research_store import load_public_research_store

    active = tmp_path / "active.db"
    original = load_public_research_store(active, enabled=True)
    assert load_public_research_store(active, enabled=True) == original

    backup = tmp_path / "backup.db"
    copyfile(active, backup)
    assert load_public_research_store(backup, enabled=True) != original

    backup.replace(active)
    assert load_public_research_store(active, enabled=True) != original


@pytest.fixture
def public_model_environment(tmp_path):
    return {
        "DECISION_RESEARCH_AGENT_DB_PATH": str(tmp_path / "public.db"),
        "LLM_MODEL": "synthetic-model",
        "LLM_FALLBACK_MODEL": "disabled",
        "OPENAI_BASE_URL": "http://127.0.0.1:8731/v1",
        "OPENAI_API_KEY": "synthetic-model-fixture",
        "TAVILY_API_KEY": "synthetic-search-fixture",
    }


def test_public_deployment_explicit_provider_and_no_private_connectors(public_model_environment):
    from agent.research_deployment import validate_public_research_environment

    config = public_model_environment
    validate_public_research_environment(config)
    for name in config:
        with pytest.raises(RuntimeError, match="public_research_configuration_invalid"):
            validate_public_research_environment({**config, name: ""})
    for updates in (
        {"LLM_FALLBACK_MODEL": "other-model"},
        {"OPENAI_BASE_URL": "http://internal.example.com/v1"},
        {"RAGFLOW_API_URL": "https://customer.invalid"},
        {"MYSQL_DATABASE": "customer_fixture"},
        {"LANGSMITH_TRACING": "true"},
        {"LANGSMITH_TRACING_V2": "true"},
        {"LANGSMITH_OTEL_ENABLED": "true"},
        {"API_SECRET": "synthetic-runtime-secret"},
        {"DECISION_RESEARCH_AGENT_ENABLE_DURABLE_HITL": "true"},
        {"HTTP_PROXY": "http://127.0.0.1:9671"},
        {"OPENAI_CUSTOM_HEADERS": "Authorization: Bearer synthetic-override"},
    ):
        with pytest.raises(RuntimeError, match="public_research_configuration_invalid"):
            validate_public_research_environment({**config, **updates})


@pytest.mark.parametrize("updates", [
    {
        "LLM_MODEL": "deepseek_compatible",
        "OPENAI_BASE_URL": "http://internal.example.com/v1",
        "DEEPSEEK_API_BASE": "https://fixture.example.com/v1",
    },
    {
        "LLM_MODEL": "deepseek_compatible",
        "OPENAI_API_KEY": "",
        "DEEPSEEK_API_KEY": "unused-test-key",
    },
    {"OPENAI_BASE_URL": "", "OPENAI_API_BASE": "https://fixture.example.com/v1"},
    {"OPENAI_BASE_URL": "https://api.deepseek.com/v1"},
])
def test_public_validation_rejects_invalid_effective_route(public_model_environment, updates):
    from agent.research_deployment import validate_public_research_environment

    with pytest.raises(RuntimeError, match="public_research_configuration_invalid"):
        validate_public_research_environment({**public_model_environment, **updates})


@pytest.mark.parametrize(("updates", "endpoint", "model_name", "credential"), [
    (
        {"LLM_MODEL": "deepseek_compatible", "DEEPSEEK_API_BASE": "https://unused.example.com/v1",
         "DEEPSEEK_API_KEY": "unused-test-key"},
        "http://127.0.0.1:8731/v1", "deepseek_compatible", "synthetic-model-fixture",
    ),
    (
        {"LLM_MODEL": "deepseek-v4-flash", "DEEPSEEK_API_BASE": "https://fixture.example.com/v1",
         "DEEPSEEK_API_KEY": "third-party-test-key"},
        "https://fixture.example.com/v1", "deepseek-v4-flash", "third-party-test-key",
    ),
    (
        {"LLM_MODEL": "deepseek-v4-flash", "DEEPSEEK_API_BASE": "https://api.deepseek.com",
         "DEEPSEEK_API_KEY": "", "OPENAI_API_BASE": "https://unused.example.com/v1"},
        "https://api.deepseek.com", "deepseek-flash", "synthetic-model-fixture",
    ),
])
def test_public_client_uses_the_validated_route(
    monkeypatch, public_model_environment, updates, endpoint, model_name, credential,
):
    from langchain.chat_models import init_chat_model

    from agent.deepseek_chat_model import DeepSeekThinkingChatModel
    from agent.research_deployment import validate_public_research_environment

    config = {**public_model_environment, **updates, "PYTHON_DOTENV_DISABLED": "1"}
    validate_public_research_environment(config)
    captured = []

    def mock_request(_transport, request):
        captured.append((str(request.url), json.loads(request.content)["model"],
                         request.headers["authorization"]))
        return httpx.Response(200, json={
            "model": model_name,
            "choices": [{"message": {"role": "assistant", "content": "public fixture"},
                         "finish_reason": "stop", "index": 0}],
        })

    async def mock_async_request(transport, request):
        return mock_request(transport, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", mock_request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", mock_async_request)
    with patch.dict("os.environ", config, clear=True):
        # The module constructs its default model on the first import.
        from agent import llm

        monkeypatch.setattr(llm, "PUBLIC_RESEARCH_ENABLED", True)
        # test_llm_config reloads this module under constructor mocks.
        monkeypatch.setattr(llm, "DeepSeekThinkingChatModel", DeepSeekThinkingChatModel)
        monkeypatch.setattr(llm, "init_chat_model", init_chat_model)
        client = llm.create_llm_model()
        assert client.invoke("synthetic public question").content == "public fixture"
        assert asyncio.run(client.ainvoke("synthetic public question")).content == "public fixture"
    assert captured == [(f"{endpoint}/chat/completions", model_name, f"Bearer {credential}")] * 2


def test_public_harness_compiles_only_the_public_network_researcher(monkeypatch):
    import agent.deepagents_harness as builder
    import agent.research_agents as researchers

    subagents = {}
    coordinator = {}

    def capture_researcher(**kwargs):
        subagents[kwargs["name"]] = [tool.name for tool in kwargs["tools"]]
        return object()

    def capture_coordinator(**kwargs):
        coordinator.update(kwargs)
        return object()

    monkeypatch.setattr(researchers, "create_agent", capture_researcher)
    monkeypatch.setattr(builder, "create_deep_agent", capture_coordinator)
    model = NativeFindingsModel()
    harness = builder.build_generic_harness(model=model, public_only=True)

    assert subagents == {"network_search": ["internet_search"]}
    assert [agent["name"] for agent in coordinator["subagents"]] == ["network_search"]
    assert coordinator["tools"] == []
    assert harness.permission_for("read", "/project/customer-material") == "deny"
    assert harness.permission_for("write", "/project/customer-material") == "deny"


def test_native_public_run_delivers_with_only_public_model_visible_tools(
    monkeypatch, tmp_path, authenticated_runtime_access,
):
    import asyncio
    import json

    from agent.deepagents_harness import build_generic_harness
    from api import server
    from api.research_execution_service import ResearchExecutionService
    from api.run_repository import get_run
    from scripts.research_evidence_native_fixture import SNIPPET, SOURCE_URL
    from tools import tavily_tools

    class ObservedModel(NativeFindingsModel):
        def bind_tools(self, tools, **kwargs):
            bound = super().bind_tools(tools, **kwargs)
            self.recorder.setdefault("tool_sets", []).append(set(bound.bound_tool_names))
            task = next((tool for tool in tools if getattr(tool, "name", None) == "task"), None)
            if task is not None:
                self.recorder["task_description"] = task.description
            return bound

    _enable_public_service(monkeypatch, tmp_path)
    monkeypatch.setenv("DECISION_RESEARCH_AGENT_DB_PATH", str(tmp_path / "native.db"))
    model = ObservedModel()
    service = ResearchExecutionService(
        harness=build_generic_harness(model=model, public_only=True), project_root=tmp_path,
    )
    monkeypatch.setattr(server, "run_deep_agent", service.execute)
    search_terms = []

    def search_fixture(query, **kwargs):
        search_terms.append(query)
        return json.dumps({"results": [{"url": SOURCE_URL, "content": SNIPPET}]}, ensure_ascii=False)

    monkeypatch.setattr(tavily_tools, "_internet_search_impl", search_fixture)

    async def wait_for_delivery(run_id):
        for _ in range(100):
            persisted = await asyncio.to_thread(get_run, run_id=run_id)
            if persisted["delivery_status"] == "ready":
                return
            await asyncio.sleep(0.02)
        raise AssertionError("native public fixture did not become ready")

    with TestClient(app) as client:
        target = client.get("/health").json()["public_research"]["store_id"]
        headers = {**AUTH_HEADERS, STORE_HEADER: target, "Idempotency-Key": "native-public-run"}
        created = client.post("/api/runs", json=REQUEST, headers=headers)
        assert created.status_code == 200
        run_id = created.json()["run_id"]
        client.portal.call(wait_for_delivery, run_id)
        assert client.get(f"/api/runs/{run_id}/findings", headers=headers).status_code == 200
        assert client.get(f"/api/runs/{run_id}/result", headers=headers).status_code == 200

    assert search_terms == ["native fixed source"]
    assert {"internet_search"} in model.recorder["tool_sets"]
    assert set.union(*model.recorder["tool_sets"]) == {
        "internet_search", "task", "write_todos", "ls", "read_file", "glob", "grep",
        "write_file", "edit_file",
    }
    description = model.recorder["task_description"]
    roster = description.split("Available agent types and the tools they have access to:\n")[1]
    assert roster.split("\n\n", 1)[0] == (
        "- network_search: Research public web sources with the approved search tool."
    )


def test_public_model_transport_disables_ambient_http_configuration(monkeypatch):
    from agent.model_routing import resolve_model_route

    monkeypatch.setenv("LLM_MODEL", "fixture-openai")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "disabled")
    monkeypatch.setenv("OPENAI_API_KEY", "local-fixture")
    from agent import llm

    monkeypatch.setattr(llm, "PUBLIC_RESEARCH_ENABLED", True)
    options = llm._model_kwargs(resolve_model_route("fixture-openai", {}))
    with options["http_client"] as client:
        assert client.trust_env is False

    async def check():
        async with options["http_async_client"] as client:
            assert client.trust_env is False

    asyncio.run(check())


def test_public_tavily_sdk_session_disables_ambient_http_configuration(monkeypatch):
    import asyncio

    import tavily
    from tools import tavily_tools

    seen = []

    class ObservedTavily:
        def __init__(self, **kwargs):
            session = kwargs["session"]
            seen.append(session.trust_env)

        def search(self, query, **kwargs):
            return {"results": []}

    monkeypatch.setattr(tavily, "TavilyClient", ObservedTavily)
    monkeypatch.setattr(tavily_tools, "PUBLIC_RESEARCH_ENABLED", True, raising=False)
    observed = asyncio.run(tavily_tools._tavily_search("public method", 1, "general", False, 1))
    assert observed == {"results": []}
    assert seen == [False]


def test_public_tavily_sdk_does_not_forward_search_to_a_redirect(monkeypatch):
    import asyncio
    import requests
    from tools import tavily_tools

    targets = []

    def redirect(_adapter, request, **kwargs):
        targets.append(request.url)
        response = requests.Response()
        response.status_code = 307 if len(targets) == 1 else 200
        response.headers["Location"] = "http://127.0.0.1:8767/private"
        response.request = request
        response.url = request.url
        response._content = b'{"results": []}'
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", redirect)
    monkeypatch.setattr(tavily_tools, "PUBLIC_RESEARCH_ENABLED", True)
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-test")
    with pytest.raises(requests.exceptions.TooManyRedirects):
        asyncio.run(tavily_tools._tavily_search("public method", 1, "general", False, 1))
    assert targets == ["https://api.tavily.com/search"]
