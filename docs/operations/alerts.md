# Alerts — Phase 14 (PromQL placeholders)

> Thresholds are placeholders (TODO: tune with SLOs). Implementation.md §16.4.

## First-attempt success drop

```promql
# TODO: set SLO threshold (e.g., 0.95)
(
  sum(rate(structured_generation_success_total{outcome="first_attempt"}[5m]))
  /
  sum(rate(structured_generation_requests_total[5m]))
) < 0.90
```

## Permanent validation failure by schema

```promql
sum by (schema, version) (rate(structured_generation_failures_total{failure_code="VALIDATION_RETRY_EXHAUSTED"}[5m])) > 0.01
```

## Provider error / 429 spike

```promql
sum(rate(structured_generation_provider_calls_total{outcome="error"}[5m])) > 10
# or rate limiting specifically:
sum(rate(structured_generation_provider_retries_total[5m])) > 5
```

## Persistence failures

```promql
sum(rate(structured_generation_failures_total{failure_code="PERSISTENCE_ERROR"}[5m])) > 0
```

## p95 latency breach

```promql
histogram_quantile(0.95, sum by (le) (rate(structured_generation_latency_seconds_bucket[5m]))) > 1.0
# Provider p95:
histogram_quantile(0.95, sum by (le) (rate(structured_generation_provider_latency_seconds_bucket[5m]))) > 0.8
```

***Note: `request_id`, `client_id`, `input`, raw messages must never be labels.***
