from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

try:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    _HAS_OTLP = True
except ImportError:
    _HAS_OTLP = False


def setup_tracing(service_name: str = "structured-output-gateway") -> trace.Tracer:
    provider = TracerProvider()
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if endpoint and _HAS_OTLP:
        try:
            exporter = OTLPSpanExporter(endpoint=endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        except Exception:
            pass
    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)
