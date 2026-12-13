"""One fresh process per case because OTel's global meter provider is write-once."""
import json
import os
import sys

from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from agent.aivision_config import AIVisionConfigError, AIVisionTracingConfig
from agent.aivision_tracing import AIVisionTracingRuntime, aivision_tracing_session, research_segment


def exercise(case):
    url = os.environ["LANGFUSE_BASE_URL"]
    if case == "exporter":
        from test_aivision_sanitizer import SpanExportResult, exporter, span

        output = exporter(url)
        try:
            assert output.export([span()]) == SpanExportResult.SUCCESS
        finally:
            output.shutdown()
    elif case == "runtime":
        # A previously resolved config can bypass the environment preflight.
        runtime = AIVisionTracingRuntime(AIVisionTracingConfig(url, "offline", "offline"))
        runtime.stop_admission()
        runtime.freeze_and_drain()
    else:
        assert case == "session"
        with aivision_tracing_session() as runtime:
            with research_segment(
                runtime=runtime, run_id=None, segment_id=None, profile_id="generic",
            ) as segment:
                assert segment is not None


if __name__ == "__main__":
    reader = InMemoryMetricReader()
    host = MeterProvider(metric_readers=[reader], shutdown_on_exit=False)
    metrics.set_meter_provider(host)
    counter = metrics.get_meter("host").create_counter("host.operations")
    counter.add(1)
    error = None
    try:
        exercise(sys.argv[1])
    except AIVisionConfigError as exc:
        error = json.loads(str(exc))
    assert metrics.get_meter_provider() is host
    counter.add(2)
    observed = [
        metric for resource in reader.get_metrics_data().resource_metrics
        for scope in resource.scope_metrics for metric in scope.metrics
    ]
    host.shutdown()
    control, = [m for m in observed if m.name == "host.operations"]
    assert control.data.data_points[0].value == 3
    print(json.dumps({"error": error, "metrics": sorted(m.name for m in observed)}))
