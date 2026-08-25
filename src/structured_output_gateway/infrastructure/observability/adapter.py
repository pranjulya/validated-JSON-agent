from __future__ import annotations

from collections.abc import Mapping

from structured_output_gateway.infrastructure.observability import metrics as _metrics
from structured_output_gateway.infrastructure.observability.logging import get_logger
from structured_output_gateway.ports.telemetry import Telemetry

_ALLOWED_LABELS = {
    "schema",
    "version",
    "outcome",
    "failure_code",
    "provider",
    "model",
    "layer",
    "issue_code",
    "retry_domain",
}


class OtelTelemetry(Telemetry):
    def emit(self, event_name: str, fields: Mapping[str, object]) -> None:
        try:
            logger = get_logger()
            logger.info(
                event_name,
                extra={
                    "event_name": event_name,
                    "fields": dict(fields),
                    **{
                        k: v
                        for k, v in fields.items()
                        if k in ("request_id", "schema_name", "schema_version", "failure_code")
                    },
                },
            )
            self._metrics(event_name, fields)
        except Exception:
            pass

    def _metrics(self, event_name: str, fields: Mapping[str, object]) -> None:
        try:
            if event_name == "generation.received":
                schema = str(fields.get("schema", fields.get("schema_name", "unknown")))
                version = str(fields.get("version", fields.get("schema_version", "unknown")))
                _metrics.structured_generation_requests_total.labels(
                    schema=schema, version=version
                ).inc()
            elif event_name == "generation.succeeded":
                schema = str(fields.get("schema", "unknown"))
                version = str(fields.get("version", "unknown"))
                outcome = "repaired" if fields.get("repaired") else "first_attempt"
                _metrics.structured_generation_success_total.labels(
                    schema=schema, version=version, outcome=outcome
                ).inc()
                if "latency_seconds" in fields:
                    try:
                        _metrics.structured_generation_latency_seconds.labels(
                            schema=schema, version=version, outcome=outcome
                        ).observe(float(fields["latency_seconds"]))  # type: ignore[arg-type]
                    except (TypeError, ValueError):
                        pass
            elif event_name == "generation.failed":
                schema = str(fields.get("schema", "unknown"))
                version = str(fields.get("version", "unknown"))
                failure_code = str(fields.get("failure_code", "unknown"))
                _metrics.structured_generation_failures_total.labels(
                    schema=schema, version=version, failure_code=failure_code
                ).inc()
            elif event_name == "provider.call":
                provider = str(fields.get("provider", "default"))
                model = str(fields.get("model", "default"))
                outcome = str(fields.get("outcome", "success"))
                _metrics.structured_generation_provider_calls_total.labels(
                    provider=provider, model=model, outcome=outcome
                ).inc()
            elif event_name == "validation.failure":
                schema = str(fields.get("schema", "unknown"))
                version = str(fields.get("version", "unknown"))
                layer = str(fields.get("layer", "unknown"))
                issue_code = str(fields.get("issue_code", "unknown"))
                _metrics.structured_generation_validation_failures_total.labels(
                    schema=schema, version=version, layer=layer, issue_code=issue_code
                ).inc()
            elif event_name == "provider.retry":
                provider = str(fields.get("provider", "default"))
                reason = str(fields.get("reason", "unknown"))
                _metrics.structured_generation_provider_retries_total.labels(
                    provider=provider, reason=reason
                ).inc()
            elif event_name == "retry.exhausted":
                retry_domain = str(fields.get("retry_domain", "unknown"))
                _metrics.structured_generation_retry_exhausted_total.labels(
                    retry_domain=retry_domain
                ).inc()
        except Exception:
            pass
