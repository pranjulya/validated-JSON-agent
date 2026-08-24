# Agent notes

- `Implementation.md` is the source of truth. Section 1.1 amendments override earlier sentences.
- Work one phase at a time. Do not scaffold future phases.
- Do not change retry limits, schema semantics, privacy behavior, or public contracts without an ADR.
- Current phase: Phase 11 complete (Generation API POST /v1/generations, envelope + details<=20, rate/concurrency, payload guard; gates green). Next: Phase 12 Persistence & Migrations.
