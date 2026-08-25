# Learning

Short notes that explain the gateway in your own words — `Implementation.md` is the source of truth, these are what you'd whiteboard.

## How to use this folder

- Read `Implementation.md` once for the contracts, then work through `learning-path.md` one topic at a time. Each topic answers: *Why does this exist? What contract does it enforce? What can fail? Why this boundary? How do tests prove it? What signal reveals failure?*
- `concepts/` — tight trust-chain and retry-domain notes (≤200 lines each, not a paste of the spec).
- `scenarios/first-generation.md` — one end-to-end example you can replay with `curl` or `TestClient`.
- `interview/questions-and-answers.md` — ≥10 oral-exam questions (retry domains, Pydantic vs provider schema, A-01/A-02/A-06/A-11).

Rules: synthetic examples only (`Jane Q. Public`, `user@example.com`); never duplicate `Implementation.md` verbatim; cite real metric/alert names and test IDs when claiming a behavior.
