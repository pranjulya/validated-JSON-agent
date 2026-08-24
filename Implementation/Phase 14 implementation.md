# Phase 14 — Observability: Implementation Plan

> **Document role:** Executable Phase 14 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 8** (service events). HTTP spans need Phase 11. Persistence spans need Phase 12. Implement adapters even if later phases are missing, and instrument **what exists**.  
> **Source of truth:** `Implementation.md` §22 Phase 14, §6.3 cardinality, §6.5 / §16, §18.7 telemetry privacy tests, FR-019, A-11 (ready still does not probe the LLM).  
> **Depends on:** Phase 4 `Telemetry` port; existing FastAPI app.  
> **Authorship:** Grok. Locked decisions in §3 ship **content-free** logs, Prometheus metrics, OTel traces, and **definition** files for alerts/dashboards — not a hosted Grafana.

For agentic workers: work this phase only. Do not add Redis, IAM, Docker production image, or change retry limits. Exporter failure must not fail generation. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If `ports/telemetry.py` is missing, **stop**. Do not log from `domain/` with ad-hoc `print`.

---

## 1. Outcome and Measurable Success Criteria

**Build:** JSON structured logs, Prometheus counters/histograms from §16.2, OpenTelemetry spans from §16.3, and checked-in alert/dashboard **definitions**.

**Learn:** SLIs, cardinality, redaction. Telemetry is for operators; it is not a second copy of the invoice.

**Success criteria (all demonstrable):**

1. Every log event includes the stable keys from §16.1 that are known at that layer (`timestamp`, `level`, `event_name`, `request_id`, …). Missing optional keys are omitted, not `"null"` strings of PII.
2. Tests with fixtures containing emails / invoice prose / API keys assert those strings are **absent** from `caplog`, span attributes, and metric labels.
3. All §16.2 counter and histogram **names** exist. Labels are only low-cardinality: `schema`, `version`, `outcome`, `failure_code`, `provider`, `model`, `layer`, `issue_code`, `retry_domain`. **Never** `request_id`, `client_id`, path, raw message.
4. Spans listed in §16.3 that correspond to **implemented** layers exist (`http.request` for mounted routes; `provider.generate` if adapter called; `audit.persist` if Phase 12 wired). Unimplemented layers are not stubbed as no-op spans just to match the list.
5. Exporter/backend down: generation (or discovery if generate is absent) still succeeds. `Telemetry.emit` swallows (Phase 4 D16).
6. `GET /metrics` exposes Prometheus text (not under `/v1`, **no** API key). Document that operators must not publish it to the internet (Phase 15 may lock it down).
7. `docs/operations/alerts.md` + `docs/operations/dashboards.md` define the §16.4 panels/alerts in PromQL. No live Grafana required.
8. Gates: `ruff` / `mypy` / `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- JSON log formatter on stdlib logging (prefer **no** `structlog` unless it is already a dep).
- `infrastructure/observability/logging.py`, `metrics.py`, `tracing.py`.
- Concrete `Telemetry` adapter that increments metrics + emits log events.
- FastAPI middleware: `http.request` span + request log **without** body.
- Prometheus `/metrics`.
- OTel SDK; OTLP exporter if `OTEL_EXPORTER_OTLP_ENDPOINT` set, else no-op.
- Privacy tests.
- Alert/dashboard markdown (PromQL).

**Out of scope**

- Hosted Grafana/Tempo/Prometheus operator install.
- Logging raw prompts or trusted `data`.
- High-cardinality labels “to debug one customer”.
- Changing `/health/ready` to call the LLM (A-11).
- Phase 15 scans, Phase 16 Docker.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Logs are **one JSON object per line** on stdout. Keys snake_case matching §16.1. | Operators grep; no plaintext dump. |
| D2 | Redaction: drop known sensitive fields; never attach `input`, `data`, `Authorization`, `Idempotency-Key`, provider error `body`. If a value looks like an email (`@` + `.`) in a **free-text** field we control, tests fail the pipeline — do not invent a general email-scrubber that mutates `failure_code`. | Simpler than a PII classifier. |
| D3 | Metric names **exactly** §16.2 (prefix `structured_generation_`). `success_total` label `outcome` values: `first_attempt` \| `repaired`. `provider_calls_total` outcome: `success` \| `error`. `repairs_total` outcome: `success` \| `exhausted`. `retry_exhausted_total` label `retry_domain`: `provider_retry` \| `validation_repair`. | Pin names so dashboards match. |
| D4 | `issue_code` label allowed because V1 allowlist is tiny (4 business + parse/schema codes). **Do not** label `field_path`. | Cardinality. |
| D5 | Histograms: default buckets OK for seconds; document in comments. `attempts` histogram = logical attempts per **finished** request. | §16.2. |
| D6 | Tracing: `opentelemetry-api` + `sdk` + OTLP HTTP exporter. FastAPI instrumentation optional; if it auto-captures request bodies, **do not use it** — write a thin middleware that sets `http.method`, `http.route`, `http.status_code` only. | Body capture would violate FR-018. |
| D7 | Span names from §16.3. Attributes: `schema.name`, `schema.version`, `failure.code` when present. No `input`, no email. | |
| D8 | `Telemetry.emit(event_name, fields)` maps: `generation.received` → requests_total; `generation.succeeded` → success_total + latency; `generation.failed` → failures_total; plus provider/repair events as the orchestrator already emits (Phase 8 D13). If Phase 8 events are missing, add **minimal** emit calls at the service/route — do not rebuild the orchestrator. | Port already exists. |
| D9 | `/metrics` on the app, no auth, not `/v1/*`. Exclude from API-key middleware (path prefix `/metrics`). | Scrape. |
| D10 | Empty OTLP endpoint → no export, no crash. | Local default. |
| D11 | Alert defs: first-attempt success drop; permanent validation by schema; provider error/429 spike; persist failures; p95 latency. Thresholds are **placeholders** with TODOs for ops, not invented SLOs that change A-07. | §16.4. |
| D12 | Do not use `print` in adapters. Logging logger name `structured_output_gateway`. | |
| D13 | New deps justified: `prometheus-client`, `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`. | Initial stack. |
| D14 | Domain/application still do not import Prometheus/OTel; they call `Telemetry`. | §6.4. |
| D15 | Provider error metric `reason` = `ProviderErrorKind` value, not `str(exc)`. | Anti-substring. |

---

## 4. File-by-File Changes

### 4.1 New

| File | Contents |
|---|---|
| `infrastructure/observability/logging.py` | JSON formatter. |
| `infrastructure/observability/metrics.py` | Counter/histogram registry. |
| `infrastructure/observability/tracing.py` | Tracer provider setup. |
| `infrastructure/observability/adapter.py` | `Telemetry` impl. |
| `docs/operations/alerts.md` | PromQL. |
| `docs/operations/dashboards.md` | Panel list. |
| `tests/unit/test_telemetry_privacy.py` | PII absence. |
| `tests/unit/test_metrics.py` | Name/label allowlist. |

### 4.2 Modified

| File | Change |
|---|---|
| `main.py` | Install logging, middleware, `/metrics`, tracer. |
| `pyproject.toml` | Deps. |
| `.env.example` | `OTEL_EXPORTER_OTLP_ENDPOINT=` comment. |
| `AGENTS.md` | Phase 14 complete; next Phase 15. |

### 4.3 Do not create

Grafana JSON blobs that encode PII, a log shipper sidecar, extra failure codes.

---

## 5. Scenario Matrix

| Case | Expected |
|---|---|
| discovery GET with auth | log has `request_id`, no bearer token |
| generate 200 (if Phase 11) | `success_total{outcome="first_attempt"}` +1 when logical_attempts=1 |
| generate repaired 200 | `outcome="repaired"`; `repairs_total` |
| generate 422 exhausted | `failures_total{failure_code="VALIDATION_RETRY_EXHAUSTED"}`; `retry_exhausted_total{retry_domain="validation_repair"}` |
| fixture email in input | 0 matches in caplog + `/metrics` text + span attrs |
| OTLP endpoint invalid | request still 200 |
| `/metrics` unauthenticated | 200 text/plain Prometheus |
| `/v1/schemas` without auth | 401; metrics may increment **http** status, not `client_id` |

Label explosion test: 100 unique `request_id`s must **not** create 100 metric series for that label (the label must not exist).

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname.lower(),
            "event_name": getattr(record, "event_name", record.msg),
        }
        # merge extra; drop denylist keys
        return json.dumps(payload, default=str)
```

---

## 7. Step-by-Step Implementation Order (TDD)

### Task 1: Pre-flight

- [ ] Telemetry port exists. Restate: no PII, no new failure codes.

### Task 2: JSON logging + denylist tests

- [ ] Green. Commit.

### Task 3: Prometheus metrics + `/metrics`

- [ ] Names/labels. Green. Commit.

### Task 4: Telemetry adapter mapping events → metrics/logs

- [ ] Green. Commit.

### Task 5: Tracing middleware (no body)

- [ ] Green. Commit.

### Task 6: Privacy suite (email/key/invoice fixtures)

- [ ] Green. Commit.

### Task 7: docs/operations alerts + dashboards

- [ ] Green. Commit.

### Task 8: Exporter-down test + gates

- [ ] `AGENTS.md` next Phase 15.

---

## 8. Verification Checklist

- [ ] §16.2 names present; forbidden labels absent.
- [ ] §16.1 keys on generation logs when the service is wired.
- [ ] PII fixtures never appear in logs/metrics/traces.
- [ ] `/metrics` works without a bearer token; `/v1` still requires one.
- [ ] OTLP optional.
- [ ] Alert/dashboard definitions checked in.
- [ ] Domain free of OTel/Prometheus imports.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why are request_ids forbidden as labels? | |
| Why a Telemetry port instead of logging inside validators? | |
| Why not auto-instrument FastAPI if it might record bodies? | |
| How would a validation-quality regression show up vs a provider outage? | |
| Simpler alternative rejected (print debug JSON)? | |

---

## 10. Risks / Watch-outs

- **FastAPI/OpenTelemetry body capture.** Disable or don’t use that instrumentation.
- **`issue_code` is OK; `path` is not** as a label.
- **Log injection** from provider error text — never log it.
- **`/metrics` on the public internet** — document; Phase 15 may restrict.
- **Failing the request because Tempo is down.** Forbidden.

---

## 11. Explicitly Not Done When Phase 14 Ends

Not done because `/metrics` returned 200.

Not done if: an email from a fixture is in a log line; `request_id` is a metric label; generate fails when the exporter is killed; Grafana cloud is required to pass CI.

Stop at the phase boundary and request review. Next: **Phase 15 — Security Hardening**.
