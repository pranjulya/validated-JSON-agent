from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Histogram, generate_latest

structured_generation_requests_total = Counter(
    "structured_generation_requests_total", "Total generation requests", ["schema", "version"]
)
structured_generation_success_total = Counter(
    "structured_generation_success_total",
    "Successful generations",
    ["schema", "version", "outcome"],
)
structured_generation_failures_total = Counter(
    "structured_generation_failures_total",
    "Failed generations",
    ["schema", "version", "failure_code"],
)
structured_generation_provider_calls_total = Counter(
    "structured_generation_provider_calls_total", "Provider calls", ["provider", "model", "outcome"]
)
structured_generation_validation_failures_total = Counter(
    "structured_generation_validation_failures_total",
    "Validation failures",
    ["schema", "version", "layer", "issue_code"],
)
structured_generation_repairs_total = Counter(
    "structured_generation_repairs_total", "Repair attempts", ["schema", "version", "outcome"]
)
structured_generation_provider_retries_total = Counter(
    "structured_generation_provider_retries_total", "Provider retries", ["provider", "reason"]
)
structured_generation_retry_exhausted_total = Counter(
    "structured_generation_retry_exhausted_total", "Retry exhausted", ["retry_domain"]
)
structured_generation_input_tokens_total = Counter(
    "structured_generation_input_tokens_total", "Input tokens", ["provider", "model"]
)
structured_generation_output_tokens_total = Counter(
    "structured_generation_output_tokens_total", "Output tokens", ["provider", "model"]
)

structured_generation_latency_seconds = Histogram(
    "structured_generation_latency_seconds", "End-to-end latency", ["schema", "version", "outcome"]
)
structured_generation_provider_latency_seconds = Histogram(
    "structured_generation_provider_latency_seconds",
    "Provider latency",
    ["provider", "model", "outcome"],
)
structured_generation_attempts = Histogram(
    "structured_generation_attempts", "Logical attempts per finished request", ["schema", "version"]
)
structured_generation_repair_latency_seconds = Histogram(
    "structured_generation_repair_latency_seconds", "Repair latency", ["schema", "version"]
)


def metrics_content_type() -> str:
    return CONTENT_TYPE_LATEST


def metrics_text() -> bytes:
    return generate_latest(REGISTRY)
