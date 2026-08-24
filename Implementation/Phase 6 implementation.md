# Phase 6 — Provider Adapter: Implementation Plan

> **Document role:** Executable Phase 6 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Implemented (Grok, 2026-08-24).  
> **Source of truth:** `Implementation.md` §22 Phase 6, §10.1–10.2 adapter + capability, FR-006 / FR-023, A-03 / A-04 / A-11 / ADR-003 / ADR-005 / ADR-014, §8.3–8.4 `LLMProvider`, §9.2 startup projection, §18.5 contract tests, §20 layout, §25.  
> **Depends on:** Phase 3 `SchemaProjector` (passthrough today) + provider goldens; Phase 4 `LLMProvider` / `ProviderRequest` / `ProviderOutcome` / `ProviderErrorKind`. **Does not require Phase 5 or 7.** Messages on `ProviderRequest` are already a tuple of role/content maps.  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **one OpenAI-compatible adapter + real provider-safe projection**. No orchestrator, no retries, no POST `/v1/generations`.

For agentic workers: work this phase only. Do not scaffold Phase 7+ (no parser, no `StructuredGenerationService`, no resilience wrapper, no generate route). Steps use checkbox (`- [ ]`) syntax.

---

## 1. Outcome and Measurable Success Criteria

**Build:** one OpenAI-compatible adapter that implements `LLMProvider.generate`; temperature **always `0`**; native structured outputs (`json_schema` + `strict: true`); provider-safe JSON Schema projection that **diverges** from the public snapshots; normalized usage / errors / refusals; per-call timeout from `ProviderRequest.deadline`.

**Learn:** SDK isolation, capability negotiation, and why the application JSON Schema is not what the vendor receives.

**Success criteria (all demonstrable):**

1. `OpenAICompatibleProvider` implements `LLMProvider`. Domain / ports / application still do not import `openai`.
2. Every generate call sends `temperature=0` and `response_format` native structured output using the **provider** schema from the request (`json_schema`), never the public discovery schema.
3. `SchemaProjector.provider_schema(model, capability)` rewrites/drops the OpenAI-strict-unsupported keywords listed in D6. Public `model_json_schema()` and public goldens **do not change**.
4. Provider goldens `tests/golden/schemas/*.v1.provider.schema.json` are updated to the projected form and **are not byte-identical** to the public goldens (Phase 3 equality was a placeholder).
5. If a registered model cannot be projected without changing application semantics (D7), registry build / `create_app` fails.
6. Adapter contract tests mock the OpenAI SDK (or a thin client port) at its boundary. Normal CI never calls a live provider. No real API key in tests.
7. SDK/HTTP failures map to `ProviderErrorKind` by **exception type / status**, never by substring on message body. Refusals and content-policy are `refusal` / `content_policy`. Raw provider bodies never become `detail`.
8. If `request.deadline` is already past, return `ProviderError(timeout)` **without** an SDK call. Timeout budget is `deadline - now`, not a second independent retry loop (Phase 9).
9. `POST /v1/generations` stays **404**. `/health/ready` is not added. Readiness never probes the LLM (A-11).
10. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`. Phases 0–4 stay green except tests that **explicitly** asserted provider schema == public (those tests are rewritten this phase).

---

## 2. In Scope / Out of Scope

**In scope**

- `SchemaProjector.provider_schema` for capability `openai_structured_output_strict` (the only V1 capability).
- Updated provider goldens + snapshot tests.
- `infrastructure/providers/openai_compatible.py` (or `primary_provider.py` as in §20 — pick **one** name, D10).
- Thin SDK wrapper so tests patch **our** client, not twenty SDK internals.
- Settings: provider API key, base URL, model-alias map. Document in `.env.example`. **`create_app` does not require the key** (generate is still 404).
- Mapping: success payload/text/usage/id/finish_reason; error kinds; refusal vs content policy.
- Deadline → SDK timeout; overdue deadline short-circuits.
- Contract tests under `tests/contract/`.
- Import-boundary: `openai` allowed only under `infrastructure/`.

**Out of scope**

- Prompt builder / injection → Phase 5.
- Strict parser, Pydantic-from-provider, business chain → Phase 7.
- `StructuredGenerationService` → Phase 8.
- Transient retry, jitter, `Retry-After`, call-budget loop → Phase 9.
- Repair prompts / no-progress hash → Phase 10.
- POST `/v1/generations` → Phase 11.
- Prompt-only JSON mode / `json_object` fallback flag → **not V1 production**; do not add a second mode (lean: §10.2 “may exist” is optional learning, not this phase).
- Second provider, automatic fallback (A-04 / ADR-012).
- `/health/ready` LLM probe (A-11 forbids it).
- Logging raw messages, schemas, or API keys.
- Changing Phase 1 field contracts or `LLMProvider.generate`. The additive `ProviderRequest.schema_name` metadata field is the ADR-016 review correction.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | One adapter: OpenAI-compatible Chat Completions with `response_format.json_schema.strict = true`. No Anthropic/Gemini. | A-04 / ADR-005. |
| D2 | Temperature **sent is always `0`**. If `request.temperature != 0`, raise `ValueError` (programmer error), do not call the SDK. | A-04; orchestrator (Phase 8) must pass the port default. |
| D3 | `json_schema` on `ProviderRequest` is already the **provider-safe** projection. Adapter does not re-project. Projector owns capability; adapter owns HTTP/SDK. | A-03 split. |
| D4 | Capability id is the string `"openai_structured_output_strict"`. `provider_schema(model, capability)` with any other value (including `None`) raises `ProjectionError`. | Phase 3 allowed `capability=None` passthrough; that was a stub. Phase 6 closes it. |
| D5 | `build_default_registry()` / `RegistryBuilder` call `provider_schema(..., capability="openai_structured_output_strict")`. Incomplete/failed projection → `RegistryBuildError` as today. | §9.2 / FR-023. |
| D6 | **Drop** (do not fail) keywords the OpenAI-strict subset rejects when they are *generation hints* only: `format`, `minLength`, `maxLength`, `pattern`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `default`, `title` (optional: keep `title`/`description` if the SDK accepts them — **keep `description`, drop `title` and the constraint keywords**). Recurse through `properties`, `items`, `$defs`, `anyOf`. | Public schema still has the constraints; Pydantic still enforces them. |
| D7 | **Rewrite, do not drop:** (a) `anyOf: [T, {"type":"null"}]` → OpenAI nullable (`{"type": [<T.type>, "null"], ...constraints on T that survive D6}`); (b) OpenAI-strict **every object property is `required`**, including Pydantic-optional fields, using nullability from (a). **Fail startup** if: cannot keep `type: object` + `additionalProperties: false` on every object; a union is not a simple nullable; `$ref` cannot be resolved inside `$defs`; a field has no representable JSON type. | ADR-014: never silently weaken *types* or extra-field forbid. Requiring optional fields as explicit `null` does not change application semantics (`age` missing vs `null` → `None`). |
| D8 | Do **not** send the public schema to the SDK. Tests assert the mocked create() received the projected schema (e.g. no `format: email`, no `pattern` on money). | Phase 3 stored a copy so this drift is visible. |
| D9 | Runtime dependency: `openai>=1.40,<2`. Justified: A-04 names an OpenAI-compatible SDK adapter; contract tests mock that SDK. Do not add httpx as a direct runtime dep (SDK already uses it). | §25.3 justify every dependency. |
| D10 | File: `src/structured_output_gateway/infrastructure/providers/openai_compatible.py`. Class `OpenAICompatibleProvider`. §20’s `primary_provider.py` is this file; do not create both. | One name. |
| D11 | Inject an `OpenAIClient` Protocol (minimal: `chat.completions.create(...)`) into the adapter constructor. Production builds `openai.OpenAI(api_key=..., base_url=..., timeout=...)`. Tests pass a fake. **Do not** patch `openai.resources...` internals. | “Mock the SDK at its boundary.” |
| D12 | Model alias: `Settings.provider_model_aliases: Mapping[str, str]` default `{"default": "gpt-4o-mini"}` from env `GATEWAY_MODEL_ALIASES` as `alias=model,alias=model`. Unknown `request.model_alias` → `ProviderError(bad_request)` without SDK call. Clients still cannot pass raw model names through HTTP (no generate route yet). | §3.5 aliases. |
| D13 | Settings: `provider_api_key` (`OPENAI_API_KEY` or `GATEWAY_PROVIDER_API_KEY` — use **`OPENAI_API_KEY`** to match `.env.example` comment), `provider_base_url` default `https://api.openai.com/v1`. Empty key: adapter constructor may raise if you instantiate it; **`create_app` does not instantiate the adapter this phase.** | Generate is 404; local tests must not need a vendor key. |
| D14 | Timeout: `remaining = (request.deadline - datetime.now(timezone.utc)).total_seconds()`. If `remaining <= 0` → `ProviderError(timeout)` and zero SDK calls. Else pass `timeout=remaining` into the create call. No `asyncio.sleep`, no retry. | Deadline is on the port; Phase 9 owns retry. |
| D15 | Success: `ProviderSuccess(payload=parsed_object_or_None, text=message_content, usage=Usage(...), provider_request_id=id, finish_reason=..., refused=False)`. Prefer SDK parsed JSON if present; always keep `text`. If content is empty and not a refusal, still return success with `payload=None, text=None` — **Phase 7** classifies parse failure. Adapter does not run `ResponseParser`. | Layer split. |
| D16 | `message.refusal` nonempty → `ProviderError(kind=refusal)`. `finish_reason == "content_filter"` → `content_policy`. Do **not** return `ProviderSuccess(refused=True)` from this adapter (the field remains on the type for fakes). | Classifier already maps those kinds. |
| D17 | Exception map (SDK types / status), **not** message text: auth/401 → `auth`; 400/unprocessable/bad request → `bad_request`; 429 → `rate_limit`; timeout/deadline exceeded → `timeout`; connection/5xx → `unavailable`; else `unknown`. Anti-test: an auth error whose message contains `"timeout"` is still `auth`. | Phase 4 D8. |
| D18 | `ProviderError.detail` is a short constant (`"http_401"`, `"sdk_timeout"`, `"refusal"`), max 64 chars, **never** the HTTP body, never the prompt. | Privacy §16.1. |
| D19 | Structured-output JSON Schema **name** sent to the API: `{schema_name}_v{version}` with non `[A-Za-z0-9_-]` stripped, e.g. `customer_profile_v1`. `ProviderRequest.schema_name` carries that stable identifier beside the projected schema; default `"gateway_schema"` preserves compatibility for existing fakes. | ADR-016: projection deliberately removes titles, so the adapter must not infer schema identity from the projected document. |
| D20 | No logging of prompts, keys, or payloads. Adapter is silent except raising/returning outcomes. | §16.1. |
| D21 | Import boundary: extend scans so `infrastructure/` **may** import `openai`; `domain` / `ports` / `application` still must not. Update `test_ports_contract` grep that currently forbids `openai` anywhere under `src/`. | Phase 4 test would otherwise block the adapter. |
| D22 | Do not add `IDEMPOTENCY_*`, metrics, or `prompt.build` spans. | Phase 13/14. |

### Provider projection (lock)

Walk a deep copy of `model.model_json_schema()`:

1. Drop D6 keys on every schema node.
2. Rewrite nullable `anyOf` (D7a).
3. For every `"type": "object"` with `properties`: set `additionalProperties` to `false` if missing (fail if it would have to become `true`); set `required` to **all** property keys (D7b).
4. Recurse `$defs` and `items`.
5. If unknown constructs remain that OpenAI-strict rejects (`if`/`then`/`else`, `not`, `oneOf`, `allOf`, `unevaluatedProperties`, numeric `multipleOf` if rejected — **drop `multipleOf` like D6**), drop when they are constraint-only; fail when they encode a union/type the application relies on.

V1 models after this: customer `age` becomes required + nullable integer without `anyOf` *or* with OpenAI’s nullable form; email loses `format`; money/quantity lose `pattern` but stay `type: string`.

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/infrastructure/__init__.py` | Package marker. |
| `src/structured_output_gateway/infrastructure/providers/__init__.py` | Export adapter type only. |
| `src/structured_output_gateway/infrastructure/providers/openai_compatible.py` | Client protocol, `OpenAICompatibleProvider`, exception map, timeout short-circuit. |

### 4.2 Modified source

| File | Change |
|---|---|
| `domain/schema_projection.py` | Real `provider_schema`; `ProjectionError`; capability required. |
| `domain/registry.py` | Pass capability into projector (default registry + builder). |
| `config.py` | `provider_api_key`, `provider_base_url`, `provider_model_aliases`. |
| `ports/provider.py` | Add stable `schema_name` request metadata and JSON freeze/thaw markers; `LLMProvider.generate` is unchanged. |
| `.env.example` | Document `OPENAI_API_KEY`, optional `GATEWAY_PROVIDER_BASE_URL`, `GATEWAY_MODEL_ALIASES=default=gpt-4o-mini`. |
| `pyproject.toml` | Runtime `openai>=1.40,<2`. |
| `tests/unit/test_schema_projection.py` | Provider **≠** public; capability required; fail-closed unions. |
| `tests/unit/test_schema_snapshots.py` | Provider goldens match projection, not public. |
| `tests/golden/schemas/*.v1.provider.schema.json` | Regenerated projected schemas. |
| `tests/unit/test_domain_imports.py` | Unchanged roots (still no openai in domain/ports/application). |
| `tests/unit/test_ports_contract.py` | Any `src/`-wide openai ban narrowed to inner layers. |
| `AGENTS.md` | Phase 6 in progress / complete when checklist passes; next Phase 7. |

### 4.3 Tests / goldens

| File | Contents |
|---|---|
| `tests/unit/test_schema_projection.py` | D6/D7 cases on the three V1 models + a tiny synthetic union that must fail. |
| `tests/contract/test_openai_adapter.py` | Fake client: success payload, usage, refusal, content_filter, 401/429/5xx/timeout, overdue deadline (no call), temperature≠0 raises, unknown alias, projected schema in kwargs, auth-error message containing `"timeout"` still `auth`, `detail` has no body. |
| `tests/unit/test_config.py` | Alias parse; empty key allowed on `Settings`. |

### 4.4 Do not create

`application/structured_generation.py`, `api/routes/generations.py`, parser module, resilience wrapper, second provider, prompt-only mode flag, `/health/ready`.

---

## 5. Scenario Matrix (every row is a test)

### 5.1 Projector

| Scenario | Expected |
|---|---|
| Public schema each V1 model | still == `model_json_schema()` and public golden |
| Provider schema customer | no `format`; `age` nullable + listed in `required`; `additionalProperties: false` |
| Provider schema invoice | no `pattern` on money/quantity; `$defs` line item still `additionalProperties: false` and all props required |
| Provider schema support | enums kept; extra forbid kept |
| Provider vs public | `!=` for all three V1 models |
| `capability=None` or `"other"` | `ProjectionError` |
| Synthetic `oneOf` two objects | `ProjectionError` (semantics cannot be preserved) |
| Mutating returned provider dict | does not change the next call / stored definition |

### 5.2 Registry / app

| Scenario | Expected |
|---|---|
| `build_default_registry()` | still 3 keys; each `provider_schema` equals projector output |
| `create_app` without `OPENAI_API_KEY` | still starts (no adapter) |
| Discovery `json_schema` | still **public**, not projected |

### 5.3 Adapter (fake client)

| Scenario | Expected |
|---|---|
| Happy create returns JSON content | `ProviderSuccess`, `refused=False`, usage mapped, id mapped |
| `message.refusal` set | `ProviderError(refusal)`, no payload leak in `detail` |
| `finish_reason=content_filter` | `ProviderError(content_policy)` |
| SDK 401 | `auth` |
| SDK 401 body/message contains `"timeout"` | still `auth` |
| SDK 429 | `rate_limit` |
| SDK timeout type | `timeout` |
| SDK 503 / connection | `unavailable` |
| SDK 400 | `bad_request` |
| `deadline` in the past | `timeout`, fake client call count `0` |
| `temperature=0.2` | `ValueError`, call count `0` |
| `model_alias="nope"` | `ProviderError(bad_request)`, call count `0` |
| kwargs to create | `temperature==0`, `response_format.type==json_schema`, `strict is True`, schema has no `format`/`pattern` when request used a projected customer/invoice schema |
| `detail` | never contains `{` JSON bodies or `sk-` |

### 5.4 Anti-regression

| Scenario | Expected |
|---|---|
| Phase 1 public snapshots | git-clean / tests pass |
| Phase 2–4 tests | pass |
| `POST /v1/generations` | 404 |
| domain/ports/application ast scan | no `openai` |
| pytest without network | green |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class ProjectionError(ValueError):
    pass

OPENAI_STRUCTURED_OUTPUT_STRICT = "openai_structured_output_strict"

class SchemaProjector:
    @staticmethod
    def public_schema(model: type[BaseModel]) -> dict[str, Any]: ...

    @staticmethod
    def provider_schema(
        model: type[BaseModel],
        capability: str | None = None,
    ) -> dict[str, Any]:
        if capability != OPENAI_STRUCTURED_OUTPUT_STRICT:
            raise ProjectionError(...)
        ...

class OpenAICompletions(Protocol):
    def create(self, **kwargs: Any) -> Any: ...

class OpenAICompatibleProvider:
    def __init__(
        self,
        client: OpenAICompletions,
        model_aliases: Mapping[str, str],
    ) -> None: ...

    def generate(self, request: ProviderRequest) -> ProviderOutcome: ...
```

Create kwargs (illustrative):

```python
{
  "model": "gpt-4o-mini",
  "temperature": 0,
  "max_tokens": request.max_output_tokens,
  "messages": list(request.messages),
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "...",
      "strict": True,
      "schema": dict(request.json_schema),
    },
  },
  "timeout": remaining_seconds,
}
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task.

### Task 1: Pre-flight

- [ ] `pytest -q` green on Phases 0–4.
- [ ] Restate: no generate route, no parser, no retry loop, no live HTTP to OpenAI.

### Task 2: Projector

- [ ] Failing tests §5.1 (expect provider ≠ public).
- [ ] Implement rewrite/drop + `ProjectionError`.
- [ ] Update provider goldens (`GOLDEN_UPDATE` or rewrite files once).
- [ ] Registry passes capability.
- [ ] Green. Commit.

### Task 3: Settings

- [ ] Key / base URL / alias map; empty key allowed.
- [ ] `.env.example` comments.
- [ ] Green. Commit.

### Task 4: Adapter + fake client

- [ ] Failing contract tests §5.3.
- [ ] Implement `OpenAICompatibleProvider`.
- [ ] `openai` dependency.
- [ ] Narrow import/grep bans.
- [ ] Green. Commit.

### Task 5: Gates

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Public goldens unchanged; provider goldens updated and committed.
- [ ] Grep: no `openai` under `domain/`, `ports/`, `application/`.
- [ ] No `api/routes/generations.py`. No live network in tests.

### Task 6: Close-out

- [ ] Diff review: no unrelated refactors; no real keys.
- [ ] `AGENTS.md`: Phase 6 complete when checklist passes; next Phase 7 Parse and Validation Pipeline.
- [ ] Fill §9 learning table.

---

## 8. Verification Checklist (§25.4)

- [ ] Native structured output + `temperature=0` asserted on the fake client.
- [ ] Provider goldens ≠ public goldens; public snapshots unchanged.
- [ ] Optional `age` is required-nullable in provider schema; still optional in public schema / Pydantic.
- [ ] Unsupported capability or unprojectable union fails **startup/build**, not first request.
- [ ] Error map is typed; `"timeout"` in an auth message ≠ `PROVIDER_TIMEOUT`.
- [ ] Overdue deadline does not call the SDK.
- [ ] Normal CI: no real provider.
- [ ] POST generate 404; no ready probe.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why not send `model_json_schema()` to OpenAI? | The vendor rejects application keywords (`format`, `pattern`, optional fields). Public discovery must keep the application contract. |
| Why drop `pattern`/`format` instead of failing startup? | They are generation hints; Pydantic still enforces them. Failing would block V1 models that are otherwise representable. |
| Why fail startup on `oneOf` two objects? | There is no lossless vendor encoding; shipping a weaker type would change application semantics (ADR-014). |
| Why mock our client Protocol instead of `httpx`? | The owned boundary is `chat.completions.create`. Patching HTTP or SDK internals couples tests to vendor layout. |
| Why is the adapter not constructed in `create_app` yet? | POST generate is still 404; requiring `OPENAI_API_KEY` would break discovery and local tests. |
| Simpler alternative rejected (prompt-only `json_object`)? | FR-006 requires native structured output. A second mode is optional learning, not V1 production. |
| Future metric? (`structured_generation_provider_calls_total`) — **do not add this phase** | Count provider calls by alias/outcome in Phase 14; do not add labels this phase. |

---

## 10. Risks / Watch-outs

- **Phase 7/8/9 theft.** No parser, no orchestrator, no sleep/retry, no generate HTTP.
- **Leaving provider goldens equal to public.** That hides the whole point of A-03.
- **Changing public snapshots** to look like the vendor subset. Public discovery must stay the application contract.
- **Substring classification** of SDK errors.
- **Requiring `OPENAI_API_KEY` at `create_app`.** Breaks current tests and local discovery.
- **Logging the create() kwargs.** Prompts and schemas are content.
- **Prompt-only fallback “just in case”.** Out of scope; would skip native structured output (FR-006).

---

## 11. Explicitly Not Done When Phase 6 Ends

Not done if:

- provider projection is still a deepcopy of public for V1 models;
- tests call a live OpenAI endpoint;
- `StructuredGenerationService` or POST generate exists;
- domain imports `openai`;
- a second generation mode flag exists;
- `/health/ready` probes the vendor.

Stop at the phase boundary and request review.
