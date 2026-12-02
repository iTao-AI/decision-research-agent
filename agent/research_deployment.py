"""Startup configuration for an opt-in, public-source research process."""
from collections.abc import Mapping
import os
from pathlib import Path
from urllib.parse import urlsplit

from agent.source_url_policy import is_publishable_source_url


PUBLIC_RESEARCH_ENV = "DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH"
PUBLIC_RESEARCH_ENABLED = os.getenv(PUBLIC_RESEARCH_ENV, "").strip().lower() == "true"
PUBLIC_RESEARCH_PROFILES = frozenset({"generic", "generic-evidence-report"})
PUBLIC_RESEARCH_SUBAGENTS = ("network_search",)
_DISABLED = {"none", "off", "disabled", "false"}
_PRIVATE_CONNECTOR_PREFIXES = (
    "MYSQL_", "RAGFLOW_", "FIELDWORK_", "DRA_FIELDWORK_", "MKE_", "FEISHU_",
)
_UNSUPPORTED_SETTINGS = {
    "DECISION_RESEARCH_AGENT_ENABLE_BENCHMARK_FIXTURES",
    "DECISION_RESEARCH_AGENT_ENABLE_DURABLE_HITL",
    "DECISION_RESEARCH_AGENT_ENABLE_EVIDENCE_VERIFICATION",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGSMITH_OTEL_ENABLED",
}
_PROXY_SETTINGS = {
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "OPENAI_PROXY",
    "TAVILY_HTTP_PROXY", "TAVILY_HTTPS_PROXY",
}


def _explicit_model_endpoint(value: str) -> bool:
    try:
        endpoint = urlsplit(value)
        port = endpoint.port
    except ValueError:
        return False
    if (
        endpoint.query or endpoint.fragment
        or endpoint.username is not None or endpoint.password is not None
    ):
        return False
    if endpoint.scheme == "http":
        return endpoint.netloc in {f"127.0.0.1:{port}", f"[::1]:{port}"} and bool(port)
    return is_publishable_source_url(f"{endpoint.scheme}://{endpoint.netloc}")


def validate_public_research_environment(environ: Mapping[str, str]) -> None:
    def value(name: str) -> str:
        return environ.get(name, "").strip()

    model = value("LLM_MODEL")
    provider_base = value("OPENAI_BASE_URL")
    provider_key = value("OPENAI_API_KEY")
    if model.lower().startswith("deepseek"):
        provider_base = value("DEEPSEEK_API_BASE") or provider_base
        provider_key = value("DEEPSEEK_API_KEY") or provider_key

    if (
        not Path(value("DECISION_RESEARCH_AGENT_DB_PATH")).is_absolute()
        or not model
        or value("LLM_FALLBACK_MODEL").lower() not in _DISABLED
        or not _explicit_model_endpoint(provider_base)
        or not provider_key
        or not value("TAVILY_API_KEY")
        or value("API_SECRET")
        or any(
            raw.strip() and (
                name.startswith(_PRIVATE_CONNECTOR_PREFIXES)
                or name.upper() in _PROXY_SETTINGS
                or (
                    name in _UNSUPPORTED_SETTINGS
                    and raw.strip().lower() not in _DISABLED
                )
            )
            for name, raw in environ.items()
        )
    ):
        raise RuntimeError("public_research_configuration_invalid")
