# Phase 3 — Versioned Schema Registry: Implementation Plan

> **Document role:** Executable Phase 3 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement (Grok, 2026-08-23).  
> **Source of truth:** `Implementation.md` §22 Phase 3, §4.4 versioning, §8.2–8.4 types/interfaces, §9 registry, §14.3–14.5 discovery + error envelope, A-03 / A-05 / A-08 / A-11 / A-14, FR-001–004 / FR-023–024, §18, §20, §25.  
> **Depends on:** Phase 1 models + public JSON Schema snapshots; Phase 2 `BusinessValidator` classes (`CustomerProfileV1Validator`, `InvoiceExtractionV1Validator`, `SupportTicketV1Validator`).  
> **Authorship:** Grok. Locked decisions in §3 resolve “endpoints vs auth-is-Phase-11” and “projector skeleton vs Phase 6 adapter projection.”

For agentic workers: work this phase only. Do not scaffold Phase 4+ (no failure taxonomy module, no provider adapter, no prompt builder, no POST `/v1/generations`). Steps use checkbox (`- [ ]`) syntax.

---

## 1. Outcome and Measurable Success Criteria

**Build:** an immutable in-process registry of predefined schema versions; lifecycle (`active` / `deprecated` / `disabled`); deterministic `latest_version`; startup invariants; a **projector skeleton**; discovery use cases **and** `GET /v1/schemas` HTTP.

**Learn:** versioning, allowlists, compatibility. Clients never upload a schema; they name a registered key.

**Success criteria (all demonstrable):**

1. Default registry contains exactly the three V1 keys, all `active`, version `"1"`, each with model + public schema + provider projection + business validator + token limit + owner.
2. `latest_version` is the highest **numeric** version string among **non-disabled** versions of that name (A-08). Deprecated versions remain callable and appear in discovery. Disabled versions never win `latest_version` and are not callable.
3. Duplicate keys, non-integer version strings, incomplete entries, or models that allow extra fields **fail registry build** (startup / `create_app`).
4. `resolve(disabled)` raises a domain error mapped to `SCHEMA_VERSION_DISABLED` **409** before any provider call (there is still no provider).
5. Unknown name or unknown version → `SCHEMA_NOT_FOUND` **404**.
6. `GET /v1/schemas` and `GET /v1/schemas/{name}/versions/{version}` match §14.4–14.5 JSON. Disabled versions are omitted from the list; a direct GET of a disabled version is **409**, not 200.
7. Those `/v1/*` routes require static bearer API keys (A-05 / FR-024). `/health/live` stays unauthenticated. `POST /v1/generations` stays **404**.
8. Projector: `public_schema(model)` equals Phase 1 `model_json_schema()` (existing goldens still pass). `provider_schema` is a **separate stored artifact**; in Phase 3 it is a passthrough of the public schema (no keyword rewrite — Phase 6). Startup fails if either generation raises.
9. Domain package still does not import FastAPI / SQLAlchemy / telemetry / provider SDKs.
10. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- `SchemaKey`, `Lifecycle`, `SchemaDefinition`, `SchemaMetadata`, immutable `SchemaRegistry`.
- `SchemaProjector` skeleton: public JSON Schema + passthrough provider projection + startup fail-on-error.
- Default registry wiring of the three shipped V1 schemas + Phase 2 validators.
- Discovery application functions used by HTTP.
- `GET /v1/schemas` and `GET /v1/schemas/{schema_name}/versions/{schema_version}`.
- Thin static API-key allowlist on `/v1/*` only (A-05 slice, not Phase 11).
- Stable error envelope for **auth + discovery** codes only (`AUTHENTICATION_FAILED`, `SCHEMA_NOT_FOUND`, `SCHEMA_VERSION_DISABLED`).
- `X-Request-ID` on `/v1` responses (envelope requires `request_id`).
- Settings: `GATEWAY_API_KEYS`. `.env.example` documents the placeholder.
- Provider-projection **golden files** (Phase 3: byte-identical to public snapshots so Phase 6 drift is visible).
- Test-only registries for duplicate / disabled / deprecated / invalid version strings (do **not** ship dummy schemas in the default registry).

**Out of scope**

- Full `failures.py` taxonomy, retry dispositions, classifier → Phase 4.
- Prompt templates / `PromptBuilder` → Phase 5. Registry holds a **stub** `PromptPolicy` so the definition is complete.
- OpenAI adapter, capability keyword dropping, temperature, native structured output → Phase 6.
- Parse pipeline, orchestrator, POST `/v1/generations`, rate/concurrency limits, payload limits, idempotency.
- `/health/ready` (needs DB; A-11 forbids LLM probe; Phase 12/16). Registry validity is **startup-fail**, not a ready probe.
- JWT / OIDC / Redis / extra providers / client-uploaded JSON Schema.
- Changing Phase 1 field contracts or Phase 2 issue codes.
- New third-party dependencies.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Registry is built once at process start (`build_default_registry()` / `create_app`). After `freeze()`, no inserts/updates. Tests use a **builder**, not mutation of the default. | §9.2 no runtime mutation; no client class names or filesystem paths. |
| D2 | `SchemaKey` is frozen `(name: str, version: str)`. Version must match `^[1-9][0-9]*$` (`"1"`, `"2"`). `"v1"`, `"1.0"`, `"01"`, `""` fail **build**. | §4.4 / A-08. Leading zeros are not the decimal representation of an integer. |
| D3 | `Lifecycle` is `StrEnum`: `active`, `deprecated`, `disabled`. | §4.4. |
| D4 | `latest_version(name)` = `str(max(int(v) for callable versions of name))`. Callable = `active` ∪ `deprecated`. If a name has **only** disabled versions, it is omitted from `list_callable()` and has no latest. | A-08. Numeric max, not lexicographic (`"10"` > `"2"`). |
| D5 | `list_callable()` groups by name. `versions` sorted **numerically**. Never includes `disabled`. | §14.4. |
| D6 | `resolve(key)`: missing → `SchemaNotFound`; present+disabled → `SchemaVersionDisabled`; else definition. Callers never see a disabled definition. | FR-003/004. |
| D7 | Default registry: three entries, all `active` `"1"`. No disabled/deprecated rows in production defaults. Extra lifecycles exist **only in tests**. | V1 product surface is three callable keys. |
| D8 | `SchemaDefinition` holds: key, model type, lifecycle, owner `str`, `max_output_tokens: int` (default **4000**), `business_validator`, `public_schema: dict`, `provider_schema: dict`, stub `PromptPolicy`. Incomplete (any `None` / empty owner / tokens `< 1`) fails build. | §8.2 / §9.1. |
| D9 | Stub `PromptPolicy` is a frozen dataclass with no templates (e.g. `schema_key` only). Phase 5 replaces fields; Phase 3 must not build prompts or leak policy in discovery. | Keep the definition complete without Phase 5. |
| D10 | Projector skeleton: `public_schema(model) = model.model_json_schema()`. `provider_schema(model, capability=None) = copy.deepcopy(public)`. No keyword drop/rewrite. If generation raises → build fails. | A-03/A-14; adapter subset is Phase 6. Separate stored copy so snapshots can diverge later. |
| D11 | Every registered model must subclass `CanonicalModel` (thus `extra="forbid"`). Build fails otherwise. | §9.2. |
| D12 | Discovery HTTP **is** Phase 3. `/v1/*` uses static bearer API-key allowlist **now** so FR-024 is not violated. POST generations still 404. Rate limits / payload limits stay Phase 11. | §22 Phase 3 says endpoints; §14.4 requires auth. |
| D13 | `Settings.api_keys: tuple[str, ...]` from `GATEWAY_API_KEYS` (comma-separated, trimmed, empty tokens dropped). **Startup fails if the tuple is empty** when building the real app (tests pass an explicit non-empty `Settings`). Production and local both require at least one key. Never log key values. | A-05. Empty allowlist would make `/v1` open. |
| D14 | Auth: `Authorization: Bearer <key>` must be an exact allowlist member. Missing/malformed/wrong → **401** `AUTHENTICATION_FAILED`, `retryable: false`. Timing-safe compare (`hmac.compare_digest`) after length check. | Do not leak which keys exist via timing if cheap. |
| D15 | Public error envelope §14.3 for Phase 3 codes only. `request_id` is `req_` + uuid4 hex (or ulid-shaped; pick uuid4 and prefix `req_`). Set `X-Request-ID`. `details` omitted for these three codes. Messages are stable constants, no internals. | FR-016. Full taxonomy module is Phase 4; do **not** create `domain/failures.py` with all rows. |
| D16 | GET detail **409** for disabled (even if the name is unknown-to-list because all versions disabled — if the key exists, 409). GET **404** if the key was never registered. | §14.5 “disabled is 409”; unknown is 404. |
| D17 | GET detail body: `name`, `version`, `lifecycle`, `title`, `description`, `examples` (the §4 trusted-output example as a one-element list), `json_schema` (public only). Never return provider projection, validator class, or prompt policy. | §14.5. |
| D18 | Title/description: Pydantic model docstring (already on V1 models) + `model_config` title if set; else the class docstring first line. Do not invent marketing copy. | D12 from Phase 1 already asked for titles. |
| D19 | `create_app` builds the default registry (or accepts an injected one for tests). Build failure prevents the app from returning. Store `registry` on `app.state`. | Startup invariant. |
| D20 | No `/health/ready`. Live stays as Phase 0. | DB not present; do not fake readiness. |
| D21 | Domain exceptions `SchemaNotFound` and `SchemaVersionDisabled` live next to the registry. API maps them. Routes do not import SQLAlchemy/provider. | Keep Phase 4 from being pre-implemented. |
| D22 | List response `schemas` sorted by `name` ascending. | Deterministic OpenAPI/tests. |
| D23 | Path params: unknown characters still 404 via resolve, not 500. Version `"01"` is not registered → 404 (build would have rejected it). | |
| D24 | Provider goldens: `tests/golden/schemas/<name>.v1.provider.schema.json`. Phase 3 they **equal** the public golden. Snapshot test: generated public == public golden; generated provider == provider golden. | §9.2. |
| D25 | Do not disable any shipped V1 schema in default registry to “prove” 409. Prove 409 with `RegistryBuilder` in tests. | Avoid shipping a non-callable product key. |

HTTP mapping for this phase only:

| Code | HTTP | When |
|---|---:|---|
| `AUTHENTICATION_FAILED` | 401 | Missing/invalid bearer on `/v1/*` |
| `SCHEMA_NOT_FOUND` | 404 | Unknown name or version |
| `SCHEMA_VERSION_DISABLED` | 409 | Registered but disabled |
| (unhandled) | 500 | Must not happen in happy tests; do not build a generic classifier |

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/registry.py` | `SchemaKey`, `Lifecycle`, `PromptPolicy` stub, `SchemaDefinition`, `SchemaMetadata`, `SchemaNotFound`, `SchemaVersionDisabled`, `RegistryBuildError`, `SchemaRegistry`, `RegistryBuilder`, `build_default_registry()`. |
| `src/structured_output_gateway/domain/schema_projection.py` | `SchemaProjector` with `public_schema` / `provider_schema`. |
| `src/structured_output_gateway/application/__init__.py` | Package marker. |
| `src/structured_output_gateway/application/discovery.py` | `list_callable_schemas(registry) -> list[dict]`, `get_schema_version(registry, name, version) -> dict`. Pure; no FastAPI. |
| `src/structured_output_gateway/api/auth.py` | Bearer allowlist dependency; 401 envelope. |
| `src/structured_output_gateway/api/errors.py` | Envelope helper + exception handlers for the two registry errors. |
| `src/structured_output_gateway/api/routes/schemas.py` | The two GET routes. |

### 4.2 Modified source

| File | Change |
|---|---|
| `src/structured_output_gateway/domain/types.py` | No behavior change required unless `SchemaKey` is co-located; **prefer `registry.py`** so `types.py` stays CanonicalModel/decimals. |
| `src/structured_output_gateway/config.py` | `api_keys` tuple; parse `GATEWAY_API_KEYS`. |
| `src/structured_output_gateway/main.py` | Build/inject registry; include schema router; register handlers; fail if `api_keys` empty. |
| `.env.example` | `GATEWAY_API_KEYS=dev-local-key` (not a real secret). |
| `AGENTS.md` | Phase 3 in progress / next Phase 4. |

### 4.3 Tests / goldens

| File | Contents |
|---|---|
| `tests/unit/test_registry.py` | Build invariants, resolve, list, latest_version numeric, disabled/deprecated, duplicates, bad versions, extra-forbid, freeze. |
| `tests/unit/test_schema_projection.py` | Public matches Phase 1 generation; provider deepcopy passthrough; not the same object identity as public. |
| `tests/unit/test_discovery.py` | Application DTOs vs §14.4–14.5; no provider/validator leakage. |
| `tests/unit/test_schemas_api.py` | Auth, list, detail, 401/404/409, health still open, POST generations still 404, envelope shape, `X-Request-ID`. |
| `tests/unit/test_config.py` | Extend: parse keys, empty rejected at app build. |
| `tests/golden/schemas/*.v1.provider.schema.json` | Three files, equal to public goldens at Phase 3. |
| `tests/unit/test_schema_snapshots.py` | Extend to assert provider goldens. |

### 4.4 Do not create

`domain/failures.py`, `ports/`, `infrastructure/providers/`, `api/routes/generations.py`, prompt modules, Docker, migrations.

---

## 5. Scenario Matrix (every row is a test)

### 5.1 Registry build / invariants

| Scenario | Expected |
|---|---|
| `build_default_registry()` | three keys: `customer_profile`/`1`, `invoice_extraction`/`1`, `support_ticket`/`1`, all `active` |
| Each default entry | validator instance present; public schema dict present; provider schema dict present and `==` public but **not** the same object; `max_output_tokens == 4000`; owner non-empty |
| Duplicate `SchemaKey` | `RegistryBuildError` |
| Version `"v1"`, `"1.0"`, `"01"`, `"0"`, `""` | `RegistryBuildError` |
| Missing validator / empty owner / tokens 0 | `RegistryBuildError` |
| Model not `CanonicalModel` | `RegistryBuildError` |
| Projector raises | `RegistryBuildError` |
| After freeze, `builder.add(...)` | error (immutability) |
| Default registry `resolve` + `list_callable` do not mutate | two calls equal |

### 5.2 Resolve / list / latest (use `RegistryBuilder` fixtures)

Fixture name `probe`: v `"1"` active, `"2"` deprecated, `"3"` disabled, `"10"` active.

| Scenario | Expected |
|---|---|
| `list_callable` for `probe` | versions `["1","2","10"]` (numeric, no `"3"`), `latest_version == "10"`, lifecycles `1=active`, `2=deprecated`, `10=active` |
| `resolve(probe, 2)` | definition, lifecycle deprecated |
| `resolve(probe, 3)` | `SchemaVersionDisabled` |
| `resolve(probe, 9)` | `SchemaNotFound` |
| `resolve(unknown, 1)` | `SchemaNotFound` |
| Name with only disabled versions | omitted from `list_callable`; `resolve` that key still `SchemaVersionDisabled` |
| `latest_version` with `"2"` deprecated and `"10"` disabled | `"2"` |

### 5.3 Projector

| Scenario | Expected |
|---|---|
| Public schema for each V1 model | equals `model_json_schema()` and public golden |
| Provider schema Phase 3 | `==` public, different dict identity |
| Mutating returned public dict | does not change stored definition (deepcopy on store/return) |

### 5.4 Discovery application DTO

| Scenario | Expected |
|---|---|
| `list_callable_schemas` default | three names, each `versions: ["1"]`, `latest_version: "1"`, `lifecycles["1"]=="active"` |
| Detail `customer_profile`/`1` | public `json_schema`, spec example present, **no** keys like `provider_schema`, `validator`, `prompt` |
| Detail disabled (builder) | raises `SchemaVersionDisabled` |
| Detail unknown | raises `SchemaNotFound` |

### 5.5 HTTP

Use `Settings(api_keys=("k",), environment="test", _env_file=None)` and `Authorization: Bearer k`.

| Scenario | Expected |
|---|---|
| `GET /health/live` no auth | 200 `{"status":"ok"}` |
| `GET /v1/schemas` no header | 401 envelope `AUTHENTICATION_FAILED`, `retryable: false`, `request_id` present, `X-Request-ID` set |
| `GET /v1/schemas` `Bearer wrong` | 401 same code |
| `GET /v1/schemas` `Bearer k` | 200, body matches §14.4 shape, three schemas, sorted by name |
| `GET /v1/schemas/customer_profile/versions/1` | 200, `json_schema` present, example present, no internals |
| `GET /v1/schemas/nope/versions/1` | 404 `SCHEMA_NOT_FOUND` |
| `GET /v1/schemas/customer_profile/versions/9` | 404 `SCHEMA_NOT_FOUND` |
| Injected registry, GET disabled version | 409 `SCHEMA_VERSION_DISABLED` |
| `POST /v1/generations` with auth | **404** (not implemented) |
| `/docs` in production | still 404 (Phase 0) |
| Envelope never contains stack traces or API key material | assert |

### 5.6 Config / app startup

| Scenario | Expected |
|---|---|
| `GATEWAY_API_KEYS=" a, b,,"` | `api_keys == ("a","b")` |
| `create_app()` with empty `api_keys` | raises (fail closed) |
| `create_app` default | `app.state.registry` is frozen default |

### 5.7 Anti-regression

| Scenario | Expected |
|---|---|
| Phase 1 snapshot tests | still pass |
| Phase 2 validator tests | still pass |
| Domain import-boundary `rglob` | still no FastAPI in `domain/` |
| `application/` may import domain, not FastAPI | if it imports FastAPI, move that code to `api/` |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
@dataclass(frozen=True, slots=True)
class SchemaKey:
    name: str
    version: str

class Lifecycle(enum.StrEnum):
    active = "active"
    deprecated = "deprecated"
    disabled = "disabled"

@dataclass(frozen=True, slots=True)
class PromptPolicy:  # stub
    schema_key: SchemaKey

@dataclass(frozen=True)
class SchemaDefinition:
    key: SchemaKey
    model_type: type[CanonicalModel]
    lifecycle: Lifecycle
    owner: str
    max_output_tokens: int
    business_validator: BusinessValidator[Any]
    public_schema: Mapping[str, Any]
    provider_schema: Mapping[str, Any]
    prompt_policy: PromptPolicy
    title: str
    description: str
    examples: tuple[Mapping[str, Any], ...]
```

`SchemaRegistry.resolve` / `list_callable` / `get` as in §8.4.

List JSON:

```json
{
  "schemas": [
    {
      "name": "customer_profile",
      "versions": ["1"],
      "latest_version": "1",
      "lifecycles": {"1": "active"}
    }
  ]
}
```

Detail JSON (fields locked; extra keys fail the test):

```json
{
  "name": "customer_profile",
  "version": "1",
  "lifecycle": "active",
  "title": "...",
  "description": "...",
  "examples": [{ "name": "John Smith", "email": "john@example.com", "age": 35 }],
  "json_schema": {}
}
```

---

## 7. Step-by-Step Implementation Order (TDD per §25.2)

Commit after each green task.

### Task 1: Pre-flight

- [ ] `pytest -q` is green on Phase 0–2.
- [ ] Restate: no generations POST, no adapter, no `failures.py` encyclopedia.

### Task 2: Projector skeleton

- [ ] Failing tests: public == `model_json_schema()`; provider == public, not same object.
- [ ] Implement `schema_projection.py`.
- [ ] Write provider goldens (`GOLDEN_UPDATE` only if you extend the existing helper; otherwise write files once and freeze).
- [ ] Green. Commit.

### Task 3: `SchemaKey` / `Lifecycle` / builder invariants

- [ ] Failing tests §5.1–5.2 without HTTP.
- [ ] Implement `registry.py` + `RegistryBuilder` + domain exceptions.
- [ ] Default registry wires three V1 models + Phase 2 validators + projector output + §4 examples.
- [ ] Green. Commit.

### Task 4: Discovery application DTOs

- [ ] Failing tests §5.4.
- [ ] Implement `application/discovery.py`.
- [ ] Green. Commit.

### Task 5: Settings `api_keys`

- [ ] Parse `GATEWAY_API_KEYS`; empty-app-build fails; `.env.example` updated.
- [ ] Green. Commit.

### Task 6: Error envelope + auth dependency

- [ ] 401 tests on a tiny `/v1/schemas` stub if needed, or land with Task 7.
- [ ] `api/errors.py`, `api/auth.py`. Timing-safe compare. No key logging.

### Task 7: HTTP routes

- [ ] Failing tests §5.5.
- [ ] `api/routes/schemas.py`; wire in `create_app`; inject registry.
- [ ] `POST /v1/generations` still 404.
- [ ] Green. Commit.

### Task 8: App-state / freeze / import boundary

- [ ] `test_domain_imports` still passes.
- [ ] `application/` has no FastAPI import (grep).
- [ ] Default `create_app` with test settings stores frozen registry.

### Task 9: Full gates

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Public goldens git-clean (no accidental rewrite).
- [ ] Grep: no `openai`, no `SQLAlchemy`, no `INVOICE_*` new codes, no `failures.py`.

### Task 10: Close-out

- [ ] Diff review: no unrelated edits; keys not hardcoded in tests except obvious fixtures like `"k"`.
- [ ] Update `AGENTS.md`: Phase 3 complete when this checklist passes; next Phase 4 ports/failure model.
- [ ] Fill §9 learning table in the PR/checkpoint.

---

## 8. Verification Checklist (§25.4)

- [ ] Default registry: 3 callable keys, all `active` `"1"`.
- [ ] Duplicate / bad version / incomplete / extra-allow model → build error.
- [ ] `latest_version` numeric (`"10"` beats `"2"`); disabled excluded.
- [ ] Deprecated resolves; disabled raises `SchemaVersionDisabled`.
- [ ] List JSON matches §14.4; detail matches §14.5; no internals leaked.
- [ ] HTTP 200 with bearer; 401 without; 404 unknown; 409 disabled.
- [ ] `/health/live` open; POST `/v1/generations` 404.
- [ ] Empty `api_keys` cannot start the app.
- [ ] Provider goldens exist and equal public at Phase 3.
- [ ] Phase 1–2 tests green; domain has no FastAPI.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why does a registry exist instead of `if schema_name == ...`? | |
| Why fail startup instead of 500 on first request? | |
| Why is `disabled` 409 and unknown 404? | |
| Why is provider projection stored separately if it equals public today? | |
| Why add API keys in Phase 3 instead of waiting for Phase 11? | |
| Simpler alternative rejected (`importlib` scan of `domain/schemas/`)? | |
| Future metric? (`structured_generation_requests_total` still later; discovery is cheap and unmetered in V1 unless you add a counter — do **not** add metrics this phase) | |

---

## 10. Risks / Watch-outs

- **Scope creep into Phase 4/6/11.** If you need more than three error codes, stop. If you drop JSON Schema keywords, that is Phase 6. If you add POST generate, stop.
- **Lexicographic versions.** `"10"` must not sort before `"2"`.
- **Auth on health.** Do not protect `/health/live`.
- **Open `/v1` in local.** Empty allowlist is a ship bug; fail startup.
- **Logging keys.** Never.
- **Disabled in default registry.** Don’t. Use the builder.
- **Ready endpoint.** Don’t fake DB/provider health.
- **Identity of schema dicts.** Return copies so handlers cannot mutate the frozen registry’s artifacts.
- **`test_no_generation_route_yet`.** Keep it; Phase 3 must not implement that route.

---

## 11. Explicitly Not Done When Phase 3 Ends

Not done merely because three models import.

Not done if:

- clients can hit `/v1/schemas` without a key;
- disabled versions appear in the list or return 200;
- `latest_version` is `max(strings)` instead of `max(ints)`;
- a provider SDK or prompt builder appeared;
- POST `/v1/generations` works;
- `domain/failures.py` enumerates the whole taxonomy “for later.”

Stop at the phase boundary and request review.
