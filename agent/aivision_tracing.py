"""Process-owned opt-in diagnostics. No optional SDK imports on the default path."""
from __future__ import annotations

import asyncio
import atexit
from contextlib import ExitStack, contextmanager
import json
import logging
import os
import re
import threading
import time
from uuid import uuid4

from agent.aivision_config import AIVisionConfigError, AIVisionTracingConfig, check_sdk_internal_metrics
from agent.profile_registry import GENERIC_FAMILY_PROFILE_IDS, TALENT_PROFILE
from agent.research_deployment import PUBLIC_RESEARCH_ENABLED

_LOG = logging.getLogger(__name__)
_PROFILES = GENERIC_FAMILY_PROFILE_IDS | {TALENT_PROFILE.profile_id}
_active: AIVisionTracingRuntime | None = None
_warned = False


def active_runtime() -> AIVisionTracingRuntime | None:
    return _active


def _partial(stage: str) -> None:
    _LOG.warning("aivision partial_trace stage=%s", stage)


class AIVisionTracingRuntime:
    """Own the sole private provider and its bounded, daemon-backed queue."""

    def __init__(self, config: AIVisionTracingConfig):
        check_sdk_internal_metrics(os.environ)

        from langfuse import Langfuse
        from langfuse._client.resource_manager import LangfuseResourceManager
        from opentelemetry.metrics import NoOpMeterProvider
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import SpanLimits, TracerProvider
        from opentelemetry.sdk.trace.sampling import ALWAYS_ON

        from agent.aivision_sanitizer import SanitizingSpanExporter

        self.config = config
        self.accepting = True
        # 5.3.0 caches a provider/exporter by public key. Reusing another
        # client's resource manager could bypass the single privacy exit.
        with LangfuseResourceManager._lock:
            if config.public_key in LangfuseResourceManager._instances:
                raise AIVisionConfigError(
                    "aivision_client_conflict", ["LANGFUSE_PUBLIC_KEY"],
                    "Another SDK client owns this project in this process.",
                    "Use one ordinary Research tracing session per process.",
                )
            # Keep ambient OTel resource detection and truncation away from
            # correlation fields. The exporter rebuilds the wire resource.
            self.provider = TracerProvider(
                shutdown_on_exit=False, sampler=ALWAYS_ON, resource=Resource({}),
                meter_provider=NoOpMeterProvider(),
                span_limits=SpanLimits(
                    max_attributes=128, max_span_attributes=128, max_events=0, max_links=0,
                    max_event_attributes=0, max_link_attributes=0,
                    max_attribute_length=65536, max_span_attribute_length=65536,
                ),
            )
            self.exporter = SanitizingSpanExporter(
                base_url=config.base_url, public_key=config.public_key, secret_key=config.secret_key,
            )
            # MediaManager and its consumers both read this setting at construction.
            media_configured = "LANGFUSE_MEDIA_UPLOAD_ENABLED" in os.environ
            os.environ.setdefault("LANGFUSE_MEDIA_UPLOAD_ENABLED", "false")
            try:
                self.client = Langfuse(
                    base_url=config.base_url, public_key=config.public_key,
                    secret_key=config.secret_key, tracer_provider=self.provider,
                    span_exporter=self.exporter, should_export_span=self.exporter.admit,
                    flush_at=64, flush_interval=5, sample_rate=1.0, timeout=5,
                    media_upload_thread_count=1,
                )
            finally:
                if not media_configured:
                    os.environ.pop("LANGFUSE_MEDIA_UPLOAD_ENABLED", None)
            # Separate from TracerProvider.shutdown_on_exit. A second SDK
            # flush at interpreter exit would defeat the monotonic deadline.
            atexit.unregister(self.client._resources.shutdown)

    def stop_admission(self) -> None:
        global _active
        self.accepting = False
        if _active is self:
            _active = None

    def _cleanup(self) -> None:
        from langfuse._client.resource_manager import LangfuseResourceManager

        # 5.3.0 keeps the entry after shutdown. Competing SDK clients can
        # hold the registry lock, so even this step belongs on the daemon.
        with LangfuseResourceManager._lock:
            instances = LangfuseResourceManager._instances
            if instances.get(self.config.public_key) is self.client._resources:
                del instances[self.config.public_key]
        for label, action in (
            ("flush", self.client.flush),
            ("client_shutdown", self.client.shutdown),
            ("provider_shutdown", self.provider.shutdown),
            ("http_close", self.client._resources.httpx_client.close),
        ):
            try:
                action()
            except (Exception, asyncio.CancelledError):
                _partial(label)

    def freeze_and_drain(self) -> None:
        deadline = time.monotonic() + self.config.shutdown_timeout_seconds
        self.exporter.set_deadline(deadline)
        worker = threading.Thread(target=self._cleanup, name="aivision-drain", daemon=True)
        try:
            worker.start()
            worker.join(max(0.0, deadline - time.monotonic()))
            if worker.is_alive():
                _partial("deadline")
        finally:
            self.exporter.finish()


@contextmanager
def aivision_tracing_session():
    """Validate before startup. The application settles between stop and drain."""
    global _active
    config = AIVisionTracingConfig.from_env()
    if config is None:
        yield None
        return
    if PUBLIC_RESEARCH_ENABLED or _active is not None:
        raise AIVisionConfigError(
            "aivision_session_unavailable", ["DRA_TRACING_BACKEND"],
            "This process cannot start another tracing session.",
            "Enable one session on an ordinary Research process only.",
        )
    try:
        _active = runtime = AIVisionTracingRuntime(config)
    except AIVisionConfigError:
        raise
    except Exception:
        raise AIVisionConfigError(
            "aivision_startup_failed", ["DRA_TRACING_BACKEND"],
            "The private SDK provider could not start.",
            "Check the optional lock and remove conflicting SDK settings.",
        ) from None
    previous_level = _LOG.level
    if previous_level == logging.NOTSET:
        _LOG.setLevel(logging.INFO)
    try:
        yield runtime
    finally:
        runtime.stop_admission()
        try:
            runtime.freeze_and_drain()
        except (Exception, asyncio.CancelledError):
            _partial("cleanup")
        finally:
            _LOG.setLevel(previous_level)


class StreamCancellationGuard:
    """Close unfinished framework observations before ending the segment."""

    def __init__(self, callback):
        self.callback = callback

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.callback.close_pending(exc)
        except (Exception, asyncio.CancelledError):
            _partial("stream_close")
        return False


class AIVisionSegmentTracer:
    """One root and one callback instance per admitted harness segment."""

    def __init__(self, runtime, stack, run_id, segment_id, profile_id):
        from langfuse import propagate_attributes
        from opentelemetry import context

        from agent._aivision_callback import ResearchCallback

        # Legacy callers may supply only thread_id. Never derive an exported
        # identity from it, even when it happens to look like a DRA run ID.
        if not run_id or not re.fullmatch(r"run_[0-9a-f]{32}", run_id):
            run_id = "run_" + uuid4().hex
        if segment_id != run_id + "_seg_000":
            segment_id = run_id + "_seg_000"
        metadata = dict(run_id=run_id, segment_id=segment_id, profile_id=profile_id,
                        collection_mode="privacy")
        stack.callback(context.detach, context.attach(context.Context()))
        stack.enter_context(propagate_attributes(metadata=metadata))
        self.root = stack.enter_context(
            runtime.client.start_as_current_observation(name="dra.research_segment")
        )
        self.callback = ResearchCallback(public_key=runtime.config.public_key)
        _LOG.info(
            "aivision segment_start run_id=%s segment_id=%s trace_id=%s profile_id=%s collection_mode=privacy",
            run_id, segment_id, self.root.trace_id, profile_id,
        )

    def stream_scope(self):
        return StreamCancellationGuard(self.callback)

    def mark_failed(self, error: BaseException) -> None:
        metadata = None
        if isinstance(error, (asyncio.CancelledError, TimeoutError)):
            metadata = {"stream_cancelled": True, "stream_complete": False}
        self.root.update(level="ERROR", metadata=metadata)


@contextmanager
def _isolated_callbacks():
    from langchain_core.runnables.config import var_child_runnable_config
    from langchain_core.tracers.context import tracing_v2_callback_var
    from langsmith import tracing_context

    token = tracing_v2_callback_var.set(None)
    # LangGraph merges ambient callbacks and metadata even with a fresh
    # thread_id. Keep only the callbacks and identities attached by DRA.
    child = var_child_runnable_config.set(None)
    try:
        with tracing_context(enabled=False, parent=False):
            yield
    finally:
        var_child_runnable_config.reset(child)
        tracing_v2_callback_var.reset(token)


def _warn_inactive() -> None:
    global _warned
    if not _warned:
        _warned = True
        _LOG.warning(json.dumps({
            "code": "aivision_runtime_inactive",
            "offending_vars": ["DRA_TRACING_BACKEND"],
            "why": "No active Research tracing session.",
            "fix": "Start the configured server lifespan before running Research.",
        }))


@contextmanager
def research_segment(*, runtime, run_id, segment_id, profile_id):
    """Bind one observer without changing business exceptions or shared models."""
    if PUBLIC_RESEARCH_ENABLED:
        with _isolated_callbacks():
            yield None
        return

    runtime = runtime or active_runtime()
    backend = os.getenv("DRA_TRACING_BACKEND", "").strip().lower()
    if profile_id not in _PROFILES or (
        runtime is None and backend not in {"none", "aivision"}
    ):
        yield None
        return

    with _isolated_callbacks():
        if runtime is None or not runtime.accepting:
            if backend == "aivision":
                _warn_inactive()
            yield None
            return
        stack = ExitStack()
        segment = None
        try:
            segment = AIVisionSegmentTracer(runtime, stack, run_id, segment_id, profile_id)
        except (Exception, asyncio.CancelledError):
            _partial("segment_start")
        try:
            yield segment
        except BaseException as error:
            if segment is not None:
                try:
                    segment.mark_failed(error)
                except (Exception, asyncio.CancelledError):
                    _partial("segment_error")
            raise
        finally:
            # Close with no business exception injected into the SDK. It can
            # neither swallow it nor serialize its text into root attributes.
            try:
                stack.close()
            except (Exception, asyncio.CancelledError):
                _partial("segment_close")
