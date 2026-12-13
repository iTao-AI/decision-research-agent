"""Single privacy exit for the optional Langfuse 5.3.0 Research runtime."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
import json
import logging
from pathlib import Path
import re
from threading import Lock
import time

import requests
from opentelemetry.exporter.otlp.proto.http import Compression
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.metrics import NoOpMeterProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, Status, StatusCode

from agent.model_routing import DEEPSEEK_FLASH_MODEL
from agent.profile_registry import GENERIC_FAMILY_PROFILE_IDS, GENERIC_POLICY, TALENT_PROFILE
from agent.source_url_policy import MAX_SEARCH_RESULTS, is_publishable_source_url

_LOG = logging.getLogger(__name__)
_OBS = "langfuse.observation."
_META = "langfuse.trace.metadata."
_ROOT = "dra.research_segment"
_PROFILES = {json.dumps(p) for p in (*GENERIC_FAMILY_PROFILE_IDS, TALENT_PROFILE.profile_id)}
_TOOLS = frozenset({
    *GENERIC_POLICY.allowed_tools, "internet_search", "list_sql_tables", "get_table_data",
    "execute_sql_query", "get_assistant_list", "create_ask_delete",
})
_NAMES = _TOOLS | {"coordinator", *GENERIC_POLICY.subagents, "talent-hiring-signal-researcher"}
_MODELS = frozenset({
    DEEPSEEK_FLASH_MODEL, "deepseek-v4-flash", "deepseek-chat", "deepseek-reasoner",
    "deepseek-v4-pro", "qwen-max", "gpt-4.1-mini", "gpt-5", "gpt-5-mini",
})
_PROVIDERS = {
    value: provider
    for provider in ("deepseek", "openai", "qwen", "dashscope")
    for value in (provider, json.dumps(provider))
}
_SCOPE = InstrumentationScope("langfuse-sdk", "5.3.0")
_USAGE_KEYS = {"input", "output", "total", "input_cache_read", "input_cache_creation", "output_reasoning"}
_TOKEN_KEYS = (
    "input_tokens", "output_tokens", "total_tokens", "cache_read.input_tokens",
    "cache_creation.input_tokens", "reasoning.output_tokens",
)
_TIMESTAMP = re.compile(r'"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)"', re.ASCII)
_RUN_ID = re.compile(r'"(run_[a-f0-9]{32})"')
_TIMEOUT_SECONDS = 2.0


def _service_version() -> str:
    try:
        version = Path(__file__).resolve().parents[1].joinpath("VERSION").read_text("ascii").strip()
    except (OSError, UnicodeError):
        return "unknown"  # The slim backend image may omit the repository version file.
    return version if re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version) else "unknown"


_RESOURCE = Resource({
    "service.name": "decision-research-agent", "service.version": _service_version(),
    "telemetry.sdk.language": "python", "agentic.collection.mode": "privacy",
})


def _valid_count(value: object) -> bool:
    return type(value) is int and 0 <= value < 2**63


def _unique_counts(pairs):
    result = {}
    for key, value in pairs:
        if key in result or key not in _USAGE_KEYS or (value is not None and not _valid_count(value)):
            raise ValueError("invalid usage")
        result[key] = value
    return result


def _usage(raw: Mapping, attrs: dict) -> None:
    for suffix in _TOKEN_KEYS:
        key = "gen_ai.usage." + suffix
        if _valid_count(raw.get(key)):
            attrs[key] = raw[key]

    details = raw.get(_OBS + "usage_details")
    if type(details) is not str or len(details) > 2048:
        return
    try:
        counts = json.loads(details, object_pairs_hook=_unique_counts)
    except (ValueError, RecursionError):
        return
    if not isinstance(counts, dict) or not counts:
        return
    attrs[_OBS + "usage_details"] = json.dumps(counts, separators=(",", ":"))
    # Langfuse splits detail buckets out of input/output. Only reconstruct
    # inclusive OTel totals when all three provider counts reconcile.
    if None in counts.values() or not {"input", "output", "total"} <= counts.keys():
        return
    inputs = counts["input"] + counts.get("input_cache_read", 0) + counts.get("input_cache_creation", 0)
    outputs = counts["output"] + counts.get("output_reasoning", 0)
    if inputs + outputs == counts["total"]:
        attrs.setdefault("gen_ai.usage.input_tokens", inputs)
        attrs.setdefault("gen_ai.usage.output_tokens", outputs)
        attrs.setdefault("gen_ai.usage.total_tokens", counts["total"])


def _generation(raw: Mapping, attrs: dict) -> str:
    attrs["gen_ai.operation.name"] = "chat"
    for key in (_OBS + "model.name", "gen_ai.request.model", "gen_ai.response.model"):
        model = raw.get(key)
        if type(model) is str and model in _MODELS:
            attrs[key] = model
    model = attrs.get(_OBS + "model.name") or attrs.get("gen_ai.request.model")
    if model:
        attrs.setdefault("gen_ai.request.model", model)
    for key in ("gen_ai.provider.name", "gen_ai.system", _OBS + "metadata.ls_provider"):
        value = raw.get(key)
        if type(value) is str and value in _PROVIDERS:
            attrs["gen_ai.provider.name"] = attrs["gen_ai.system"] = _PROVIDERS[value]
            break
    stamp = raw.get(_OBS + "completion_start_time")
    if type(stamp) is str and _TIMESTAMP.fullmatch(stamp):
        try:
            datetime.fromisoformat(stamp[1:-1])
        except ValueError:
            pass
        else:
            attrs[_OBS + "completion_start_time"] = stamp
    _usage(raw, attrs)
    return "chat." + model if model else "unknown_span"


_TOOL_MESSAGE_KEYS = {
    "type", "name", "content", "tool_call_id", "status", "id",
    "additional_kwargs", "response_metadata", "artifact",
}
_TOOL_OUTPUT_LIMIT = 64 * 1024
_SEARCH_TEXT_KEYS = {"title", "content", "raw_content", "published_date", "favicon"}


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("ambiguous tool result")
    return obj


def _search_results(text: str) -> bool:
    # internet_search returns the filtered response dict. A ToolCall stringifies
    # it exactly once inside ToolMessage.content. Never interpret row text.
    data = json.loads(text, object_pairs_hook=_unique_object)
    if type(data) is not dict or data.keys() != {"results"}:
        return False
    rows = data["results"]
    if type(rows) is not list or len(rows) > MAX_SEARCH_RESULTS:
        return False
    for row in rows:
        if type(row) is not dict or not is_publishable_source_url(row.get("url")):
            return False
        if not row.keys() <= _SEARCH_TEXT_KEYS | {"url", "score"}:
            return False
        if any(row.get(k) is not None and type(row[k]) is not str for k in _SEARCH_TEXT_KEYS):
            return False
        if "score" in row and (type(row["score"]) not in (float, int) or not 0 <= row["score"] <= 1):
            return False
    return True


def _tool_outcome(name: str, output: object) -> StatusCode:
    """Return only a closed status. Never copy any part of the inspected result."""
    # The provider also caps span attributes at 65536 characters. Equality
    # may mean truncation. Bound the allocation before checking UTF-8 bytes.
    if name not in _TOOLS or type(output) is not str or len(output) >= _TOOL_OUTPUT_LIMIT:
        return StatusCode.UNSET
    try:
        if len(output.encode("utf-8")) >= _TOOL_OUTPUT_LIMIT:
            return StatusCode.UNSET
        text = output
        if output.lstrip().startswith("{"):
            message = json.loads(output, object_pairs_hook=_unique_object)
            if (message.keys() != _TOOL_MESSAGE_KEYS or message["type"] != "tool"
                    or message["name"] != name or message["status"] not in ("success", "error")
                    or type(message["tool_call_id"]) is not str or not message["tool_call_id"].strip()
                    or message["id"] is not None or message["artifact"] is not None
                    or message["additional_kwargs"] != {} or message["response_metadata"] != {}):
                return StatusCode.UNSET
            text = message["content"]
            if type(text) is not str or len(text.encode("utf-8")) >= _TOOL_OUTPUT_LIMIT:
                return StatusCode.UNSET
            if message["status"] == "error" and text.strip():
                return StatusCode.ERROR
            if name == "internet_search" and text.lstrip().startswith("{"):
                return StatusCode.OK if _search_results(text) else StatusCode.UNSET
        if text.startswith("[tool_error "):
            return StatusCode.ERROR
        # DeepAgents task can return a plain rejection with status=success.
        # File tools also have textual refusals. Only recognize the pinned
        # write acknowledgement; leave other framework envelopes unknown.
        if name in GENERIC_POLICY.allowed_tools:
            if name == "write_file" and re.fullmatch(r"Updated file /workspace/[^\r\n]+", text):
                return StatusCode.OK
            return StatusCode.UNSET
        # The SDK serializes other object types as JSON. Fail closed on
        # containers, quoted strings, truncated structures and scalar values.
        plain = text.strip()
        if (not plain or plain[0] in '{"[]}\ufeff'
                or plain in {"true", "false", "null", "NaN", "Infinity", "-Infinity"}
                or re.fullmatch(r"[-+0-9.eE]+", plain)):
            return StatusCode.UNSET
        return StatusCode.OK
    except (ValueError, RecursionError):
        return StatusCode.UNSET


def _context(ctx: SpanContext) -> SpanContext:
    if type(ctx.trace_id) is not int or type(ctx.span_id) is not int or not ctx.is_valid:
        raise ValueError("invalid context")
    return SpanContext(ctx.trace_id, ctx.span_id, is_remote=False)


def _project(span: ReadableSpan, raw: Mapping, run_id: str) -> ReadableSpan:
    scope = span.instrumentation_scope
    if not scope or (scope.name, scope.version) != (_SCOPE.name, _SCOPE.version):
        raise ValueError("invalid SDK scope")
    segment = raw.get(_META + "segment_id")
    profile = raw.get(_META + "profile_id")
    if (run_id == "unknown" or type(segment) is not str
            or segment != json.dumps(run_id + "_seg_000")
            or type(profile) is not str or profile not in _PROFILES
            or raw.get(_META + "collection_mode") != '"privacy"'):
        raise ValueError("invalid correlation")
    attrs = {
        _META + "run_id": json.dumps(run_id), _META + "segment_id": segment,
        _META + "profile_id": profile, _META + "collection_mode": '"privacy"',
    }
    if (type(span.start_time) is not int or type(span.end_time) is not int
            or not 0 <= span.start_time <= span.end_time < 2**64):
        raise ValueError("invalid span timing")
    ctx = _context(span.context)
    parent = _context(span.parent) if span.parent is not None else None
    if parent is None:
        if span.name != _ROOT:
            raise ValueError("unexpected root")
        name = _ROOT
    else:
        if parent.trace_id != ctx.trace_id or parent.span_id == ctx.span_id:
            raise ValueError("invalid parent")
        name = span.name if type(span.name) is str and span.name in _NAMES else "unknown_span"

    kind = raw.get(_OBS + "type")
    if type(kind) is str and kind in ("span", "agent", "chain", "tool", "generation", "retriever"):
        attrs[_OBS + "type"] = kind
    if kind == "generation" and parent:
        name = _generation(raw, attrs)
    elif kind == "tool" and parent:
        attrs["gen_ai.operation.name"] = "execute_tool"
    level = raw.get(_OBS + "level")
    if type(level) is str and level in ("DEBUG", "DEFAULT", "WARNING", "ERROR"):
        attrs[_OBS + "level"] = level
    status = Status()
    if level == "ERROR" or span.status.status_code == StatusCode.ERROR:
        attrs[_OBS + "level"] = "ERROR"
        cancelled = (
            (kind == "generation" or name == _ROOT)
            and raw.get(_OBS + "metadata.stream_cancelled") == "true"
            and raw.get(_OBS + "metadata.stream_complete") == "false"
        )
        if cancelled:
            attrs[_OBS + "metadata.stream_cancelled"] = "true"
            attrs[_OBS + "metadata.stream_complete"] = "false"
        status = Status(StatusCode.ERROR, "stream_cancelled" if cancelled else "execution_error")
    elif kind == "tool":
        outcome = _tool_outcome(name, raw.get(_OBS + "output"))
        if outcome == StatusCode.ERROR:
            attrs[_OBS + "level"] = "ERROR"
            status = Status(StatusCode.ERROR, "tool_error")
        else:
            status = Status(outcome)
    elif span.status.status_code == StatusCode.OK:
        status = Status(StatusCode.OK)
    return ReadableSpan(
        name, context=ctx, parent=parent, resource=_RESOURCE, instrumentation_scope=_SCOPE,
        start_time=span.start_time, end_time=span.end_time, attributes=attrs, status=status,
    )


class _PrivacySession(requests.Session):
    """Rebuild the HTTP envelope for every OTLP attempt, including retries."""

    def __init__(self, endpoint: str, authorization: str):
        super().__init__()
        self.trust_env = False
        self.endpoint = endpoint
        self.authorization = authorization
        self.deadline = float("inf")

    def request(self, method, url, *, data=None, timeout=None, **kwargs):
        # OTLP 1.46.1 merges environment headers before calling request().
        # Prepare without session cookies or ambient headers. Explicit TLS
        # settings also supersede OTLP certificate environment defaults.
        if method != "POST" or url != self.endpoint:
            raise ValueError("invalid collector request")
        try:
            prepared = requests.Request("POST", self.endpoint, data=data, headers={
                "Authorization": self.authorization, "Content-Type": "application/x-protobuf",
                "Content-Encoding": "gzip", "User-Agent": "decision-research-agent",
            }).prepare()
            remaining = min(timeout, self.deadline - time.monotonic())
            if remaining <= 0:
                raise TimeoutError
            with self.send(prepared, timeout=remaining, stream=True, allow_redirects=False,
                           proxies={}, verify=True, cert=None) as response:
                if 200 <= response.status_code < 300:
                    return response
        except Exception:
            pass
        finally:
            self.cookies.clear()
        # Never hand raw exception text, redirect locations, server reason
        # strings or retryable response codes back to the OTLP logger/client.
        raise RuntimeError("collector_unavailable")


def _safe_run_id(raw: Mapping) -> str:
    value = raw.get(_META + "run_id")
    match = _RUN_ID.fullmatch(value) if type(value) is str else None
    return match[1] if match else "unknown"


def _span_key(span: ReadableSpan) -> tuple[int, int]:
    ctx = _context(span.context)
    return ctx.trace_id, ctx.span_id


def _log_drops(dropped: Mapping[str, int]) -> None:
    for run_id, count in dropped.items():
        _LOG.warning("aivision partial_trace run_id=%s count=%d", run_id, count)


class SanitizingSpanExporter(SpanExporter):
    """OTel owns batching. Projection is independent per span, including partial batches."""

    def __init__(self, *, base_url: str, public_key: str, secret_key: str):
        endpoint = base_url.rstrip("/") + "/api/public/otel/v1/traces"
        authorization = "Basic " + b64encode(f"{public_key}:{secret_key}".encode()).decode("ascii")
        self._session = _PrivacySession(endpoint, authorization)
        self._target = OTLPSpanExporter(
            endpoint=endpoint, session=self._session, compression=Compression.Gzip,
            meter_provider=NoOpMeterProvider(),
            timeout=_TIMEOUT_SECONDS, max_request_size=2 * 1024 * 1024,
        )
        self._lock = Lock()
        self._closed = False
        self._finished = False
        self._pending: dict[tuple[int, int], str] = {}
        self.dropped_count = 0

    def _count(self, amount: int) -> None:
        # Called under _lock. Never hold the admission lock during I/O.
        self.dropped_count = min(2**63 - 1, self.dropped_count + amount)

    def admit(self, span: ReadableSpan) -> bool:
        """Langfuse probes at start and again before enqueueing the ended span."""
        run_id = "unknown"
        try:
            if span.end_time is None:
                return self._session.deadline == float("inf")
            run_id = _safe_run_id(span.attributes or {})
            key = _span_key(span)
        except Exception:
            key = None
        with self._lock:
            if (key is not None and self._session.deadline == float("inf")
                    and len(self._pending) < 2048 and key not in self._pending):
                self._pending[key] = run_id
                return True
            self._count(1)
        _log_drops({run_id: 1})
        return False

    def set_deadline(self, deadline: float) -> None:
        """Close admission immediately. Previously admitted batches may still drain."""
        with self._lock:
            self._session.deadline = min(self._session.deadline, deadline)

    def finish(self) -> None:
        """Seal the drain synchronously, even if the SDK daemon is still blocked."""
        with self._lock:
            self._session.deadline = 0.0
            self._finished = True
            dropped = Counter(self._pending.values())
            self._count(len(self._pending))
            self._pending.clear()
        _log_drops(dropped)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        if self._finished:
            return SpanExportResult.FAILURE
        keys = []
        projected = []
        roots = set()
        sending = Counter()
        dropped = Counter()
        for span in spans:
            run_id = "unknown"
            try:
                raw = span.attributes or {}
                run_id = _safe_run_id(raw)
                keys.append(_span_key(span))
                if self._closed or time.monotonic() >= self._session.deadline:
                    dropped[run_id] += 1
                    continue
                clean = _project(span, raw, run_id)
                if clean.parent is None:
                    if clean.context.trace_id in roots:
                        raise ValueError("duplicate segment root")
                    roots.add(clean.context.trace_id)
                projected.append(clean)
                sending[run_id] += 1
            except Exception:
                dropped[run_id] += 1
        if projected:
            try:
                sent = self._target.export(projected) == SpanExportResult.SUCCESS
            except Exception:
                sent = False
            if not sent:
                dropped.update(sending)
        with self._lock:
            if self._finished:
                # finish() already counted all queued and unconfirmed spans.
                return SpanExportResult.FAILURE
            for key in keys:
                self._pending.pop(key, None)
            self._count(sum(dropped.values()))
        _log_drops(dropped)
        return SpanExportResult.FAILURE if dropped else SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._session.deadline = 0.0
        try:
            self._target.shutdown()
        except Exception:
            _LOG.warning("aivision exporter shutdown failed")
