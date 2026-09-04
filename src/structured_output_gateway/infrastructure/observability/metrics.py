"""Prometheus metrics collectors and exporters."""

from prometheus_client import Counter, Histogram

from structured_output_gateway.ports.telemetry import TelemetryPort

REQUEST_COUNTER = Counter(
    "structured_generation_requests_total",
    "Total structured generation requests received",
    ["schema", "version", "status"],
)

PROVIDER_CALL_COUNTER = Counter(
    "structured_generation_provider_calls_total",
    "Total calls made to LLM provider adapters",
    ["provider", "model", "outcome"],
)

VALIDATION_FAILURE_COUNTER = Counter(
    "structured_generation_validation_failures_total",
    "Validation failures by schema layer and code",
    ["schema", "version", "layer", "issue_code"],
)

REPAIR_COUNTER = Counter(
    "structured_generation_repairs_total",
    "Validation repair attempts outcome",
    ["schema", "version", "outcome"],
)

LATENCY_HISTOGRAM = Histogram(
    "structured_generation_latency_seconds",
    "Total gateway request latency in seconds",
    ["schema", "version"],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)


class PrometheusTelemetry(TelemetryPort):
    """Prometheus telemetry adapter implementing TelemetryPort."""

    def record_request_metric(
        self, schema_name: str, schema_version: str, status: str, latency_ms: float
    ) -> None:
        REQUEST_COUNTER.labels(schema=schema_name, version=schema_version, status=status).inc()
        LATENCY_HISTOGRAM.labels(schema=schema_name, version=schema_version).observe(
            latency_ms / 1000.0
        )

    def record_provider_call_metric(
        self, provider: str, model: str, outcome: str, latency_ms: float
    ) -> None:
        PROVIDER_CALL_COUNTER.labels(provider=provider, model=model, outcome=outcome).inc()

    def record_validation_failure_metric(
        self, schema_name: str, schema_version: str, layer: str, issue_code: str
    ) -> None:
        VALIDATION_FAILURE_COUNTER.labels(
            schema=schema_name, version=schema_version, layer=layer, issue_code=issue_code
        ).inc()

    def record_repair_metric(self, schema_name: str, schema_version: str, outcome: str) -> None:
        REPAIR_COUNTER.labels(schema=schema_name, version=schema_version, outcome=outcome).inc()
