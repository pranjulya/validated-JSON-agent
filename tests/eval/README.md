# Evaluation tests (Phase 17)

Default `pytest` is fake-provider only. It never bills an LLM.

## Goldens

Source-text cases live in `tests/golden/sources/{schema}/*.json` (10+ per V1 schema).
They are **not** the Phase 1 schema JSON fixtures under `tests/fixtures/examples/`.

```bash
pytest tests/eval/test_golden_sources.py tests/eval/test_faults.py
```

## Live provider smoke (opt-in)

Hard cap: **3** live calls per session (one happy path per schema).

```bash
RUN_PROVIDER_SMOKE=1 pytest -m provider tests/eval/test_provider_smoke.py
```

Requires `OPENAI_API_KEY` (or `GATEWAY_PROVIDER_API_KEY`). Default collection skips these tests.

## Slow load (opt-in)

```bash
RUN_SLOW=1 pytest -m slow tests/eval/test_load_fake.py
```

Uses an in-process fake provider. Do not treat laptop p95 as an SLA.

## Evidence and runbooks

- `docs/operations/resilience-evidence.md`
- `docs/operations/runbooks.md`
