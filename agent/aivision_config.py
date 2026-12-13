"""Offline environment checks shared by server startup and python -m agent.aivision_config."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import metadata, util
from ipaddress import ip_address
import json
import math
import os
import re
import sys
from urllib.parse import urlsplit


_BACKEND = "DRA_TRACING_BACKEND"
_MODE = "DRA_AIVISION_COLLECTION_MODE"
_TIMEOUT = "DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS"
_URL = "LANGFUSE_BASE_URL"
_TRACING = "LANGFUSE_TRACING_ENABLED"
_MEDIA = "LANGFUSE_MEDIA_UPLOAD_ENABLED"
_DISABLED = {"none", "off", "disabled", "false"}
_LEGACY = ("LANGCHAIN_TRACING", "LANGCHAIN_HANDLER")
_LEGACY_OFF = {"", "false", "False", "0"}
_LANGSMITH = (
    "LANGSMITH_TRACING", "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING_V2", "LANGSMITH_OTEL_ENABLED",
)
_PUBLIC_PREFIXES = ("DRA_AIVISION_", "LANGFUSE_", "AIVISION_", "OTEL_EXPORTER_OTLP_")
# Only fixed, recognized names may appear in diagnostics, never arbitrary env suffixes.
_OTLP_CONFLICTS = tuple(
    f"OTEL_EXPORTER_OTLP_{scope}{setting}"
    for scope in ("", "TRACES_")
    for setting in ("HEADERS", "ENDPOINT", "CERTIFICATE", "CLIENT_CERTIFICATE", "CLIENT_KEY")
)


def public_tracing_conflict(name: str, raw: str) -> bool:
    """Check the switch exception before matching non-empty settings by prefix."""
    if name in _LEGACY:
        return raw not in _LEGACY_OFF
    value = raw.strip().lower()
    if name in (_BACKEND, _TRACING, *_LANGSMITH):
        return bool(value) and value not in _DISABLED
    return bool(value) and name.startswith(_PUBLIC_PREFIXES)


def _diagnostic(code: str, names: list[str], why: str, fix: str) -> str:
    return json.dumps({"code": code, "offending_vars": names, "why": why, "fix": fix})


class AIVisionConfigError(RuntimeError):
    """Only fixed diagnostic text and variable names are safe to log."""

    def __init__(self, code: str, names: list[str], why: str, fix: str):
        super().__init__(_diagnostic(code, names, why, fix))


def _sdk_available() -> bool:
    try:
        return (
            util.find_spec("langfuse") is not None
            and metadata.version("langfuse") == "5.3.0"
            and metadata.version("opentelemetry-sdk") == "1.46.1"
            and metadata.version("opentelemetry-exporter-otlp-proto-http") == "1.46.1"
            and util.find_spec("opentelemetry.sdk.trace") is not None
            and util.find_spec("opentelemetry.exporter.otlp.proto.http.trace_exporter") is not None
        )
    except (ImportError, ValueError, OSError):
        return False


def _valid_origin(raw: str) -> bool:
    if not raw.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in raw):
        return False
    try:
        parts = urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        return False
    if not host or port == 0 or parts.scheme not in ("http", "https") or "%" in host:
        return False
    # Round-trip the complete authority to exclude userinfo, paths, empty
    # delimiters, malformed bracket suffixes and ambiguous port spellings.
    authority = f"[{host}]" if ":" in host else host
    if port is not None:
        authority += f":{port}"
    origin = f"{parts.scheme}://{authority}"
    if raw.lower() not in (origin, origin + "/"):
        return False
    try:
        address = ip_address(host)
    except ValueError:
        if len(host) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in host.split(".")
        ):
            return False
        if host == "langfuse.com" or host.endswith(".langfuse.com"):
            return False
        return host == "localhost" or (parts.scheme == "https" and not host.split(".")[-1].isdigit())
    return address.is_loopback or parts.scheme == "https"


def check_sdk_internal_metrics(env: Mapping[str, str]) -> None:
    # Langfuse 5.3.0's batch processor does not inherit the tracer's meter provider.
    key = "OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"
    value = env.get(key, "false").strip().lower()
    if value == "true":
        raise AIVisionConfigError(
            "aivision_internal_metrics_conflict", [key],
            "The batch processor can send SDK metrics to the host meter provider.",
            "Unset this switch or set it to false in the AI Vision process.",
        )
    if value != "false":
        raise AIVisionConfigError(
            "aivision_internal_metrics_invalid", [key],
            "The SDK logs invalid boolean settings verbatim.",
            "Unset this switch or set it to false in the AI Vision process.",
        )


def _check_conflicts(env: Mapping[str, str]) -> None:
    check_sdk_internal_metrics(env)
    aliases = [
        key for key in _LANGSMITH
        if env.get(key, "").strip().lower() not in _DISABLED | {"", "0", "no"}
    ]
    # langchain_core.utils.env.env_var_is_set tests raw values for the two
    # legacy switches. Even "off" would raise in AsyncCallbackManager.
    aliases.extend(
        key for key in _LEGACY if env.get(key, "") not in _LEGACY_OFF
    )
    if aliases:
        raise AIVisionConfigError(
            "aivision_tracing_conflict", aliases, "Parallel tracing is disabled.",
            "Unset all LangSmith and LangChain tracing switches.",
        )
    exporters = [key for key in _OTLP_CONFLICTS if env.get(key)]
    if exporters:
        raise AIVisionConfigError(
            "aivision_exporter_conflict", exporters, "Ambient OTLP settings can change transport.",
            "Unset the listed exporter settings.",
        )
    if env.get("OTEL_BSP_MAX_QUEUE_SIZE", "2048") != "2048":
        raise AIVisionConfigError(
            "aivision_queue_conflict", ["OTEL_BSP_MAX_QUEUE_SIZE"],
            "The batch queue must match the bounded pending-span limit.",
            "Unset OTEL_BSP_MAX_QUEUE_SIZE to use the pinned default of 2048.",
        )
    if env.get("LANGFUSE_DEBUG", "").strip().lower() == "true":
        raise AIVisionConfigError(
            "aivision_debug_forbidden", ["LANGFUSE_DEBUG"], "SDK debug logs can include raw span data.",
            "Unset LANGFUSE_DEBUG.",
        )
    if env.get(_MEDIA, "false").lower() not in ("false", "0"):
        raise AIVisionConfigError(
            "aivision_media_forbidden", [_MEDIA], "Privacy mode forbids media uploads.",
            "Set LANGFUSE_MEDIA_UPLOAD_ENABLED=false.",
        )
    if env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
        raise AIVisionConfigError(
            "aivision_sdk_disabled", ["OTEL_SDK_DISABLED"], "The provider cannot record spans.",
            "Unset OTEL_SDK_DISABLED.",
        )
    if env.get(_TRACING, "true").lower() != "true":
        raise AIVisionConfigError(
            "aivision_tracing_disabled", [_TRACING], "The SDK tracing switch conflicts with AI Vision.",
            "Unset LANGFUSE_TRACING_ENABLED.",
        )


@dataclass(frozen=True)
class AIVisionTracingConfig:
    base_url: str = field(repr=False)
    public_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    shutdown_timeout_seconds: float = 2.0

    @classmethod
    def from_env(cls) -> "AIVisionTracingConfig | None":
        env = os.environ
        if env.get("DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH", "").strip().lower() == "true":
            conflicts = {key for key, value in env.items() if public_tracing_conflict(key, value)}
            if conflicts:
                known = {
                    _BACKEND, _MODE, _TIMEOUT, _URL, _TRACING, _MEDIA, *_LANGSMITH, *_LEGACY, *_OTLP_CONFLICTS,
                    "LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_DEBUG",
                }
                names = sorted(conflicts & known) or ["DECISION_RESEARCH_AGENT_PUBLIC_RESEARCH"]
                raise AIVisionConfigError(
                    "aivision_public_forbidden", names,
                    "Dedicated Public Research excludes tracing.",
                    "Remove tracing switches and AI Vision, Langfuse and OTLP exporter settings.",
                )
            return None
        backend = env.get(_BACKEND, "").strip().lower()
        if backend in ("", "none", "langsmith"):
            return None
        if backend != "aivision":
            raise AIVisionConfigError(
                "aivision_backend_invalid", [_BACKEND], "Unknown tracing backend.",
                "Select none, langsmith or aivision.",
            )
        _check_conflicts(env)
        if env.get(_MODE, "privacy") != "privacy":
            raise AIVisionConfigError(
                "aivision_mode_invalid", [_MODE], "Ordinary Research permits privacy mode only.",
                "Set DRA_AIVISION_COLLECTION_MODE=privacy.",
            )
        base_url = env.get(_URL, "")
        if not _valid_origin(base_url):
            raise AIVisionConfigError(
                "aivision_origin_invalid", [_URL], "An explicit AI Vision origin is required.",
                "Use loopback HTTP or self-hosted HTTPS without credentials, path, query or fragment.",
            )
        invalid = [
            name for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
            if not re.fullmatch(r"[!-~]+", env.get(name, ""))
            or (name == "LANGFUSE_PUBLIC_KEY" and ":" in env[name])
        ]
        if invalid:
            raise AIVisionConfigError(
                "aivision_credentials_invalid", invalid, "Basic authentication requires two valid keys.",
                "Inject both AI Vision project keys without whitespace or a colon in the public key.",
            )
        try:
            timeout = float(env.get(_TIMEOUT, "2.0"))
        except ValueError:
            timeout = 0
        if not math.isfinite(timeout) or timeout <= 0:
            raise AIVisionConfigError(
                "aivision_timeout_invalid", [_TIMEOUT], "Shutdown needs a finite positive deadline.",
                "Set DRA_AIVISION_SHUTDOWN_TIMEOUT_SECONDS to a positive number such as 2.0.",
            )
        if not _sdk_available():
            raise AIVisionConfigError(
                "aivision_sdk_unavailable", [_BACKEND], "The pinned optional tracing SDK is unavailable.",
                "Install requirements-observability.txt over the release lock in this environment.",
            )
        return cls(base_url.rstrip("/"), env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_SECRET_KEY"], timeout)


def main() -> int:
    try:
        config = AIVisionTracingConfig.from_env()
    except AIVisionConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    if config is None:
        print(_diagnostic("aivision_disabled", [], "AI Vision is not selected.", "No action required."))
    else:
        print(_diagnostic(
            "aivision_ready", [], "Local configuration passed. No endpoint was contacted.",
            "Start the server with this same environment.",
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
