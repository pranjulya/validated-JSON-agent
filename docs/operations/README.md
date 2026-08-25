# Operations

Index for Phases 14–17. All names and limits per `Implementation.md` §16/§13/§14.

- **Runbooks** — [`docs/operations/runbooks.md`](runbooks.md): provider outage, persist fail-closed, validation-quality spike, rate-limit storm, poison idempotency key. Each: detect metric, impact, action, what-not-to-do.
- **Alerts** — [`alerts.md`](alerts.md): first-attempt success drop, permanent validation failure by schema, provider error/rate-limit spike, p95 latency breach, persistence failure, zero-traffic version.
- **Dashboards** — [`dashboards.md`](dashboards.md): request/success/failure/provider/validation/repair/token/latency panels, PromQL, separate output-quality from infra failures.
- **Rate & multi-instance** — [`multi-instance-limits.md`](multi-instance-limits.md): per-process 60/min and 8 concurrent per key (A-06); N replicas ⇒ N×; size together.
- **Resilience evidence** — [`resilience-evidence.md`](resilience-evidence.md): amplification 5×(p95+backoff) ≤ 60s with BASE 0.25 / CAP 8s, fault/load tests (fakes, `slow` + `provider` markers), worst-case 5-call bound.
- **API** — [`docs/api/examples.md`](../api/examples.md). **Decisions** — [`docs/decisions/README.md`](../decisions/README.md).

AuthN 401 vs AuthZ 403, `/metrics` production token gate, and DB ping readiness (never probes the LLM) per ADR-015 / A-11.
