# Trust chain — why every layer stays

Provider structured output narrows the token distribution, but it isn't trust. Trust is built by re-deriving a canonical instance from that output.

1. **Provider constraint** — we send the provider-safe JSON Schema (projection of the Pydantic model), temperature 0, `max_output_tokens`. The model is more likely to emit valid JSON.
2. **Strict parse** — `json.loads` (or adapter structured payload) yields exactly one JSON object. Arrays/scalars/multiple objects are `JSON_PARSE_ERROR`. We don't extract JSON from prose.
3. **Pydantic validation** — the registered `CanonicalModel` (`extra=forbid`, strict decimals/emails/dates/enums) is the source of truth. Failure → `SCHEMA_VALIDATION_ERROR` → repairable.
4. **Business validation** — mechanical, deterministic cross-field rules on the already-schema-valid model (invoice Decimals with `ROUND_HALF_UP`, security-priority coupling). Up to 20 `ValidationIssue`s, each with `code` (4-value allowlist), `path`, capped `message`, `repairable`. Non-mechanical presence checks are out (A-01).
5. **Canonical serialization** — `model.canonical_json()` / `model_dump(mode="json")` serializes the *instance*, never the raw payload. Success `data` is this JSON.

Result: `200` guarantees JSON-parse → Pydantic-contract → business-mechanics. `422`/`503`/etc. carry `code`+`details` only — no stack traces, no source, no provider body. `RECEIVED` is persisted before any provider call; trusted success is persisted or the client gets `503 PERSISTENCE_ERROR` with no `data`.
