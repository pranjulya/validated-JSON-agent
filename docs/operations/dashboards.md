# Dashboards — Phase 14

> Panels use the counter/histogram names from §16.2 exactly (prefix `structured_generation_`).

## Panels

1. **Requests** — `sum(rate(structured_generation_requests_total[5m])) by (schema, version)`
2. **First-attempt success** — `sum(rate(structured_generation_success_total{outcome="first_attempt"}[5m])) / sum(rate(structured_generation_requests_total[5m]))`
3. **Repaired success** — `sum(rate(structured_generation_success_total{outcome="repaired"}[5m]))`
4. **Permanent validation failures** — `sum(rate(structured_generation_failures_total{failure_code="VALIDATION_RETRY_EXHAUSTED"}[5m])) by (schema, version)`
5. **Provider calls** — `sum(rate(structured_generation_provider_calls_total[5m])) by (provider, model, outcome)`
6. **Provider retries** — `sum(rate(structured_generation_provider_retries_total[5m])) by (provider, reason)`
7. **Retry exhausted** — `sum(rate(structured_generation_retry_exhausted_total[5m])) by (retry_domain)`
8. **Validation failures by layer/code** — `sum(rate(structured_generation_validation_failures_total[5m])) by (schema, version, layer, issue_code)`
9. **p50/p95 latency** — `histogram_quantile(0.5|0.95, sum by (le) (rate(structured_generation_latency_seconds_bucket[5m])))`
10. **Attempts histogram** — `histogram_quantile(0.95, sum by (le) (rate(structured_generation_attempts_bucket[5m])))`
11. **Tokens** — `sum(rate(structured_generation_input_tokens_total[5m]))`, `sum(rate(structured_generation_output_tokens_total[5m]))` by provider/model

***Labels are low-cardinality only. Never chart `request_id` or raw input.***
