"""Provider-free pre-start and dedicated deployment checks, with or without SDK."""
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from agent import aivision_config as config
from agent.research_deployment import validate_public_research_environment


ACTIVE = {
    "DRA_TRACING_BACKEND": "aivision",
    "LANGFUSE_BASE_URL": "http://127.0.0.1:4321",
    "LANGFUSE_PUBLIC_KEY": "pk-canary",
    "LANGFUSE_SECRET_KEY": "sk-canary",
}
PUBLIC = {
    "DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH": "true",
    "DECISION_RESEARCH_AGENT_DB_PATH": "/tmp/synthetic.db",
    "LLM_MODEL": "synthetic-model",
    "LLM_FALLBACK_MODEL": "disabled",
    "OPENAI_BASE_URL": "http://127.0.0.1:8731/v1",
    "OPENAI_API_KEY": "fixture",
    "TAVILY_API_KEY": "fixture",
}


def resolve(env):
    with patch.dict(os.environ, env, clear=True):
        return config.AIVisionTracingConfig.from_env()


def diagnostic(message):
    assert "canary" not in message
    payload = json.loads(message)
    assert set(payload) == {"code", "offending_vars", "why", "fix"}
    assert all(payload[key] for key in ("code", "why", "fix"))
    return payload


def assert_invalid(env, *names):
    with pytest.raises(config.AIVisionConfigError) as exc:
        resolve(env)
    assert diagnostic(str(exc.value))["offending_vars"] == list(names)


def test_bsp_queue_cannot_undercut_pending_accounting():
    assert_invalid({**ACTIVE, "OTEL_BSP_MAX_QUEUE_SIZE": "8"}, "OTEL_BSP_MAX_QUEUE_SIZE")


@pytest.mark.parametrize("value", ["true", "TRUE", " \tTrUe\n", "canary", "", "1", "off"])
def test_internal_metrics_conflict_is_scoped_to_ai_vision(value):
    key = "OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"
    assert_invalid({**ACTIVE, key: value}, key)
    for env in ({}, {"DRA_TRACING_BACKEND": "langsmith"}, {"DRA_TRACING_BACKEND": "none"}, PUBLIC):
        assert resolve({**env, key: value}) is None


@pytest.mark.parametrize("entry", ["session", "runtime"])
def test_invalid_internal_metrics_rejected_before_sdk_can_log_value(entry):
    # An independently initialized host reader can itself log malformed values.
    # Start with DRA alone so both output streams must be clean of the canary.
    code = """
import sys
from agent.aivision_config import AIVisionConfigError, AIVisionTracingConfig
from agent.aivision_tracing import AIVisionTracingRuntime, aivision_tracing_session

try:
    if sys.argv[1] == "session":
        with aivision_tracing_session():
            raise AssertionError("unexpected session")
    else:
        AIVisionTracingRuntime(AIVisionTracingConfig("http://127.0.0.1:4321", "offline", "offline"))
except AIVisionConfigError as exc:
    assert "langfuse" not in sys.modules
    print(exc)
"""
    key = "OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, entry],
        env={**ACTIVE, key: "canary", "PYTHON_DOTENV_DISABLED": "1"},
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0 and "canary" not in result.stderr
    assert diagnostic(result.stdout)["code"] == "aivision_internal_metrics_invalid"


@pytest.mark.parametrize("key", ["LANGCHAIN_TRACING", "LANGCHAIN_HANDLER"])
@pytest.mark.parametrize("value", ["off", "no", "FALSE", " false ", "disabled", "true"])
def test_legacy_callback_manager_rejects_false_looking_switches(key, value):
    from langchain_core.callbacks.manager import AsyncCallbackManager
    from langsmith import tracing_context

    env = {**ACTIVE, key: value}
    with patch.dict(os.environ, env, clear=True), tracing_context(enabled=False):
        with pytest.raises(RuntimeError, match="LangChainTracerV1"):
            AsyncCallbackManager.configure()
    assert_invalid(env, key)


@pytest.mark.parametrize("backend", [None, "none", "langsmith"])
def test_inactive_needs_no_sdk_or_credentials(backend):
    env = {"LANGCHAIN_TRACING": "true"}
    if backend:
        env["DRA_TRACING_BACKEND"] = backend
    with patch.object(config, "_sdk_available", side_effect=AssertionError):
        assert resolve(env) is None


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:3010", "http://[::1]:8080", "http://localhost",
    "https://self-hosted.example.org:9443", "https://10.0.0.12",
])
def test_explicit_origin_and_safe_repr(url):
    with patch.object(config, "_sdk_available", return_value=True):
        result = resolve(dict(ACTIVE, LANGFUSE_BASE_URL=url + "/", LANGSMITH_TRACING="false"))
    assert result.base_url == url
    assert result.public_key == "pk-canary" and result.secret_key == "sk-canary"
    assert result.shutdown_timeout_seconds == 2.0
    assert "canary" not in repr(result) and url not in repr(result)


@pytest.mark.parametrize("url", [
    "", "http://10.1.1.1", "http://localhost.example.com", "http://127.0.0.1:0",
    "https://cloud.langfuse.com", "https://US.CLOUD.LANGFUSE.COM./",
    "https://example.com/path", "https://example.com?", "https://example.com#",
    "https://user:canary@example.com", "https://@example.com", "https://bad host",
    "https://a%40b", "https://example.com:65536", "https://[::1",
    "https://[::1]canary", "https://example.com:", "https://example.com\n",
    "ftp://localhost", "http://localhost\\@127.0.0.1", "https://..",
])
def test_invalid_destination(url):
    assert_invalid(dict(ACTIVE, LANGFUSE_BASE_URL=url), "LANGFUSE_BASE_URL")


@pytest.mark.parametrize("name", [
    "LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2", "LANGSMITH_OTEL_ENABLED",
    "OTEL_EXPORTER_OTLP_HEADERS", "OTEL_EXPORTER_OTLP_TRACES_HEADERS",
    "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_CLIENT_KEY", "LANGFUSE_MEDIA_UPLOAD_ENABLED", "LANGFUSE_DEBUG",
])
def test_no_ambiguous_egress(name):
    value = "canary" if name.startswith("OTEL_") else "TRUE"
    assert_invalid({**ACTIVE, name: value}, name)


@pytest.mark.parametrize("name,value", [
    ("DRA_TRACING_BACKEND", "canary"), ("DRA_AIVISION_COLLECTION_MODE", "full-local"),
    ("LANGFUSE_PUBLIC_KEY", " "), ("LANGFUSE_SECRET_KEY", ""),
    ("LANGFUSE_PUBLIC_KEY", "a:b"), ("LANGFUSE_SECRET_KEY", "canary\n"),
    ("LANGFUSE_TRACING_ENABLED", "false"), ("OTEL_SDK_DISABLED", " TRUE "),
    *(("DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS", value)
      for value in ("0", "-1", "NaN", "inf", "1e999", "canary", "")),
])
def test_invalid_setting(name, value):
    assert_invalid({**ACTIVE, name: value}, name)


@pytest.mark.parametrize("name", ["DRA_TRACING_BACKEND", "LANGFUSE_TRACING_ENABLED"])
@pytest.mark.parametrize("value", ["", "none", "off", "disabled", "false", " FALSE "])
def test_public_allows_only_disabled_switches(name, value):
    env = {**PUBLIC, name: value}
    validate_public_research_environment(env)
    assert resolve(env) is None


@pytest.mark.parametrize("name,value", [
    ("DRA_TRACING_BACKEND", "langsmith"), ("DRA_TRACING_BACKEND", "aivision"),
    ("LANGFUSE_TRACING_ENABLED", "true"), ("LANGFUSE_TRACING_ENABLED", "0"),
    ("DRA_AIVISION_COLLECTION_MODE", "privacy"), ("DRA_AIVISION_FUTURE", "false"),
    ("LANGFUSE_SECRET_KEY", "false"), ("LANGFUSE_HOST", "http://127.0.0.1"),
    ("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://127.0.0.1"),
    ("AIVISION_FUTURE", "false"), ("LANGCHAIN_TRACING_V2", "true"),
    ("LANGCHAIN_TRACING", "true"), ("LANGCHAIN_HANDLER", "off"),
])
def test_public_denies_settings_even_with_defensive_switch(name, value):
    env = {**PUBLIC, "LANGFUSE_TRACING_ENABLED": "false", name: value}
    with pytest.raises(RuntimeError, match="^public_research_configuration_invalid$"):
        validate_public_research_environment(env)
    with pytest.raises(config.AIVisionConfigError) as exc:
        resolve(env)
    payload = diagnostic(str(exc.value))
    if name in ACTIVE or name in ("LANGFUSE_TRACING_ENABLED", "LANGCHAIN_TRACING_V2"):
        assert name in payload["offending_vars"]


def test_missing_credentials_need_both_variable_names():
    assert_invalid(
        {"DRA_TRACING_BACKEND": "aivision", "LANGFUSE_BASE_URL": ACTIVE["LANGFUSE_BASE_URL"]},
        "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
    )


def test_preflight_without_site_packages_or_server():
    def check(env):
        return subprocess.run(
            [sys.executable, "-S", "-m", "agent.aivision_config"],
            capture_output=True, text=True, env=env, check=False, timeout=10,
        )

    disabled = check({})
    assert disabled.returncode == 0 and not disabled.stderr
    assert diagnostic(disabled.stdout)["code"] == "aivision_disabled"
    missing = check(ACTIVE)
    assert missing.returncode == 2 and not missing.stdout
    assert diagnostic(missing.stderr)["code"] == "aivision_sdk_unavailable"
    conflict = check(dict(ACTIVE, OTEL_EXPORTER_OTLP_HEADERS="canary"))
    assert conflict.returncode == 2 and not conflict.stdout
    assert diagnostic(conflict.stderr)["offending_vars"] == ["OTEL_EXPORTER_OTLP_HEADERS"]
    key = "OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"
    metrics = check({**ACTIVE, key: " TrUe "})
    assert metrics.returncode == 2 and not metrics.stdout and "TrUe" not in metrics.stderr
    error = diagnostic(metrics.stderr)
    assert error["code"] == "aivision_internal_metrics_conflict"
    assert error["offending_vars"] == [key]
    invalid = check({**ACTIVE, key: "canary"})
    assert invalid.returncode == 2 and not invalid.stdout
    assert diagnostic(invalid.stderr)["code"] == "aivision_internal_metrics_invalid"


@pytest.mark.parametrize("package", ["langfuse", "opentelemetry-sdk", "opentelemetry-exporter-otlp-proto-http"])
def test_preflight_rejects_incompatible_versions(package):
    versions = {
        "langfuse": "5.3.0",
        "opentelemetry-sdk": "1.46.1",
        "opentelemetry-exporter-otlp-proto-http": "1.46.1",
        package: "0.0.1",
    }
    with patch.object(config.util, "find_spec", return_value=object()), patch.object(
        config.metadata, "version", side_effect=versions.__getitem__
    ):
        with pytest.raises(config.AIVisionConfigError) as exc:
            resolve(ACTIVE)
    assert diagnostic(str(exc.value))["code"] == "aivision_sdk_unavailable"


def test_optional_preflight_in_deployment_environment():
    pytest.importorskip("langfuse")
    result = subprocess.run(
        [sys.executable, "-m", "agent.aivision_config"],
        env=ACTIVE, capture_output=True, text=True, check=False, timeout=10,
    )
    assert result.returncode == 0 and not result.stderr
    assert diagnostic(result.stdout)["code"] == "aivision_ready"


def test_observability_lock_and_ci_are_separate():
    import yaml

    workflow = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())
    jobs = workflow["jobs"]
    job = next(j for j in jobs.values() if j["name"] == "Observability Optional Contract Tests")
    assert "requirements-observability.txt" not in str(jobs["backend"])
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert "-r constraints.txt" in commands and "-r requirements-observability.txt" in commands
    assert "scripts/check_dependency_compatibility.py" in commands
    assert "tests/test_aivision_*.py" in commands
    optional = Path("requirements-observability.txt").read_text().splitlines()
    assert "langfuse==5.3.0" in optional and "opentelemetry-sdk==1.46.1" in optional
    assert "langfuse" not in Path("constraints.txt").read_text()
