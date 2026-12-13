"""Four synthetic traces for a local AI Vision v0.6.1 AIO, using Langfuse 5.3.0.

Use a fresh environment with PYTHON_DOTENV_DISABLED=1, AIVISION_AGENT_UUID,
AIVISION_SPACE_KEY and AIVISION_SPACE_ID. See docs/evidence/ai-vision-phase0.md.
"""
from __future__ import annotations

import argparse
import asyncio
from base64 import b64encode
from contextlib import contextmanager
from datetime import datetime
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from uuid import uuid4

import requests
from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler
from langsmith import tracing_context
from opentelemetry import context
from opentelemetry.exporter.otlp.proto.http import Compression
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, Status, StatusCode

from scripts.aivision_probe_readback import validate_trace

ROOT = "dra.research_segment"
OBS = "langfuse.observation."
META = "langfuse.trace.metadata."
CASES = ("normal", "slow", "cancel", "zero")


class ProbeError(RuntimeError):
    """Only fixed diagnostics and missing variable names may cross the CLI boundary."""


NAMES = {ROOT, "coordinator", "network_search", "task", "internet_search", "write_file",
         "read_file", "write_todos", "ls", "edit_file", "grep", "glob"}
SERVICE = Resource({
    "service.name": "decision-research-agent",
    "service.version": Path(__file__).resolve().parents[1].joinpath("VERSION").read_text().strip(),
    "telemetry.sdk.language": "python",
    "agentic.collection.mode": "privacy",
})


def check_origin(origin: str) -> None:
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9]\d{0,4})", origin, re.ASCII)
    if not match or int(match[1]) > 65535:
        raise ValueError("expected an explicit local AIO web port")


def _usage(raw, attrs):
    if not isinstance(raw, str) or len(raw) > 2048:
        return
    try:
        counts = json.loads(raw)
    except (ValueError, RecursionError):
        return
    allowed = {"input", "output", "total", "input_cache_read", "input_cache_creation",
               "output_reasoning"}
    if not isinstance(counts, dict) or not counts or not counts.keys() <= allowed:
        return
    if any(n is not None and (type(n) is not int or not 0 <= n < 2**63) for n in counts.values()):
        return
    attrs[OBS + "usage_details"] = json.dumps(counts)
    # Langfuse 5 subtracts detail buckets. OTel counts include them. Only
    # promote a balanced breakdown, otherwise let Native Query report gaps.
    if not {"input", "output", "total"} <= counts.keys() or None in counts.values():
        return
    inputs = counts["input"] + counts.get("input_cache_read", 0) + counts.get("input_cache_creation", 0)
    outputs = counts["output"] + counts.get("output_reasoning", 0)
    if inputs + outputs == counts["total"]:
        attrs["gen_ai.usage.input_tokens"] = inputs
        attrs["gen_ai.usage.output_tokens"] = outputs
        attrs["gen_ai.usage.total_tokens"] = counts["total"]


def _generation(raw, attrs):
    model = raw.get(OBS + "model.name")
    if model in ("dra-probe", "deepseek-flash"):
        attrs[OBS + "model.name"] = model
        attrs["gen_ai.request.model"] = model
        if raw.get("gen_ai.response.model") == model:
            attrs["gen_ai.response.model"] = model
    provider = raw.get("gen_ai.provider.name") or raw.get(OBS + "metadata.ls_provider")
    for name in ("synthetic", "deepseek"):
        if provider in (name, json.dumps(name)):
            attrs["gen_ai.provider.name"] = attrs["gen_ai.system"] = name
    attrs["gen_ai.operation.name"] = "chat"
    _usage(raw.get(OBS + "usage_details"), attrs)
    stamp = raw.get(OBS + "completion_start_time")
    if isinstance(stamp, str) and re.fullmatch(
        r'"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)"', stamp, re.ASCII
    ):
        datetime.fromisoformat(json.loads(stamp))
        attrs[OBS + "completion_start_time"] = stamp
    return "chat." + model if OBS + "model.name" in attrs else "unknown_span"


def _context(ctx):
    if ctx is not None:
        return SpanContext(ctx.trace_id, ctx.span_id, False, ctx.trace_flags)
    return None


def project(span: ReadableSpan, *, cancelled=False) -> ReadableSpan:
    """Rebuild a span from a closed vocabulary. Never copy SDK IO, errors or cost."""
    scope = span.instrumentation_scope
    if not scope or (scope.name, scope.version) != ("langfuse-sdk", "5.3.0"):
        raise ValueError("unexpected SDK scope")
    raw = span.attributes or {}
    attrs = {}
    for key in ("run_id", "segment_id"):
        value = raw.get(META + key)
        if isinstance(value, str) and re.fullmatch(r'"[0-9a-f]{32}"', value):
            attrs[META + key] = value
    for key, value in (("profile_id", '"generic"'), ("collection_mode", '"privacy"')):
        if raw.get(META + key) == value:
            attrs[META + key] = value
    kind = raw.get(OBS + "type")
    if kind in ("agent", "span", "chain", "tool", "generation", "retriever"):
        attrs[OBS + "type"] = kind
    name = span.name if span.name in NAMES else "unknown_span"
    if kind == "generation":
        name = _generation(raw, attrs)
    elif kind == "tool":
        attrs["gen_ai.operation.name"] = "execute_tool"
    level = raw.get(OBS + "level")
    if level in ("DEFAULT", "DEBUG", "WARNING", "ERROR"):
        attrs[OBS + "level"] = level
    status = Status()
    if level == "ERROR" or span.status.status_code == StatusCode.ERROR:
        status = Status(StatusCode.ERROR, "CancelledError" if cancelled else "execution_error")
        attrs[OBS + "level"] = "ERROR"
        if cancelled and (kind == "generation" or name == ROOT):
            attrs[OBS + "metadata.stream_cancelled"] = "true"
            attrs[OBS + "metadata.stream_complete"] = "false"
    return ReadableSpan(
        name, context=_context(span.context), parent=_context(span.parent), resource=SERVICE,
        attributes=attrs, instrumentation_scope=InstrumentationScope(scope.name, scope.version),
        status=status, start_time=span.start_time, end_time=span.end_time,
    )


class LocalSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.trust_env = False

    def send(self, request, **kwargs):
        kwargs["allow_redirects"] = False
        response = super().send(request, **kwargs)
        if response.is_redirect:
            raise ValueError("unexpected redirect")
        return response


class SanitizingSpanExporter(SpanExporter):
    def __init__(self, target):
        self.target = target
        self.failed = False
        self.sent = {}
        self.cancellation_trace = None

    def export(self, spans):
        try:
            clean = [project(s, cancelled=f"{s.context.trace_id:032x}" == self.cancellation_trace)
                     for s in spans]
            result = self.target.export(clean)
            if result == SpanExportResult.SUCCESS:
                for span in clean:
                    key = f"{span.context.trace_id:032x}"
                    self.sent[key] = self.sent.get(key, 0) + 1
                return result
        except Exception:
            pass
        self.failed = True
        return SpanExportResult.FAILURE

    def shutdown(self):
        self.target.shutdown()


@contextmanager
def session(origin, project_id, key):
    check_origin(origin)
    if version("langfuse") != "5.3.0" or version("opentelemetry-sdk") != "1.46.1":
        raise ProbeError("expected langfuse 5.3.0 and opentelemetry-sdk 1.46.1")
    if any(k.startswith(("OTEL_", "LANGFUSE_", "LANGSMITH_", "LANGCHAIN_", "MYSQL_", "RAGFLOW_"))
           for k in os.environ):
        raise ProbeError("remove ambient tracing and private connector settings")
    if not (project_id and key and os.environ.get("PYTHON_DOTENV_DISABLED") == "1"):
        raise ProbeError("set PYTHON_DOTENV_DISABLED=1 with local project credentials")
    os.environ["LANGFUSE_MEDIA_UPLOAD_ENABLED"] = "false"
    provider = TracerProvider(shutdown_on_exit=False)
    auth = b64encode(f"{project_id}:{key}".encode()).decode()
    exporter = SanitizingSpanExporter(OTLPSpanExporter(
        endpoint=origin + "/api/public/otel/v1/traces", headers={"Authorization": "Basic " + auth},
        timeout=5, compression=Compression.Gzip, session=LocalSession(),
    ))
    client = Langfuse(public_key=project_id, secret_key=key, base_url=origin,
                      tracer_provider=provider, span_exporter=exporter)
    try:
        yield client, exporter
    finally:
        try:
            client.shutdown()
        finally:
            provider.shutdown()


async def record(client, exporter, project_id, case, run, workspace):
    ids = {"run_id": uuid4().hex, "segment_id": uuid4().hex}
    token = context.attach(context.Context())
    cancelled = False
    try:
        with tracing_context(enabled=False, parent=False), propagate_attributes(
            metadata={**ids, "profile_id": "generic", "collection_mode": "privacy"},
        ), client.start_as_current_observation(name=ROOT) as root:
            trace_id = root.trace_id
            # Only the synthetic cancellation fixture may label its errors
            # as cancellations. No exception text is used to classify them.
            if case == "cancel":
                exporter.cancellation_trace = trace_id
            try:
                await run(case, CallbackHandler(public_key=project_id), workspace, **ids)
            except asyncio.CancelledError as exc:
                if case != "cancel" or exc.args != ("probe-cancel",):
                    raise
                root.update(level="ERROR")
                cancelled = True
    finally:
        context.detach(token)
        client.flush()
    if cancelled != (case == "cancel") or exporter.failed or not exporter.sent.get(trace_id):
        raise ProbeError("incomplete probe export or missing cancellation")
    return {"case": case, **ids, "trace_id": trace_id, "sent": exporter.sent[trace_id]}


def fetch(aiv, origin, space, project_id, key, trace_id, home):
    """Use an empty CLI HOME so saved profiles cannot override the local target."""
    check_origin(origin)
    env = dict(HOME=str(home), AIVISION_ENDPOINT=origin, AIVISION_SPACE_ID=space,
               AIVISION_SPACE_KEY=key, AIVISION_AGENT_PRODUCT="langfuse")
    result = subprocess.run(
        [aiv, "query", "trace", "get", trace_id, "--format", "json", "--limit", "0",
         "--param", "sourceSystem=signoz", "--param", "agent_uuid=" + project_id],
        env=env, capture_output=True, timeout=12,
    )
    if result.returncode:
        raise RuntimeError("native query failed")
    with LocalSession() as http:
        response = http.get(origin + "/api/public/traces/" + trace_id,
                            auth=(project_id, key), timeout=10)
        if response.status_code != 200:
            raise RuntimeError("decoded query failed")
        return json.loads(result.stdout), response.json()


def readback(aiv, origin, space, project_id, key, receipt, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    trace_id = receipt["trace_id"]
    deadline = time.monotonic() + 35
    with tempfile.TemporaryDirectory() as home:
        while True:
            try:
                native, decoded = fetch(aiv, origin, space, project_id, key, trace_id, home)
                if (len(native["spans"]) == len(decoded["observations"]) == receipt["sent"]
                        and native["meta"]["complete"]):
                    break
            except (RuntimeError, KeyError, ValueError):
                pass
            if time.monotonic() >= deadline:
                raise ProbeError("incomplete platform readback, check project, CLI and trace history")
            time.sleep(2)
    for label, data in (("native", native), ("decoded", decoded)):
        (directory / f"{label}.json").write_text(json.dumps(data))
    fields = {k: v for k, v in receipt.items() if k != "sent"}
    return validate_trace(native, decoded=decoded, **fields)


async def main():
    from scripts.aivision_probe_harness import run_case

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aiv", type=Path, required=True, help="verified local aiv executable")
    parser.add_argument("--port", type=int, required=True, help="127.0.0.1 AIO web port")
    args = parser.parse_args()
    origin = f"http://127.0.0.1:{args.port}"
    names = ("AIVISION_AGENT_UUID", "AIVISION_SPACE_KEY", "AIVISION_SPACE_ID")
    missing = [k for k in names if not os.environ.get(k)]
    if missing:
        raise ProbeError("missing " + ", ".join(missing))
    project_id, key, space = (os.environ[k] for k in names)
    if not args.aiv.is_file() or not os.access(args.aiv, os.X_OK):
        raise ProbeError("expected executable --aiv")
    if not 1 <= args.port <= 65535:
        raise ProbeError("expected a valid local web port")
    aiv = args.aiv.resolve(strict=True)
    base = Path("output/aivision-probe") / uuid4().hex
    base.mkdir(mode=0o700, parents=True)
    print(base, flush=True)
    summaries = {}
    with session(origin, project_id, key) as (client, exporter):
        for case in CASES:
            folder = base / case
            try:
                receipt = await record(client, exporter, project_id, case, run_case, folder / "workspace")
            except Exception:
                raise ProbeError(f"{case} graph or OTLP export failed") from None
            (folder / "receipt.json").write_text(json.dumps(receipt))
            print(json.dumps(receipt), flush=True)
            try:
                summary = readback(aiv, origin, space, project_id, key, receipt, folder)
            except Exception:
                raise ProbeError(f"{case} readback failed, inspect the local receipt") from None
            summaries[case] = summary
            print(json.dumps(summary), flush=True)
    if summaries["slow"]["internet_search_ms"] - summaries["normal"]["internet_search_ms"] < 600:
        raise ProbeError("missing injected delay")
    (base / "summary.json").write_text(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(main())
    except ProbeError as error:
        raise SystemExit(f"probe failed ({error})") from None
    except Exception as error:
        raise SystemExit(f"probe failed ({type(error).__name__})") from None
