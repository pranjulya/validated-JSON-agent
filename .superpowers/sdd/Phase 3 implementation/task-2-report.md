# Phase 3 Task 2 Report

## Changes

- Added `SchemaProjector.public_schema(model)`, returning `model.model_json_schema()`.
- Added `SchemaProjector.provider_schema(model, capability=None)`, returning a deep copy of the public schema.
- Added contract tests for public equality, provider equality, and distinct object identity.
- Added provider goldens for customer profile, invoice extraction, and support ticket. Each is byte-identical to its public golden.

## TDD Evidence

### RED

Command:

```text
./.venv/bin/pytest -q tests/unit/test_schema_snapshots.py
```

Result: collection failed with `ModuleNotFoundError: No module named 'structured_output_gateway.domain.schema_projection'`, confirming the test exercised the missing implementation.

The initial `pytest` command was unavailable on `PATH` (`spawn pytest ENOENT`); rerunning through `./.venv/bin/pytest` produced the expected RED failure.

### GREEN

Focused command:

```text
./.venv/bin/pytest -q tests/unit/test_schema_snapshots.py
```

Result: `13 passed`, with one pre-existing Starlette deprecation warning.

Full suite command:

```text
./.venv/bin/pytest -q
```

Result: `201 passed`, with one pre-existing Starlette deprecation warning.

## Files

- `src/structured_output_gateway/domain/schema_projection.py`
- `tests/unit/test_schema_snapshots.py`
- `tests/golden/schemas/customer_profile.v1.provider.schema.json`
- `tests/golden/schemas/invoice_extraction.v1.provider.schema.json`
- `tests/golden/schemas/support_ticket.v1.provider.schema.json`

## Self-review

- Scope is limited to the projector skeleton and its required tests/goldens.
- No provider SDKs, adapters, keyword rewrites, schema changes, or Phase 4+ components were added.
- `capability` is accepted as specified and intentionally unused until a later provider-adapter task.
- `git diff --check` reported no whitespace errors.
