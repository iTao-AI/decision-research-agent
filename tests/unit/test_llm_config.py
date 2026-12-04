"""Tests for official DeepSeek LLM configuration."""
import importlib
import json
import sys
from typing import Any
from unittest.mock import patch

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
import httpx
import pytest
from pydantic import BaseModel, Field

from agent.model_routing import resolve_model_route
from agent.deepseek_chat_model import (
    DeepSeekReasoningProtocolError,
    DeepSeekThinkingChatModel,
)


def _third_party_route(model_name):
    return resolve_model_route(model_name, {"DEEPSEEK_API_BASE": "https://example.com/v1"})


class FakeChatModel(BaseChatModel):
    model_name: str
    extra_body: dict[str, Any] | None = None
    profile: dict[str, Any] | None = None
    bind_calls: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake-chat-model"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.model_name))])


class FailingChatModel(FakeChatModel):
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise RuntimeError("sensitive-provider-response")


class ToolBindingChatModel(FakeChatModel):
    fail_bound: bool = False

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        self.bind_calls.append(
            {
                "tools": tools,
                "tool_choice": tool_choice,
                "kwargs": kwargs,
                "extra_body": self.extra_body,
                "model_name": self.model_name,
            }
        )

        def _run(_input):
            if self.fail_bound:
                raise RuntimeError("sensitive-provider-response")
            return AIMessage(content=f"{self.model_name} bound")

        return RunnableLambda(_run)


class StructuredAnswer(BaseModel):
    answer: str


def _reload_llm(monkeypatch, env: dict[str, str]):
    for key in [
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_API_BASE",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_API_BASE",
        "LLM_MODEL",
        "LLM_FALLBACK_MODEL",
        "LLM_QWEN_MAX",
        "LLM_REASONING_EFFORT",
        "LLM_THINKING_MODE",
    ]:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    deepseek_calls = []
    openai_calls = []

    def fake_deepseek_model(**kwargs):
        deepseek_calls.append(kwargs)
        return FakeChatModel(
            model_name=kwargs["model"],
            extra_body=kwargs.get("extra_body"),
        )

    def fake_init_chat_model(**kwargs):
        openai_calls.append(kwargs)
        return FakeChatModel(model_name=kwargs["model"])

    with (
        patch("dotenv.find_dotenv", return_value=""),
        patch("dotenv.load_dotenv", return_value=False),
        patch("langchain.chat_models.init_chat_model", side_effect=fake_init_chat_model),
        patch(
            "agent.deepseek_chat_model.DeepSeekThinkingChatModel",
            side_effect=fake_deepseek_model,
        ),
    ):
        if "agent.llm" in sys.modules:
            llm = importlib.reload(sys.modules["agent.llm"])
        else:
            llm = importlib.import_module("agent.llm")

    return llm, deepseek_calls, openai_calls


def test_default_model_uses_only_official_deepseek_flash(monkeypatch):
    llm, deepseek_calls, openai_calls = _reload_llm(
        monkeypatch,
        {
            "OPENAI_API_KEY": "legacy-test-key",
            "OPENAI_BASE_URL": "https://api.deepseek.com",
        },
    )

    assert openai_calls == []
    assert len(deepseek_calls) == 1
    call = deepseek_calls[0]
    assert call["model"] == "deepseek-flash"
    assert call["model_role"] == "single"
    assert "model_provider" not in call
    assert call["api_key"] == "legacy-test-key"
    assert call["base_url"] == "https://api.deepseek.com"
    assert call["timeout"] == 120.0
    assert call["reasoning_effort"] == "max"
    assert call["extra_body"] == {"thinking": {"type": "enabled"}}
    assert call["profile"]["max_input_tokens"] == 1_000_000
    assert call["tags"] == [
        "provider:deepseek",
        "model-role:single",
        "protocol:deepseek-reasoning-content-v1",
    ]
    assert call["metadata"] == {
        "provider_family": "deepseek",
        "model_role": "single",
        "provider_protocol": "deepseek-reasoning-content-v1",
        "thinking_mode": "enabled",
    }
    assert isinstance(llm.model, llm.CapabilityAwareChatModel)
    assert llm.model.metadata["model_role"] == "single"


@pytest.mark.parametrize(
    ("primary", "fallback"),
    [
        ("deepseek-flash", "deepseek-v4-flash"),
        ("deepseek-v4-flash", "deepseek-flash"),
        ("deepseek-v4-flash-vision-exp", "deepseek-v4-flash"),
        ("deepseek-flash", "deepseek-v4-pro"),
    ],
)
def test_flash_aliases_and_pro_do_not_create_a_fallback(
    monkeypatch, primary, fallback,
):
    llm, calls, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_BASE": "https://api.deepseek.com",
            "DEEPSEEK_API_KEY": "test-key",
            "LLM_MODEL": primary,
            "LLM_FALLBACK_MODEL": fallback,
        },
    )

    assert isinstance(llm.model, llm.CapabilityAwareChatModel)
    assert [call["model"] for call in calls] == ["deepseek-flash"]


def test_distinct_explicit_openai_compatible_fallback_is_configurable(monkeypatch):
    llm, deepseek_calls, openai_calls = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "deepseek-test-key",
            "OPENAI_API_KEY": "openai-test-key",
            "OPENAI_BASE_URL": "https://openai.example/v1",
            "LLM_FALLBACK_MODEL": "fixture-model",
        },
    )

    assert isinstance(llm.model, llm.FallbackChatModel)
    assert [call["model"] for call in deepseek_calls] == ["deepseek-flash"]
    assert [call["model"] for call in openai_calls] == ["fixture-model"]
    assert openai_calls[0]["model_provider"] == "openai"


@pytest.mark.parametrize("model_name", ["deepseek-v4-pro", "deepseek-chat", "deepseek-reasoner"])
def test_old_primary_configuration_on_official_deepseek_uses_flash(monkeypatch, model_name):
    _, deepseek_calls, openai_calls = _reload_llm(
        monkeypatch,
        {"DEEPSEEK_API_KEY": "test-key", "LLM_MODEL": model_name},
    )

    assert [call["model"] for call in deepseek_calls] == ["deepseek-flash"]
    assert openai_calls == []


@pytest.mark.parametrize(("model_name", "base_setting"), [
    ("deepseek-typo", "OPENAI_BASE_URL"),
    ("gpt-4.1-mini", "OPENAI_BASE_URL"),
    ("gpt-4.1-mini", "OPENAI_API_BASE"),
])
def test_invalid_model_on_explicit_official_deepseek_route_fails_closed(
    monkeypatch, model_name, base_setting,
):
    with pytest.raises(ValueError, match="official_deepseek_requires_flash"):
        _reload_llm(
            monkeypatch,
            {
                "OPENAI_API_KEY": "test-key",
                base_setting: "https://api.deepseek.com/v1",
                "LLM_MODEL": model_name,
            },
        )


def test_default_flash_tool_binding_sends_official_chat_completions_body(monkeypatch):
    llm, _, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "test-key",
            "DEEPSEEK_API_BASE": "https://api.deepseek.com",
            "LLM_FALLBACK_MODEL": "deepseek-v4-flash",
        },
    )
    requests = []

    def capture_request(request):
        requests.append((request.url, json.loads(request.content)))
        return httpx.Response(200, json={
            "id": "test-response",
            "object": "chat.completion",
            "created": 0,
            "model": "deepseek-flash",
            "choices": [{
                "index": 0,
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": "review complete",
                    "reasoning_content": "review reasoning",
                },
            }],
        })

    messages = [
        HumanMessage(content="record the first observation"),
        AIMessage(
            content="first observation",
            additional_kwargs={"reasoning_content": "first reasoning"},
        ),
        HumanMessage(content="check the total"),
        AIMessage(
            content="",
            tool_calls=[{"name": "submit_packet", "args": {}, "id": "total"}],
            additional_kwargs={"reasoning_content": "tool reasoning"},
        ),
        ToolMessage(content="4", tool_call_id="total"),
    ]
    with httpx.Client(transport=httpx.MockTransport(capture_request)) as client:
        monkeypatch.setattr(
            llm,
            "DeepSeekThinkingChatModel",
            lambda **kwargs: DeepSeekThinkingChatModel(
                http_client=client,
                max_retries=0,
                **kwargs,
            ),
        )
        model = llm.create_llm_model()
        answer = model.bind_tools(
            [_official_tool_schema()], tool_choice="auto",
        ).invoke(messages)

    assert answer.content == "review complete"
    assert len(requests) == 1
    url, body = requests[0]
    assert url == httpx.URL("https://api.deepseek.com/chat/completions")
    assert body["model"] == "deepseek-flash"
    assert body["thinking"] == {"type": "enabled"}
    assert body["reasoning_effort"] == "max"
    assert "tool_choice" not in body
    assert body["tools"][0]["function"]["name"] == "submit_packet"
    assert body["messages"][1]["reasoning_content"] == "first reasoning"
    assert body["messages"][3]["reasoning_content"] == "tool reasoning"


def test_deepseek_specific_configuration_wins(monkeypatch):
    _, deepseek_calls, openai_calls = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "deepseek-test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "OPENAI_API_KEY": "legacy-test-key",
            "OPENAI_BASE_URL": "https://legacy.example/v1",
        },
    )

    assert openai_calls == []
    assert {
        (call["api_key"], call["base_url"])
        for call in deepseek_calls
    } == {("deepseek-test-key", "https://deepseek.example/v1")}


def test_non_deepseek_model_keeps_openai_compatible_path(monkeypatch):
    _, deepseek_calls, openai_calls = _reload_llm(
        monkeypatch,
        {
            "LLM_MODEL": "gpt-4.1-mini",
            "LLM_FALLBACK_MODEL": "none",
            "OPENAI_API_KEY": "openai-test-key",
            "OPENAI_BASE_URL": "https://api.openai.com/v1",
        },
    )

    assert deepseek_calls == []
    assert len(openai_calls) == 1
    assert openai_calls[0]["model"] == "gpt-4.1-mini"
    assert openai_calls[0]["model_provider"] == "openai"


def test_deepseek_initialization_failure_does_not_fall_back_to_openai(
    monkeypatch,
):
    llm, _, openai_calls = _reload_llm(
        monkeypatch,
        {
            "LLM_MODEL": "gpt-4.1-mini",
            "LLM_FALLBACK_MODEL": "none",
            "OPENAI_API_KEY": "openai-test-key",
        },
    )

    with (
        patch.object(
            llm,
            "DeepSeekThinkingChatModel",
            side_effect=ImportError("integration unavailable"),
        ),
        pytest.raises(ImportError, match="integration unavailable"),
    ):
        llm._create_leaf_model(_third_party_route("deepseek-v4-pro"), "primary", [])

    assert len(openai_calls) == 1


def test_primary_and_fallback_receive_the_same_provider_policy(monkeypatch):
    llm, deepseek_calls, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "deepseek-test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "LLM_MODEL": "deepseek-flash",
            "LLM_FALLBACK_MODEL": "deepseek-r1",
        },
    )

    assert isinstance(llm.model, llm.FallbackChatModel)
    assert [call["model"] for call in deepseek_calls] == [
        "deepseek-flash",
        "deepseek-r1",
    ]
    assert {
        (
            call["api_key"],
            call["base_url"],
            call["extra_body"]["thinking"]["type"],
            call["timeout"],
        )
        for call in deepseek_calls
    } == {
        (
            "deepseek-test-key",
            "https://deepseek.example/v1",
            "enabled",
            120.0,
        )
    }


@pytest.mark.parametrize("configured", ["disabled", "off", "none", "false"])
def test_thinking_disabled_aliases_are_normalized_for_request_and_observability(
    monkeypatch,
    configured,
):
    _, deepseek_calls, _ = _reload_llm(
        monkeypatch,
        {
            "OPENAI_API_KEY": "test-key",
            "LLM_THINKING_MODE": configured,
        },
    )

    assert len(deepseek_calls) == 1
    for call in deepseek_calls:
        assert call["extra_body"] == {"thinking": {"type": "disabled"}}
        assert call["metadata"]["thinking_mode"] == "disabled"


@pytest.mark.parametrize("configured", ["typo", "TRUE", "Enabled"])
def test_invalid_thinking_mode_fails_before_leaf_construction(
    monkeypatch,
    configured,
):
    llm, deepseek_calls, _ = _reload_llm(
        monkeypatch,
        {"OPENAI_API_KEY": "test-key"},
    )
    deepseek_calls.clear()
    monkeypatch.setenv("LLM_THINKING_MODE", configured)

    with pytest.raises(ValueError, match="deepseek_thinking_mode_invalid"):
        llm._create_leaf_model(_third_party_route("deepseek-v4-pro"), "primary", [])

    assert deepseek_calls == []


def test_callbacks_are_attached_to_primary_and_fallback(monkeypatch):
    llm, calls, _ = _reload_llm(
        monkeypatch,
        {
            "OPENAI_API_KEY": "test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "LLM_FALLBACK_MODEL": "deepseek-r1",
        },
    )
    calls.clear()

    callbacks = [BaseCallbackHandler()]
    model = llm.create_llm_model(callbacks=callbacks)

    assert model.primary.model_name == "deepseek-flash"
    assert model.callbacks == callbacks
    assert model.primary.callbacks == callbacks
    assert model.fallback.callbacks == callbacks
    assert [call["callbacks"] for call in calls] == [callbacks, callbacks]


def test_llm_model_overrides_legacy_qwen_env(monkeypatch):
    _, calls, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "LLM_QWEN_MAX": "deepseek-chat",
            "LLM_MODEL": "deepseek-v4-pro",
        },
    )

    assert calls[0]["model"] == "deepseek-v4-pro"


def test_legacy_qwen_env_is_still_supported_when_llm_model_missing(monkeypatch):
    _, calls, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "LLM_QWEN_MAX": "deepseek-chat",
        },
    )

    assert calls[0]["model"] == "deepseek-chat"
    assert "reasoning_effort" not in calls[0]
    assert calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}
    assert calls[0]["timeout"] == 120.0
    assert len(calls) == 1


def test_legacy_primary_and_fallback_preserve_fixed_model_identities(
    monkeypatch,
):
    _, calls, _ = _reload_llm(
        monkeypatch,
        {
            "DEEPSEEK_API_KEY": "test-key",
            "DEEPSEEK_API_BASE": "https://deepseek.example/v1",
            "LLM_MODEL": "deepseek-chat",
            "LLM_FALLBACK_MODEL": "deepseek-reasoner",
        },
    )

    assert [
        (
            call["model"],
            call["model_role"],
            call["extra_body"]["thinking"]["type"],
            call["metadata"]["thinking_mode"],
            call["timeout"],
        )
        for call in calls
    ] == [
        (
            "deepseek-chat",
            "primary",
            "disabled",
            "disabled",
            120.0,
        ),
        (
            "deepseek-reasoner",
            "fallback",
            "enabled",
            "enabled",
            120.0,
        ),
    ]


@pytest.mark.parametrize(
    ("model_name", "configured"),
    [
        ("deepseek-chat", "enabled"),
        ("deepseek-reasoner", "disabled"),
        ("deepseek-reasoner", "off"),
    ],
)
def test_fixed_mode_alias_conflict_fails_before_leaf_construction(
    monkeypatch,
    model_name,
    configured,
):
    llm, calls, _ = _reload_llm(
        monkeypatch,
        {"OPENAI_API_KEY": "test-key"},
    )
    calls.clear()
    monkeypatch.setenv("LLM_THINKING_MODE", configured)

    with pytest.raises(
        ValueError,
        match="deepseek_thinking_mode_invalid",
    ):
        llm._create_leaf_model(_third_party_route(model_name), "primary", [])

    assert calls == []


def test_fallback_chat_model_invokes_fallback_after_primary_failure(monkeypatch):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    model = llm.FallbackChatModel(
        primary=FailingChatModel(model_name="primary"),
        fallback=FakeChatModel(model_name="fallback"),
    )

    response = model.invoke("hello")

    assert response.content == "fallback"


def test_fallback_chat_model_logs_primary_failure(monkeypatch, caplog):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    model = llm.FallbackChatModel(
        primary=FailingChatModel(model_name="primary"),
        fallback=FakeChatModel(model_name="fallback"),
    )

    with caplog.at_level("WARNING"):
        response = model.invoke("hello")

    assert response.content == "fallback"
    assert "event=model_fallback_activated" in caplog.text
    assert "binding=direct" in caplog.text
    assert "error_type=RuntimeError" in caplog.text
    assert "sensitive-provider-response" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_bind_tools_preserves_logged_fallback_path(monkeypatch, caplog):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    model = llm.FallbackChatModel(
        primary=ToolBindingChatModel(model_name="primary", fail_bound=True),
        fallback=ToolBindingChatModel(model_name="fallback"),
    )

    bound = model.bind_tools([])

    with caplog.at_level("WARNING"):
        response = bound.invoke("hello")

    assert response.content == "fallback bound"
    assert "event=model_fallback_activated" in caplog.text
    assert "binding=tools" in caplog.text
    assert "error_type=RuntimeError" in caplog.text
    assert "sensitive-provider-response" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize(
    "tool_choice",
    [True, "any", "required", "submit_packet", {"type": "function", "function": {"name": "submit_packet"}}],
)
def test_forced_tool_choice_disables_thinking_on_independent_copy(monkeypatch, tool_choice):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    original_extra_body = {
        "thinking": {"type": "enabled"},
        "provider_option": {"nested": "preserved"},
    }
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body=original_extra_body,
    )
    model = llm.CapabilityAwareChatModel(
        wrapped=leaf,
        model_role="single",
        callbacks=[BaseCallbackHandler()],
    )

    model.bind_tools(["tool"], tool_choice=tool_choice, strict=True)

    assert original_extra_body == {
        "thinking": {"type": "enabled"},
        "provider_option": {"nested": "preserved"},
    }

    compatible_leaf = model.last_bound_model
    assert compatible_leaf is not leaf
    assert compatible_leaf.bind_calls[-1]["tool_choice"] == tool_choice
    assert compatible_leaf.bind_calls[-1]["kwargs"] == {"strict": True}
    assert compatible_leaf.extra_body == {
        "thinking": {"type": "disabled"},
        "provider_option": {"nested": "preserved"},
    }


@pytest.mark.parametrize("tool_choice", [None, False, "auto"])
def test_automatic_tool_choice_is_omitted_and_preserves_thinking(
    monkeypatch,
    tool_choice,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    if tool_choice is None:
        model.bind_tools(["tool"])
    else:
        model.bind_tools(["tool"], tool_choice=tool_choice)

    assert model.last_bound_model is leaf
    assert leaf.bind_calls[-1]["tool_choice"] is None
    assert leaf.bind_calls[-1]["extra_body"] == {"thinking": {"type": "enabled"}}


def test_none_tool_choice_uses_thinking_disabled_copy(monkeypatch):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    model.bind_tools(["tool"], tool_choice="none")

    assert model.last_bound_model is not leaf
    assert model.last_bound_model.extra_body == {
        "thinking": {"type": "disabled"}
    }
    assert model.last_bound_model.bind_calls[-1]["tool_choice"] == "none"
    assert leaf.extra_body == {"thinking": {"type": "enabled"}}


def _official_tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "submit_packet",
            "description": "Submit a packet.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    }


def _official_deepseek_leaf(
    model_name: str,
    *,
    thinking: str = "enabled",
) -> DeepSeekThinkingChatModel:
    return DeepSeekThinkingChatModel(
        model=model_name,
        api_key="provider-test-key",
        base_url="https://api.deepseek.com",
        max_retries=0,
        timeout=120.0,
        extra_body={"thinking": {"type": thinking}},
    )


@pytest.mark.parametrize("tool_choice", [None, False, "auto"])
def test_official_automatic_tool_choice_is_absent_from_bound_payload(
    monkeypatch,
    tool_choice,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = _official_deepseek_leaf("deepseek-v4-pro")
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    if tool_choice is None:
        bound = model.bind_tools([_official_tool_schema()])
    else:
        bound = model.bind_tools(
            [_official_tool_schema()],
            tool_choice=tool_choice,
        )
    payload = bound.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.kwargs,
    )

    assert model.last_bound_model is leaf
    assert "tool_choice" not in bound.kwargs
    assert "tool_choice" not in payload
    assert payload["extra_body"] == {"thinking": {"type": "enabled"}}


@pytest.mark.parametrize(
    ("model_name", "tool_choice"),
    [
        ("deepseek-v4-pro", "none"),
        ("deepseek-v4-pro", "required"),
        ("deepseek-v4-flash", "none"),
        ("deepseek-v4-flash", "required"),
        ("deepseek-flash", "required"),
    ],
)
def test_official_semantic_tool_choice_uses_disabled_independent_copy(
    monkeypatch,
    model_name,
    tool_choice,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = _official_deepseek_leaf(model_name)
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    bound = model.bind_tools(
        [_official_tool_schema()],
        tool_choice=tool_choice,
    )
    payload = bound.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.kwargs,
    )

    assert model.last_bound_model is not leaf
    assert model.last_bound_model.request_timeout == 120.0
    assert bound.kwargs["tool_choice"] == tool_choice
    assert payload["tool_choice"] == tool_choice
    assert payload["extra_body"] == {"thinking": {"type": "disabled"}}
    assert leaf.extra_body == {"thinking": {"type": "enabled"}}


def test_fallback_automatic_tool_choice_is_omitted_for_both_provider_payloads(
    monkeypatch,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    primary = llm.CapabilityAwareChatModel(
        wrapped=_official_deepseek_leaf("deepseek-v4-pro"),
        model_role="primary",
    )
    fallback = llm.CapabilityAwareChatModel(
        wrapped=_official_deepseek_leaf("deepseek-v4-flash"),
        model_role="fallback",
    )
    model = llm.FallbackChatModel(primary=primary, fallback=fallback)

    bound = model.bind_tools(
        [_official_tool_schema()],
        tool_choice="auto",
    )

    for runnable in (bound.primary, bound.fallback):
        payload = runnable.bound._get_request_payload(
            [HumanMessage(content="research")],
            **runnable.kwargs,
        )
        assert "tool_choice" not in runnable.kwargs
        assert "tool_choice" not in payload
        assert payload["extra_body"] == {
            "thinking": {"type": "enabled"}
        }


@pytest.mark.parametrize(
    "model_name",
    ["deepseek-v4-pro", "deepseek-v4-flash", "deepseek-reasoner"],
)
def test_thinking_model_automatic_choice_is_omitted_from_payload(
    monkeypatch,
    model_name,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = _official_deepseek_leaf(model_name)
    model = llm.CapabilityAwareChatModel(
        wrapped=leaf,
        model_role="single",
    )

    bound = model.bind_tools(
        [_official_tool_schema()],
        tool_choice="auto",
    )
    payload = bound.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.kwargs,
    )

    assert model.last_bound_model is leaf
    assert "tool_choice" not in bound.kwargs
    assert "tool_choice" not in payload
    assert payload["extra_body"] == {
        "thinking": {"type": "enabled"}
    }
    assert bound.bound.request_timeout == 120.0


@pytest.mark.parametrize("tool_choice", ["auto", "none", "required"])
def test_non_thinking_chat_alias_serializes_regular_tool_choice(
    monkeypatch,
    tool_choice,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = _official_deepseek_leaf(
        "deepseek-chat",
        thinking="disabled",
    )
    model = llm.CapabilityAwareChatModel(
        wrapped=leaf,
        model_role="single",
    )

    bound = model.bind_tools(
        [_official_tool_schema()],
        tool_choice=tool_choice,
    )
    payload = bound.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.kwargs,
    )

    assert model.last_bound_model is leaf
    assert bound.kwargs["tool_choice"] == tool_choice
    assert payload["tool_choice"] == tool_choice
    assert payload["extra_body"] == {
        "thinking": {"type": "disabled"}
    }
    assert bound.bound.request_timeout == 120.0


@pytest.mark.parametrize("tool_choice", ["none", "required"])
def test_reasoner_alias_rejects_semantic_tool_choice_before_transport(
    monkeypatch,
    tool_choice,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = _official_deepseek_leaf("deepseek-reasoner")
    model = llm.CapabilityAwareChatModel(
        wrapped=leaf,
        model_role="single",
    )

    with pytest.raises(
        ValueError,
        match="deepseek_thinking_mode_invalid",
    ):
        model.bind_tools(
            [_official_tool_schema()],
            tool_choice=tool_choice,
        )

    assert leaf.extra_body == {"thinking": {"type": "enabled"}}
    assert leaf.request_timeout == 120.0


def test_legacy_alias_fallback_automatic_choice_preserves_each_payload(
    monkeypatch,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    primary = llm.CapabilityAwareChatModel(
        wrapped=_official_deepseek_leaf(
            "deepseek-chat",
            thinking="disabled",
        ),
        model_role="primary",
    )
    fallback = llm.CapabilityAwareChatModel(
        wrapped=_official_deepseek_leaf("deepseek-reasoner"),
        model_role="fallback",
    )
    model = llm.FallbackChatModel(primary=primary, fallback=fallback)

    bound = model.bind_tools(
        [_official_tool_schema()],
        tool_choice="auto",
    )
    primary_payload = bound.primary.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.primary.kwargs,
    )
    fallback_payload = bound.fallback.bound._get_request_payload(
        [HumanMessage(content="research")],
        **bound.fallback.kwargs,
    )

    assert primary_payload["tool_choice"] == "auto"
    assert primary_payload["extra_body"] == {
        "thinking": {"type": "disabled"}
    }
    assert "tool_choice" not in fallback_payload
    assert fallback_payload["extra_body"] == {
        "thinking": {"type": "enabled"}
    }
    assert bound.primary.bound.request_timeout == 120.0
    assert bound.fallback.bound.request_timeout == 120.0


def test_fallback_disabled_still_returns_capability_aware_model(monkeypatch):
    llm, _, _ = _reload_llm(
        monkeypatch,
        {
            "OPENAI_API_KEY": "test-key",
            "LLM_FALLBACK_MODEL": "none",
        },
    )

    model = llm.create_llm_model()

    assert isinstance(model, llm.CapabilityAwareChatModel)
    assert model.model_name == "deepseek-flash"


def test_matching_fallback_model_still_returns_capability_aware_model(monkeypatch):
    llm, _, _ = _reload_llm(
        monkeypatch,
        {
            "OPENAI_API_KEY": "test-key",
            "LLM_FALLBACK_MODEL": "deepseek-flash",
        },
    )

    model = llm.create_llm_model()

    assert isinstance(model, llm.CapabilityAwareChatModel)
    assert model.model_name == "deepseek-flash"


def test_fallback_chat_model_forwards_forced_tool_choice_to_compatible_models(monkeypatch):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    primary_leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    fallback_leaf = ToolBindingChatModel(
        model_name="deepseek-v4-flash",
        extra_body={"thinking": {"type": "enabled"}},
    )
    primary = llm.CapabilityAwareChatModel(wrapped=primary_leaf, model_role="primary")
    fallback = llm.CapabilityAwareChatModel(wrapped=fallback_leaf, model_role="fallback")
    model = llm.FallbackChatModel(primary=primary, fallback=fallback)

    model.bind_tools(["tool"], tool_choice="any")

    assert primary.last_bound_model is not primary_leaf
    assert fallback.last_bound_model is not fallback_leaf
    assert primary.last_bound_model.bind_calls[-1]["tool_choice"] == "any"
    assert fallback.last_bound_model.bind_calls[-1]["tool_choice"] == "any"
    assert primary.last_bound_model.extra_body == {"thinking": {"type": "disabled"}}
    assert fallback.last_bound_model.extra_body == {"thinking": {"type": "disabled"}}


def test_thinking_disabled_model_binds_original_for_forced_tool_choice(monkeypatch):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "disabled"}},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    model.bind_tools(["tool"], tool_choice="required")

    assert model.last_bound_model is leaf
    assert leaf.bind_calls[-1]["extra_body"] == {"thinking": {"type": "disabled"}}


def test_non_thinking_chat_alias_binds_original_for_forced_tool_choice(
    monkeypatch,
):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-chat",
        extra_body={"thinking": {"type": "disabled"}},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    model.bind_tools(["tool"], tool_choice="required")

    assert model.last_bound_model is leaf
    assert leaf.bind_calls[-1]["extra_body"] == {
        "thinking": {"type": "disabled"}
    }


def test_capability_wrapper_exposes_wrapped_model_profile(monkeypatch):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        profile={"structured_output": False, "max_input_tokens": 1000},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    assert model.profile == {"structured_output": False, "max_input_tokens": 1000}


def test_capability_adaptation_logs_only_allowlisted_fields(monkeypatch, caplog):
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}, "secret_payload": "do-not-log"},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    with caplog.at_level("INFO"):
        model.bind_tools(["sensitive tool schema"], tool_choice={"secret": "do-not-log"})

    assert "event=model_capability_adaptation" in caplog.text
    assert "reason=thinking_forced_tool_choice_conflict" in caplog.text
    assert "model_family=deepseek-v4" in caplog.text
    assert "model_role=single" in caplog.text
    assert "tool_choice_kind=tool_dict" in caplog.text
    assert "configured_thinking_mode=enabled" in caplog.text
    assert "effective_thinking_mode=disabled" in caplog.text
    assert "sensitive tool schema" not in caplog.text
    assert "do-not-log" not in caplog.text


def test_tool_choice_compatible_model_raises_when_model_copy_missing(monkeypatch):
    """_tool_choice_compatible_model must raise TypeError when model lacks model_copy."""
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    # Remove model_copy to simulate a model that doesn't support it
    object.__setattr__(leaf, "model_copy", None)
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    with pytest.raises(TypeError, match="without model_copy support"):
        model.bind_tools(["tool"], tool_choice="required")


@pytest.mark.parametrize("tool_choice", [42, 3.14, [1, 2]])
def test_unsupported_tool_choice_type_raises_typeerror(monkeypatch, tool_choice):
    """Unsupported tool_choice types must raise TypeError, not silently bypass adaptation."""
    llm, _, _ = _reload_llm(monkeypatch, {"OPENAI_API_KEY": "test-key"})
    leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    model = llm.CapabilityAwareChatModel(wrapped=leaf, model_role="single")

    with pytest.raises(TypeError, match="Unsupported tool_choice type"):
        model.bind_tools(["tool"], tool_choice=tool_choice)


def test_fallback_keeps_protocol_validation_strict_and_bounded(
    monkeypatch,
    caplog,
):
    llm, _, _ = _reload_llm(
        monkeypatch,
        {
            "LLM_MODEL": "gpt-4.1-mini",
            "LLM_FALLBACK_MODEL": "none",
            "OPENAI_API_KEY": "openai-test-key",
        },
    )

    def strict_leaf(model_name: str) -> DeepSeekThinkingChatModel:
        return DeepSeekThinkingChatModel(
            model=model_name,
            api_key="provider-test-key",
            base_url="https://api.deepseek.com",
            max_retries=0,
            extra_body={"thinking": {"type": "enabled"}},
        )

    model = llm.FallbackChatModel(
        primary=llm.CapabilityAwareChatModel(
            wrapped=strict_leaf("deepseek-v4-pro"),
            model_role="primary",
        ),
        fallback=llm.CapabilityAwareChatModel(
            wrapped=strict_leaf("deepseek-v4-flash"),
            model_role="fallback",
        ),
    )
    messages = [
        HumanMessage(content="sensitive-user-content"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "internet_search",
                    "args": {"query": "sensitive-query"},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(
            content="sensitive-tool-result",
            tool_call_id="call-1",
            name="internet_search",
        ),
    ]

    with (
        caplog.at_level("WARNING"),
        pytest.raises(DeepSeekReasoningProtocolError) as raised,
    ):
        model.invoke(messages)

    assert raised.value.code == "deepseek_reasoning_content_missing"
    assert "sensitive-user-content" not in caplog.text
    assert "sensitive-query" not in caplog.text
    assert "sensitive-tool-result" not in caplog.text


def test_structured_output_composition_remains_available(monkeypatch):
    llm, _, _ = _reload_llm(
        monkeypatch,
        {
            "LLM_MODEL": "gpt-4.1-mini",
            "LLM_FALLBACK_MODEL": "none",
            "OPENAI_API_KEY": "openai-test-key",
        },
    )
    primary_leaf = ToolBindingChatModel(
        model_name="deepseek-v4-pro",
        extra_body={"thinking": {"type": "enabled"}},
    )
    fallback_leaf = ToolBindingChatModel(
        model_name="deepseek-v4-flash",
        extra_body={"thinking": {"type": "enabled"}},
    )
    primary = llm.CapabilityAwareChatModel(
        wrapped=primary_leaf,
        model_role="primary",
    )
    fallback = llm.CapabilityAwareChatModel(
        wrapped=fallback_leaf,
        model_role="fallback",
    )
    model = llm.FallbackChatModel(
        primary=primary,
        fallback=fallback,
    )

    structured = model.with_structured_output(StructuredAnswer)

    assert structured is not None
    assert primary.last_bound_model is not primary_leaf
    assert fallback.last_bound_model is not fallback_leaf
    assert primary.last_bound_model.extra_body == {
        "thinking": {"type": "disabled"}
    }
    assert fallback.last_bound_model.extra_body == {
        "thinking": {"type": "disabled"}
    }
